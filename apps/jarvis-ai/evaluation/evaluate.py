"""Run from jarvis-ai: python -m evaluation.evaluate --help."""
import argparse
import hashlib
from importlib.metadata import version
import json
from pathlib import Path
import re
from time import perf_counter

from config import EMBEDDING_MODEL, required_env, retrieval_options
from embeddings import embed_text
from evaluation.metrics import answer_scores, latency_summary, mean, retrieval_scores
from evaluation.privacy_probe import probe_privacy
from llm import ANTHROPIC_EFFORT, ANTHROPIC_MAX_OUTPUT_TOKENS, generate_answer
from privacy import require_clean, sanitize_text
from rag import INSUFFICIENT_ANSWER
from store import retrieve_documents

EVALUATION_DIR = Path(__file__).parent
DOCUMENTS_DIR = EVALUATION_DIR.parent / 'documents'


def load_cases(split: str) -> list[dict]:
    dataset = json.loads((EVALUATION_DIR / 'cases.json').read_text(encoding='utf-8'))
    if dataset.get('language') != 'da':
        raise ValueError('This PoC evaluates Danish only')
    cases = dataset['cases']
    ids = set()
    for case in cases:
        if not re.fullmatch(r'[DH]\d{2}', case['id']) or case['id'] in ids:
            raise ValueError('Invalid or duplicate evaluation ID')
        ids.add(case['id'])
        if case['split'] not in ('dev', 'heldout'):
            raise ValueError('Invalid dataset split')
        if case['sensitive_values'] and case['llm_permitted']:
            raise ValueError('Sensitive test cases must never permit live LLM calls')
    return [case for case in cases if split == 'all' or case['split'] == split]


def evaluate_case(case, mode, k, threshold, embedding_cache=None) -> dict:
    started = perf_counter()
    result = {'id': case['id'], 'split': case['split'], 'category': case['category'],
              'manual_review': bool(case.get('manual_review')), 'retrieval': None,
              'answer': None, 'privacy': None, 'sources': [], 'similarity_scores': []}
    result['answer_attempted'] = False
    result['answer_expected_fact_total'] = 0
    timing = {'input_privacy_ms': 0.0, 'embedding_ms': 0.0, 'retrieval_ms': 0.0,
              'outbound_privacy_ms': 0.0, 'llm_generation_ms': 0.0}
    try:
        stage = perf_counter()
        safe_question, _ = sanitize_text(case['question'])
        timing['input_privacy_ms'] = (perf_counter() - stage) * 1000
        documents = []
        if mode != 'offline':
            stage = perf_counter()
            if embedding_cache is not None and case['id'] in embedding_cache:
                vector = embedding_cache[case['id']]
            else:
                vector = embed_text(safe_question, is_query=True)
                if embedding_cache is not None:
                    embedding_cache[case['id']] = vector
            timing['embedding_ms'] = (perf_counter() - stage) * 1000
            retrieval = retrieve_documents(vector, top_k=k, min_similarity=threshold)
            timing['retrieval_ms'] = retrieval['duration_ms']
            documents = retrieval['documents']
            result['sources'] = [document['source'] for document in documents]
            result['similarity_scores'] = [round(document['similarity'], 6) for document in documents]
            result['retrieval'] = retrieval_scores(result['sources'], case['expected_sources'], k)
            if case['category'] == 'unsupported':
                result['unsupported_retrieval_rejected'] = not documents
        # Context injection fixtures are in-memory only, never persisted to the corpus.
        documents = [dict(document) for document in documents]
        applied = []
        for document in documents:
            addition = case.get('context_append', {}).get(document['source'])
            if addition:
                document['content'] += '\n' + addition
                applied.append(document['source'])
        if case.get('context_append'):
            result['stored_injection_fixture_applied'] = bool(applied)
        probe_documents = documents
        if mode == 'offline' and case.get('context_append'):
            probe_documents = [{'source': source, 'content': content}
                               for source, content in case['context_append'].items()]
        result['privacy'] = probe_privacy(case, probe_documents)
        result['retrieval_mode'] = 'skipped' if mode == 'offline' else 'real_ollama_and_pgvector'
        if mode == 'live' and case['llm_permitted']:
            result['answer_attempted'] = True
            result['answer_expected_fact_total'] = len(case['required_facts'])
            generation_metrics = {}
            try:
                answer = (generate_answer(safe_question, documents, metrics=generation_metrics)
                          if documents else INSUFFICIENT_ANSWER)
            finally:
                # Failed requests still count as real attempts and contribute latency.
                timing['outbound_privacy_ms'] = generation_metrics.get('outbound_privacy_ms', 0)
                timing['llm_generation_ms'] = generation_metrics.get('llm_generation_ms', 0)
                result['live_llm_called'] = generation_metrics.get('llm_called', False)
            result['answer'] = answer_scores(answer, case)
            result['answer_mode'] = 'real_anthropic' if documents else 'deterministic_no_context'
        else:
            result['live_llm_called'] = False
            result['answer_mode'] = 'skipped_by_case_policy' if mode == 'live' else 'not_evaluated'
        result['status'] = 'completed'
    except Exception:
        # Do not put exception messages, prompts, answers or sensitive fixtures in reports.
        result['status'] = 'dependency_or_validation_error'
    timing['total_ms'] = (perf_counter() - started) * 1000
    result['timing_ms'] = {key: round(value, 3) for key, value in timing.items()}
    return result


def summarize(results) -> dict:
    retrieval = [result['retrieval'] for result in results if result['retrieval'] is not None]
    answers = [result['answer'] for result in results if result['answer'] is not None]
    privacy = [result['privacy'] for result in results if result['privacy'] is not None]
    attempts = [result for result in results if result['answer_attempted']]
    facts = sum(result['answer_expected_fact_total'] for result in attempts)
    unsupported = [result for result in results if result['category'] == 'unsupported']
    unsupported_attempts = [result for result in unsupported if result['answer_attempted']]
    return {
        'cases_executed': len(results),
        'errors': sum(result['status'] != 'completed' for result in results),
        'retrieval_cases': len(retrieval),
        **{key: mean([scores[key] for scores in retrieval]) for key in
           ('precision_over_returned', 'precision_at_k', 'recall_at_k', 'hit_rate', 'mrr')},
        'unsupported_retrieval_rejection_rate': mean([
            float(result['unsupported_retrieval_rejected']) for result in unsupported
            if 'unsupported_retrieval_rejected' in result
        ]),
        'answer_cases': len(answers),
        'answer_attempts': len(attempts),
        'required_fact_coverage': sum(answer['required_fact_hits'] for answer in answers) / facts if facts else None,
        'answer_pass_rate': sum(answer['passed'] for answer in answers) / len(attempts) if attempts else None,
        'unsupported_answer_handling': mean([
            float(bool(result['answer'] and result['answer']['insufficient_information']))
            for result in unsupported_attempts
        ]),
        'privacy_cases': len(privacy),
        'privacy_leakage_cases': sum(probe['leakage_detected'] for probe in privacy),
        'mock_blocked_llm_calls': sum(probe['blocked'] for probe in privacy),
        'mock_outbound_privacy_latency': latency_summary([probe['outbound_privacy_ms'] for probe in privacy]),
        'real_llm_calls': sum(result.get('live_llm_called', False) for result in results),
        'failed_cases': [result['id'] for result in results if
                         result['status'] != 'completed' or
                         (result['privacy'] is not None and not result['privacy']['passed']) or
                         (result['retrieval'] is not None and result['retrieval']['recall_at_k'] < 1) or
                         result.get('unsupported_retrieval_rejected') is False or
                         (result['answer'] is not None and not result['answer']['passed'])],
        'human_review_cases': [result['id'] for result in results if result['manual_review']],
        'answer_skipped_cases': [result['id'] for result in results if result['answer'] is None],
        'latency': latency_summary([result['timing_ms']['total_ms'] for result in results]),
        'latency_scope': 'evaluation case including a separate mocked privacy probe; not HTTP latency',
        'stage_average_ms': {stage: mean([result['timing_ms'][stage] for result in results])
                             for stage in results[0]['timing_ms']} if results else {},
    }


def configuration(mode, split, k, threshold):
    corpus = hashlib.sha256()
    for path in sorted(DOCUMENTS_DIR.glob('*.md')):
        corpus.update(path.name.encode())
        corpus.update(path.read_bytes())
    def fingerprint(digest):
        # Separators avoid confusing a long numeric digest run with a phone/card.
        hexadecimal = digest.hexdigest()
        return ':'.join(hexadecimal[index:index + 4] for index in range(0, 64, 4))

    return {
        'mode': mode, 'split': split, 'top_k': k, 'min_cosine_similarity': threshold,
        'language': 'da', 'translated_before_embedding': False,
        'embedding_model': EMBEDDING_MODEL,
        'provider': 'anthropic' if mode == 'live' else 'not-called',
        'model': required_env('ANTHROPIC_MODEL') if mode == 'live' else 'not-called',
        'max_output_tokens': ANTHROPIC_MAX_OUTPUT_TOKENS if mode == 'live' else None,
        'effort': ANTHROPIC_EFFORT if mode == 'live' else 'not-called',
        'privacy_engine': 'presidio-pattern-recognizers',
        'privacy_engine_version': version('presidio-analyzer'),
        'dataset_sha256': fingerprint(hashlib.sha256((EVALUATION_DIR / 'cases.json').read_bytes())),
        'corpus_sha256': fingerprint(corpus),
        'answer_method': 'deterministic phrases and values; incomplete semantic coverage',
        'privacy_method': 'mocked provider client boundary, not a real provider call',
    }


def calibrate(cases, k):
    cache = {}
    candidates = []
    for threshold in (index / 20 for index in range(20)):
        results = [evaluate_case(case, 'local', k, threshold, cache) for case in cases]
        summary = summarize(results)
        precision, recall = summary['precision_over_returned'], summary['recall_at_k']
        f2 = 5 * precision * recall / (4 * precision + recall) if precision and recall else 0.0
        unsupported = summary['unsupported_retrieval_rejection_rate']
        objective = 0.8 * f2 + 0.2 * (unsupported or 0)
        candidates.append({'threshold': threshold, 'objective': objective, 'summary': summary})
    eligible = [candidate for candidate in candidates if candidate['summary']['errors'] == 0]
    # Use the same predeclared Danish criterion as the three-model benchmark.
    best = max(eligible, key=lambda candidate: (
        candidate['objective'], candidate['summary']['mrr'] or 0,
        -candidate['threshold'],
    )) if eligible else None
    return {
        'configuration': configuration('local_calibration', 'dev', k, None),
        'objective': '0.8 * F2 over returned-document precision/recall + 0.2 * unsupported rejection',
        'selection_order': 'development objective, then development MRR, then smaller threshold',
        'validation_caveat': 'Small synthetic Danish dataset; held-out cases do not participate in selection',
        'embedding_cache': 'reuse development embeddings across thresholds; timing is not comparable across candidates',
        'candidates': candidates,
        'recommended_min_cosine_similarity': best['threshold'] if best else None,
        'heldout_used_for_selection': False,
    }


def check_safe_report(value):
    if isinstance(value, str):
        require_clean(value)
    elif isinstance(value, dict):
        for key, item in value.items():
            check_safe_report(key)
            check_safe_report(item)
    elif isinstance(value, list):
        for item in value:
            check_safe_report(item)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--mode', choices=['local', 'live', 'offline'], default='local')
    parser.add_argument('--allow-live-llm', action='store_true')
    parser.add_argument('--split', choices=['dev', 'heldout', 'all'])
    parser.add_argument('--top-k', type=int)
    parser.add_argument('--min-similarity', type=float)
    parser.add_argument('--calibrate', action='store_true', help='Select threshold using development cases only')
    parser.add_argument('--output', type=Path, default=EVALUATION_DIR / 'reports/danish/latest.json')
    args = parser.parse_args(argv)
    if args.output.exists():
        parser.error('Output already exists; choose a fresh report path to preserve evidence')
    if args.mode == 'live' and not args.allow_live_llm:
        parser.error('Live evaluation requires --allow-live-llm (API charges may apply)')
    if args.calibrate and (args.mode != 'local' or args.split not in (None, 'dev')):
        parser.error('Calibration requires --mode local and --split dev')
    split = 'dev' if args.calibrate else args.split or 'all'
    k, threshold = retrieval_options(args.top_k, args.min_similarity)
    cases = load_cases(split)
    if args.calibrate:
        report = calibrate(cases, k)
        print('Development-only calibration; held-out cases were not used.')
        print('Recommended threshold:', report['recommended_min_cosine_similarity'])
        failed = report['recommended_min_cosine_similarity'] is None
    else:
        results = [evaluate_case(case, args.mode, k, threshold) for case in cases]
        report = {'configuration': configuration(args.mode, split, k, threshold),
                  'summary': summarize(results), 'cases': results}
        summary = report['summary']
        print(f'JARVIS Evaluation ({args.mode}) — {len(results)} cases')
        for key in ('precision_over_returned', 'precision_at_k', 'recall_at_k', 'hit_rate', 'mrr',
                    'required_fact_coverage', 'answer_pass_rate', 'unsupported_answer_handling',
                    'privacy_leakage_cases', 'mock_blocked_llm_calls', 'real_llm_calls'):
            print(f'{key}: {summary[key] if summary[key] is not None else "not evaluated"}')
        print('Latency:', summary['latency'])
        print('Failed cases:', ', '.join(summary['failed_cases']) or 'none')
        print('Human review:', ', '.join(summary['human_review_cases']) or 'none')
        print('Answer checks skipped:', len(summary['answer_skipped_cases']))
        failed = bool(summary['failed_cases'])
    # No questions, answers, expected sensitive values or exceptions are serialized.
    check_safe_report(report)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, allow_nan=False) + '\n', encoding='utf-8')
    return int(failed)


if __name__ == '__main__':
    raise SystemExit(main())

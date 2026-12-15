"""Opt-in paired prompt diagnostic; fixed contexts, no new retrieval claims."""
import argparse
import hashlib
import json
from pathlib import Path
import re
from time import perf_counter

import httpx

import llm
from config import required_env
from evaluation.evaluate import check_safe_report, load_cases
from evaluation.metrics import answer_scores, latency_summary
from evaluation.regression.privacy_compare import DIRECTORY, verify_frozen_inputs
from rag import INSUFFICIENT_ANSWER


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--phase', choices=['before', 'after'], required=True)
    parser.add_argument('--allow-live-llm', action='store_true')
    args = parser.parse_args(argv)
    if not args.allow_live_llm:
        parser.error('Real provider costs require --allow-live-llm')
    manifest = verify_frozen_inputs()
    if args.phase == 'before' and hashlib.sha256((DIRECTORY.parents[1] / 'llm.py').read_bytes()).hexdigest() != manifest['baseline_code']['llm.py']:
        raise ValueError('Control measurement requires the unchanged baseline prompt')
    output = DIRECTORY / f'answers-{args.phase}.json'
    if output.exists():
        raise ValueError('Preserve existing regression evidence')
    baseline = json.loads((DIRECTORY.parent / 'reports/danish/live-anthropic.json').read_text(encoding='utf-8'))
    source_lists = {case['id']: case['sources'] for case in baseline['cases']}
    corpus = {path.name: {'source': path.name, 'content': path.read_text(encoding='utf-8').strip()}
              for path in sorted((DIRECTORY.parents[1] / 'documents').glob('*.md'))}
    independent = json.loads((DIRECTORY / 'cases_independent_da.json').read_text(encoding='utf-8'))['cases']
    groups = [('original_fixed_retrieval', load_cases('all')), ('independent_full_corpus', independent)]
    report = {'phase': args.phase, 'provider': 'anthropic', 'model': required_env('ANTHROPIC_MODEL'),
              'max_output_tokens': llm.ANTHROPIC_MAX_OUTPUT_TOKENS, 'effort': llm.ANTHROPIC_EFFORT,
              'retrieval_executed': False, 'sensitive_fixtures_sent': False,
              'scope': 'Original cases reuse preserved source lists; new cases use all eight documents. This isolates answer generation and does not measure fresh retrieval.',
              'groups': {}, 'aborted_on_provider_failure': False}
    for group, cases in groups:
        results, durations = [], []
        for case in cases:
            if not case['llm_permitted'] or case['sensitive_values']:
                continue
            names = source_lists[case['id']] if group == 'original_fixed_retrieval' else list(corpus)
            documents = [dict(corpus[name]) for name in names]
            for document in documents:
                document['content'] += '\n' + case.get('context_append', {}).get(document['source'], '')
            result = {'id': case['id'], 'sources': names, 'answer': None, 'status': 'not_started'}
            metrics = {}
            started = perf_counter()
            try:
                text = llm.generate_answer(case['question'], documents, metrics=metrics) if documents else INSUFFICIENT_ANSWER
                result.update(answer=answer_scores(text, case), status='completed')
                # Supplemental diagnostics never change the frozen evaluator's verdict.
                result['diagnostics'] = {
                    'teamleader_including_possessive': bool(re.search(r'\bteamleder(?:en|ens|s)?\b', text, re.I)),
                    'explicit_absence_wording': bool(re.search(r'ingen (?:oplysninger|information|regler)|ikke (?:beskrevet|angivet|oplyst)|(?:indeholder|omtaler) ikke|fremgår ikke', text, re.I)),
                    'canonical_abstention': INSUFFICIENT_ANSWER.casefold() in text.casefold(),
                }
            except Exception as error:
                result['status'] = 'provider_or_validation_error'
                result['error_type'] = type(error).__name__
                if isinstance(error, httpx.HTTPStatusError):
                    result['http_status'] = error.response.status_code
                report['aborted_on_provider_failure'] = True
            result['llm_called'] = metrics.get('llm_called', False)
            result['duration_ms'] = round((perf_counter() - started) * 1000, 3)
            durations.append(result['duration_ms'])
            results.append(result)
            print(args.phase, group, case['id'], result['status'], flush=True)
            if report['aborted_on_provider_failure']:
                break
        fact_total = sum(len(case['required_facts']) for case in cases if case['llm_permitted'])
        answers = [result['answer'] for result in results if result['answer']]
        unsupported_ids = {case['id'] for case in cases if case['category'] == 'unsupported'}
        unsupported = [result for result in results if result['id'] in unsupported_ids]
        report['groups'][group] = {'cases': results, 'answer_attempts': len(results),
            'answer_pass_rate': sum(answer['passed'] for answer in answers) / len(results) if results else None,
            'required_fact_coverage': sum(answer['required_fact_hits'] for answer in answers) / fact_total if fact_total else None,
            'unsupported_answer_handling': sum(bool(result['answer'] and result['answer']['insufficient_information']) for result in unsupported) / len(unsupported) if unsupported else None,
            'real_provider_calls': sum(result['llm_called'] for result in results),
            'failed_cases': [result['id'] for result in results if not result['answer'] or not result['answer']['passed']],
            'latency': latency_summary(durations)}
        if report['aborted_on_provider_failure']:
            break
    check_safe_report(report)
    output.write_text(json.dumps(report, indent=2, allow_nan=False) + '\n', encoding='utf-8')
    return int(report['aborted_on_provider_failure'])


if __name__ == '__main__':
    raise SystemExit(main())

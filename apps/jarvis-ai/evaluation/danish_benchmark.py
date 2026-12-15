"""Benchmark exactly the three approved small models on Danish data, sequentially."""
import argparse
from contextlib import contextmanager
import json
import os
from pathlib import Path
import shutil
import subprocess
from time import perf_counter
import time
from urllib.parse import urlparse
from uuid import uuid4

import httpx
import psycopg
from psycopg import sql
from psycopg.conninfo import make_conninfo

from config import CANDIDATE_MODELS, EMBEDDING_DIMENSIONS, required_env
from embeddings import embed_text
from evaluation.metrics import latency_summary, mean, retrieval_scores
from evaluation.resources import GIB, memory_snapshot, sample_memory, summarize_memory
from store import save_document

RESERVE_BYTES = int(0.75 * GIB)
MAX_ADDITIONAL_OLLAMA_RSS = int(1.5 * GIB)
MAX_GROWTH_BYTES = 64 * 1024 ** 2
THRESHOLDS = tuple(round(index / 20, 2) for index in range(20))


class ResourceLimitError(RuntimeError):
    pass


def summarize_rankings(cases, rankings, threshold, k=3):
    applicable = []
    unsupported = []
    failures = []
    for case in cases:
        sources = [item['source'] for item in rankings[case['id']] if item['similarity'] >= threshold][:k]
        scores = retrieval_scores(sources, case['expected_sources'], k)
        if scores is not None:
            applicable.append(scores)
            if scores['recall_at_k'] < 1:
                failures.append(case['id'])
        if case['category'] == 'unsupported':
            unsupported.append(float(not sources))
            if sources:
                failures.append(case['id'])
    metrics = {key: mean([scores[key] for scores in applicable]) for key in (
        'precision_at_k', 'precision_over_returned', 'recall_at_k', 'mrr', 'hit_rate',
    )}
    metrics.update({'applicable_cases': len(applicable), 'unsupported_cases': len(unsupported),
                    'unsupported_rejection_rate': mean(unsupported), 'failed_cases': failures})
    return metrics


def selection_score(metrics):
    precision = metrics['precision_over_returned'] or 0
    recall = metrics['recall_at_k'] or 0
    f2 = 5 * precision * recall / (4 * precision + recall) if precision and recall else 0
    return 0.8 * f2 + 0.2 * (metrics['unsupported_rejection_rate'] or 0)


def choose_threshold(dev_cases, rankings):
    candidates = []
    for threshold in THRESHOLDS:
        summary = summarize_rankings(dev_cases, rankings, threshold)
        candidates.append({'threshold': threshold, 'score': selection_score(summary), 'summary': summary})
    best = max(candidates, key=lambda candidate: (
        candidate['score'], candidate['summary']['mrr'] or 0, -candidate['threshold'],
    ))
    return best, candidates


@contextmanager
def isolated_connection():
    database_url = required_env('DATABASE_URL')
    schema = 'danish_benchmark_' + uuid4().hex
    with psycopg.connect(database_url, autocommit=True) as admin:
        admin.execute(sql.SQL('CREATE SCHEMA {}').format(sql.Identifier(schema)))
        try:
            connection_string = make_conninfo(database_url, connect_timeout='5',
                options=f'-c search_path={schema},public -c statement_timeout=5000')
            with psycopg.connect(connection_string) as connection:
                init_sql = Path(__file__).resolve().parents[3] / 'infrastructure/init.sql'
                connection.execute(init_sql.read_text(encoding='utf-8'))
                yield connection
        finally:
            admin.execute(sql.SQL('DROP SCHEMA {} CASCADE').format(sql.Identifier(schema)))


def stop_model(model, base_url):
    executable = shutil.which('ollama') or str(Path(os.environ['LOCALAPPDATA']) / 'Programs/Ollama/ollama.exe')
    result = subprocess.run([executable, 'stop', model], capture_output=True, timeout=30,
                            env={**os.environ, 'OLLAMA_HOST': base_url})
    if result.returncode:
        raise RuntimeError('Model unloading failed')
    # Unloading is asynchronous. Wait for worker exit before measuring another model.
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        if memory_snapshot()['runner_process_count'] == 0:
            return
        time.sleep(0.25)
    raise RuntimeError('Model worker did not exit after unloading')


def fingerprint(value):
    return ':'.join(value[index:index + 4] for index in range(0, len(value), 4))


def benchmark_model(model, cases, client, base_url):
    from privacy import sanitize_text
    result = {'model': model, 'status': 'not_started', 'resource_eligible': False,
              'query_latency': None, 'document_latency': None}
    rankings = {}
    measurements = {'samples': [], 'unsafe': False, 'errors': 0}
    pass_memory = []
    stage = 'preflight'
    try:
        baseline = memory_snapshot()
        result['baseline_memory'] = baseline
        rss_budget = baseline['ollama_working_set_bytes'] + min(
            MAX_ADDITIONAL_OLLAMA_RSS, baseline['available_physical_bytes'] - RESERVE_BYTES,
        )
        result['total_working_set_budget_bytes'] = rss_budget
        if baseline['available_physical_bytes'] < RESERVE_BYTES + int(0.75 * GIB):
            raise ResourceLimitError('Insufficient starting headroom')
        details = client.post(base_url + '/api/show', json={'model': model})
        details.raise_for_status()
        metadata = details.json()
        parameters = metadata['model_info']['general.parameter_count']
        if parameters > 700_000_000:
            raise ResourceLimitError('Resolved model exceeds approved small-model scope')
        result['parameters'] = parameters
        result['quantization'] = metadata.get('details', {}).get('quantization_level')
        document_latencies = []
        query_latencies = []
        cold_latency = None
        with sample_memory(RESERVE_BYTES) as measurements, isolated_connection() as connection:
            def ensure_safe():
                if measurements['unsafe']:
                    raise ResourceLimitError('RAM headroom was breached')
                if measurements['samples'] and measurements['samples'][-1]['ollama_working_set_bytes'] > rss_budget:
                    raise ResourceLimitError('Ollama working-set budget exceeded')

            stage = 'document_embeddings'
            for path in sorted((Path(__file__).parent.parent / 'documents').glob('*.md')):
                started = perf_counter()
                vector = embed_text(path.read_text(encoding='utf-8').strip(), model=model)
                elapsed = (perf_counter() - started) * 1000
                if cold_latency is None:
                    cold_latency = elapsed
                document_latencies.append(elapsed)
                ensure_safe()
                save_document(connection, path.name, path.read_text(encoding='utf-8').strip(), vector)
            stage = 'query_embeddings'
            # Three complete passes measure stability; only first-pass rankings are used.
            # Held-out labels are not scored until model/threshold selection is frozen.
            for pass_index in range(3):
                for case in cases:
                    safe_question, _ = sanitize_text(case['question'])
                    started = perf_counter()
                    vector = embed_text(safe_question, is_query=True, model=model)
                    query_latencies.append((perf_counter() - started) * 1000)
                    ensure_safe()
                    if pass_index == 0:
                        serialized = json.dumps(vector, allow_nan=False)
                        rows = connection.execute(
                            '''SELECT source, 1 - (embedding <=> %s::vector) FROM documents
                               ORDER BY embedding <=> %s::vector, id''',
                            (serialized, serialized),
                        ).fetchall()
                        rankings[case['id']] = [{'source': source, 'similarity': float(score)} for source, score in rows]
                pass_memory.append(memory_snapshot()['ollama_working_set_bytes'])
            loaded = client.get(base_url + '/api/ps').json()['models']
            if len(loaded) != 1 or loaded[0].get('size_vram', 0) != 0:
                raise ResourceLimitError('Expected exactly one CPU-only model')
            result['ollama_reported_loaded_bytes'] = loaded[0]['size']
            result['digest'] = fingerprint(loaded[0]['digest'])
            result['cold_first_document_ms'] = cold_latency
            result['document_latency'] = latency_summary(document_latencies[1:])
            result['query_latency'] = latency_summary(query_latencies)
        result['memory'] = summarize_memory(measurements)
        result['pass_end_working_set_bytes'] = pass_memory
        result['working_set_growth_bytes'] = max(0, pass_memory[-1] - pass_memory[0])
        result['resource_eligible'] = (
            result['memory']['samples'] > 0 and not result['memory']['headroom_breached']
            and result['memory']['sampler_errors'] == 0 and result['memory']['unreadable_processes'] == 0
            and result['memory']['peak_ollama_working_set_bytes'] <= rss_budget
            and result['working_set_growth_bytes'] <= MAX_GROWTH_BYTES
        )
        best, candidates = choose_threshold([case for case in cases if case['split'] == 'dev'], rankings)
        result.update({'threshold': best['threshold'], 'development': best['summary'],
                       'development_selection_score': best['score'], 'threshold_candidates': candidates,
                       'status': 'completed' if result['resource_eligible'] else 'resource_limit'})
    except Exception as error:
        result['status'] = 'resource_limit' if isinstance(error, ResourceLimitError) else 'embedding_or_storage_error'
        if isinstance(error, ResourceLimitError):
            result['resource_limit_reason'] = str(error)  # Only fixed internal policy messages.
        result['failed_stage'] = stage
        result['memory'] = summarize_memory(measurements)
    finally:
        stop_model(model, base_url)
    return result, rankings


def main(argv=None):
    from evaluation.evaluate import check_safe_report, configuration, load_cases
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=Path(__file__).parent / 'reports/danish/model-benchmark.json')
    args = parser.parse_args(argv)
    if args.output.exists():
        parser.error('Output already exists; choose a fresh report path to preserve evidence')
    base_url = os.getenv('OLLAMA_URL', 'http://127.0.0.1:11434').rstrip('/')
    if urlparse(base_url).hostname not in ('127.0.0.1', 'localhost', '::1'):
        parser.error('Memory benchmarking requires a local Ollama server')
    cases = load_cases('all')
    results = []
    rankings = {}
    with httpx.Client(timeout=30) as client:
        loaded = client.get(base_url + '/api/ps').json()['models']
        if any(item['name'].removesuffix(':latest') not in CANDIDATE_MODELS for item in loaded):
            parser.error('Another model is loaded; leave it untouched and free resources manually')
        for model in CANDIDATE_MODELS:
            stop_model(model, base_url)
        for model in CANDIDATE_MODELS:
            print(f'Benchmarking {model}, Danish only, one CPU model at a time...', flush=True)
            result, model_rankings = benchmark_model(model, cases, client, base_url)
            results.append(result)
            rankings[model] = model_rankings
            print(f"  status={result['status']}; resource_eligible={result['resource_eligible']}", flush=True)
        eligible = [result for result in results if result['resource_eligible']]
        selected = max(eligible, key=lambda result: (
            result['development_selection_score'], result['development']['mrr'],
            -result['query_latency']['average_ms'],
        )) if eligible else None
        # Selection is now frozen; report held-out quality without changing the choice.
        for result in results:
            if result['status'] == 'completed':
                result['heldout'] = summarize_rankings([case for case in cases if case['split'] == 'heldout'],
                                                       rankings[result['model']], result['threshold'])
        report = {
            'configuration': configuration('danish_model_benchmark', 'all', 3, None),
            'candidate_models': list(CANDIDATE_MODELS), 'dimensions': EMBEDDING_DIMENSIONS,
            'qwen_native_dimensions': 1024, 'qwen_used_dimensions': 768,
            'cpu_options': {'num_gpu': 0, 'num_ctx': 2048, 'num_thread': 4},
            'stability_passes': 3, 'query_embeddings_per_model': len(cases) * 3,
            'minimum_free_ram_bytes': RESERVE_BYTES,
            'maximum_additional_ollama_working_set_bytes': MAX_ADDITIONAL_OLLAMA_RSS,
            'working_set_policy': 'baseline tree RSS plus min(1.5 GiB, starting free physical RAM minus reserve)',
            'maximum_pass_working_set_growth_bytes': MAX_GROWTH_BYTES,
            'selection_rule': 'resource eligibility first; then dev score = 0.8 * F2 + 0.2 * unsupported rejection; ties by dev MRR then latency',
            'selection_frozen_before_heldout_scoring': True,
            'selected_model': selected['model'] if selected else None,
            'selected_threshold': selected['threshold'] if selected else None,
            'ollama_version': client.get(base_url + '/api/version').json()['version'],
            'models': results, 'real_llm_calls': 0,
        }
    check_safe_report(report)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, allow_nan=False) + '\n', encoding='utf-8')
    print('Selected:', report['selected_model'], 'threshold:', report['selected_threshold'])
    return int(selected is None)


if __name__ == '__main__':
    raise SystemExit(main())

"""Frozen Danish assessment, including automatically detected native dimensions."""
import json
import argparse
import hashlib
import os
from pathlib import Path
from time import perf_counter
from urllib.parse import urlparse

import httpx
import psycopg
from psycopg import sql

from config import CANDIDATE_MODELS, required_env
from embeddings import embed_text
from evaluation.danish_benchmark import (
    MAX_ADDITIONAL_OLLAMA_RSS, MAX_GROWTH_BYTES, RESERVE_BYTES, ResourceLimitError,
    isolated_connection, stop_model, summarize_rankings,
)
from evaluation.metrics import latency_summary
from evaluation.regression.frozen import DIRECTORY, verify_frozen_inputs
from evaluation.resources import GIB, memory_snapshot, sample_memory, summarize_memory
from store import save_document


def public_fingerprint():
    with psycopg.connect(required_env('DATABASE_URL'), connect_timeout=5) as connection:
        rows = connection.execute(
            'SELECT source, md5(content), md5(embedding::text) FROM public.documents ORDER BY source',
        ).fetchall()
        metadata = connection.execute(
            "SELECT format_type(atttypid, atttypmod), obj_description('public.documents'::regclass) "
            "FROM pg_attribute WHERE attrelid='public.documents'::regclass AND attname='embedding'",
        ).fetchall()
        return rows, metadata


def run_profile(profile, cases, client, base_url):
    model, requested = profile['model'], profile['dimensions']
    result = {**profile, 'detected_dimensions': None, 'status': 'not_started',
              'resource_eligible': False, 'model_loaded_by_this_run': False,
              'independent': None, 'original_assessment': None}
    measurements = {'samples': [], 'unsafe': False, 'errors': 0}
    rankings, query_ms, document_ms, pass_memory = {}, [], [], []
    try:
        baseline = memory_snapshot()
        result['baseline_memory'] = baseline
        if baseline['available_physical_bytes'] < RESERVE_BYTES + int(0.75 * GIB):
            result['status'] = 'blocked_before_model_load'
            result['blocker'] = 'Existing benchmark requires at least 1.5 GiB available physical RAM at startup'
            return result
        budget = baseline['ollama_working_set_bytes'] + min(
            MAX_ADDITIONAL_OLLAMA_RSS, baseline['available_physical_bytes'] - RESERVE_BYTES,
        )
        result['working_set_budget_bytes'] = budget
        details = client.post(base_url + '/api/show', json={'model': model})
        details.raise_for_status()
        parameters = details.json()['model_info']['general.parameter_count']
        if parameters > 700_000_000:
            raise ResourceLimitError('Resolved model exceeds approved scope')
        result['parameters'] = parameters
        with sample_memory(RESERVE_BYTES) as measurements, isolated_connection() as connection:
            assert connection.execute('SELECT current_schema()').fetchone()[0].startswith('danish_benchmark_')
            def ensure_safe():
                if measurements['unsafe'] or (measurements['samples'] and
                    measurements['samples'][-1]['ollama_working_set_bytes'] > budget):
                    raise ResourceLimitError('Existing RAM budget breached; workload stopped')
            for path in sorted((DIRECTORY.parents[1] / 'documents').glob('*.md')):
                started = perf_counter()
                result['model_loaded_by_this_run'] = True
                vector = embed_text(path.read_text(encoding='utf-8').strip(), model=model, dimensions=requested)
                document_ms.append((perf_counter() - started) * 1000)
                ensure_safe()
                if result['detected_dimensions'] is None:
                    result['detected_dimensions'] = len(vector)
                    connection.execute(sql.SQL('ALTER TABLE documents ALTER COLUMN embedding TYPE vector({})')
                                       .format(sql.Literal(len(vector))))
                if len(vector) != result['detected_dimensions']:
                    raise ValueError('Embedding dimensions changed within one profile')
                save_document(connection, path.name, path.read_text(encoding='utf-8').strip(), vector)
            for pass_index in range(3):
                for case in cases:
                    question = case['question']  # Frozen, pre-sanitized local-only input.
                    started = perf_counter()
                    vector = embed_text(question, is_query=True, model=model, dimensions=requested)
                    query_ms.append((perf_counter() - started) * 1000)
                    ensure_safe()
                    if len(vector) != result['detected_dimensions']:
                        raise ValueError('Query dimensions differ from corpus')
                    if pass_index == 0:
                        encoded = json.dumps(vector, allow_nan=False)
                        rows = connection.execute(
                            'SELECT source, 1 - (embedding <=> %s::vector) FROM documents ORDER BY embedding <=> %s::vector, id',
                            (encoded, encoded),
                        ).fetchall()
                        rankings[case['id']] = [{'source': source, 'similarity': float(score)} for source, score in rows]
                pass_memory.append(memory_snapshot()['ollama_working_set_bytes'])
            loaded = client.get(base_url + '/api/ps').json()['models']
            if len(loaded) != 1 or loaded[0].get('size_vram', 0) != 0:
                raise ResourceLimitError('Expected exactly one CPU model')
            result['ollama_reported_loaded_bytes'] = loaded[0]['size']
        result['memory'] = summarize_memory(measurements) if measurements['samples'] else None
        result['pass_growth_bytes'] = max(0, pass_memory[-1] - pass_memory[0])
        result['resource_eligible'] = (not result['memory']['headroom_breached']
            and result['memory']['samples'] > 0 and result['memory']['sampler_errors'] == 0
            and result['memory']['unreadable_processes'] == 0
            and result['memory']['peak_ollama_working_set_bytes'] <= budget
            and result['pass_growth_bytes'] <= MAX_GROWTH_BYTES)
        result['independent'] = summarize_rankings([c for c in cases if c['split'] == 'independent'], rankings, profile['threshold'])
        result['original_assessment'] = summarize_rankings([c for c in cases if c['split'] != 'independent'], rankings, profile['threshold'])
        result['rankings'] = rankings
        result['status'] = 'completed' if result['resource_eligible'] else 'resource_limit'
    except Exception as error:
        result['status'] = 'resource_limit' if isinstance(error, ResourceLimitError) else 'embedding_or_storage_error'
        result['error_type'] = type(error).__name__
    finally:
        result['memory'] = summarize_memory(measurements) if measurements['samples'] else None
        result['query_latency'] = latency_summary(query_ms)
        result['document_latency'] = latency_summary(document_ms)
        if result['model_loaded_by_this_run']:
            stop_model(model, base_url)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=DIRECTORY / 'model-comparison.json')
    args = parser.parse_args()
    manifest = verify_frozen_inputs()
    output = args.output
    if output.exists():
        raise ValueError('Preserve existing regression evidence')
    base_url = os.getenv('OLLAMA_URL', 'http://127.0.0.1:11434').rstrip('/')
    if urlparse(base_url).hostname not in ('127.0.0.1', 'localhost', '::1'):
        raise ValueError('RAM measurements require local Ollama')
    inputs = DIRECTORY / 'benchmark_inputs_da.json'
    input_freeze = json.loads((DIRECTORY / 'benchmark-inputs-freeze.json').read_text(encoding='utf-8'))
    if hashlib.sha256(inputs.read_bytes()).hexdigest() != input_freeze['sha256']:
        raise ValueError('Pre-sanitized benchmark inputs changed')
    cases = json.loads(inputs.read_text(encoding='utf-8'))['cases']
    independent = [case for case in cases if case['split'] == 'independent']
    before = public_fingerprint()
    results = []
    with httpx.Client(timeout=30) as client:
        loaded = client.get(base_url + '/api/ps').json()['models']
        if any(item['name'].removesuffix(':latest') not in CANDIDATE_MODELS for item in loaded):
            raise ValueError('An unrelated model is loaded; leave it untouched')
        for item in loaded:
            stop_model(item['name'], base_url)
        for profile in manifest['profiles']:
            print('Profile:', profile['model'], 'requested dimensions:', profile['dimensions'], flush=True)
            result = run_profile(profile, cases, client, base_url)
            results.append(result)
            print('Status:', result['status'], 'detected dimensions:', result['detected_dimensions'], flush=True)
    unchanged = public_fingerprint() == before
    report = {'language': 'da', 'frozen_assessment_only': True, 'threshold_calibration': False,
              'model_selection': False, 'active_model_changed': False, 'public_rows_unchanged': unchanged,
              'independent_cases': len(independent), 'original_cases': len(cases) - len(independent),
              'stability_passes': 3, 'real_provider_calls': 0, 'profiles': results}
    # Privacy stack is needed only for safe report validation, after model unload.
    from evaluation.evaluate import check_safe_report
    check_safe_report(report)
    output.write_text(json.dumps(report, indent=2, allow_nan=False) + '\n', encoding='utf-8')
    return int(not unchanged or any(result['status'] != 'completed' for result in results))


if __name__ == '__main__':
    raise SystemExit(main())

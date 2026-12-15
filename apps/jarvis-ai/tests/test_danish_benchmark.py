import json

import pytest

from evaluation.danish_benchmark import choose_threshold, summarize_rankings
from evaluation.privacy_evaluate import entity_counts, main as privacy_main
from evaluation.resources import MODEL_WORKER_NAMES, ollama_process_ids


def test_memory_attribution_includes_workers_and_excludes_unrelated_servers():
    entries = [
        (1, 0, 'ollama app.exe'), (2, 1, 'ollama.exe'), (3, 2, 'llama-server.exe'),
        (4, 1, 'msedgewebview2.exe'), (5, 4, 'msedgewebview2.exe'),
        (6, 0, 'unrelated.exe'), (7, 6, 'llama-server.exe'),
    ]
    assert ollama_process_ids(entries) == {1, 2, 3, 4, 5}
    assert 'llama-server.exe' in MODEL_WORKER_NAMES
    assert 'msedgewebview2.exe' not in MODEL_WORKER_NAMES


def test_threshold_selection_uses_only_provided_development_cases():
    cases = [
        {'id': 'D01', 'category': 'factual', 'expected_sources': ['leave-policy.md']},
        {'id': 'D12', 'category': 'unsupported', 'expected_sources': []},
    ]
    rankings = {'D01': [{'source': 'leave-policy.md', 'similarity': 0.8}],
                'D12': [{'source': 'travel-policy.md', 'similarity': 0.4}]}
    best, _ = choose_threshold(cases, rankings)
    assert 0.4 < best['threshold'] <= 0.8
    assert best['summary']['recall_at_k'] == 1
    assert best['summary']['unsupported_rejection_rate'] == 1
    assert summarize_rankings(cases, rankings, 0.9)['recall_at_k'] == 0


def test_entity_metrics_count_partial_matches_as_false_positive_and_false_negative():
    expected = {('CPR', 10, 21), ('EMAIL', 30, 45)}
    predicted = {('CPR', 10, 21), ('EMAIL', 32, 45)}
    assert entity_counts(expected, predicted) == {
        'true_positives': 1, 'false_positives': 1, 'false_negatives': 1,
    }


def test_danish_privacy_report_exposes_limits_without_raw_fixtures(tmp_path):
    output = tmp_path / 'privacy.json'
    status = privacy_main(['--output', str(output)])
    text = output.read_text(encoding='utf-8')
    report = json.loads(text)
    assert report['real_llm_calls'] == 0
    assert report['provider'] == 'anthropic'
    assert report['summary']['detected_value_leakage_cases'] == 0
    assert report['summary']['true_positives'] + report['summary']['false_negatives'] == 16
    assert status == int(bool(report['summary']['false_positives'] or report['summary']['false_negatives']))
    assert '321399-0000' not in text
    assert 'Fiktivvej 999' not in text

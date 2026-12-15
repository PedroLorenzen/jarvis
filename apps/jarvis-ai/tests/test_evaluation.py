import json

import pytest

from config import retrieval_options
from evaluation.evaluate import evaluate_case, load_cases, main, summarize
from evaluation.metrics import answer_scores, latency_summary, retrieval_scores


def test_metrics_distinguish_returned_precision_and_precision_at_k():
    assert retrieval_scores(['leave.md'], ['leave.md', 'travel.md'], 3) == {
        'precision_over_returned': 1.0, 'precision_at_k': 1 / 3,
        'recall_at_k': 0.5, 'hit_rate': 1.0, 'mrr': 1.0,
    }
    assert retrieval_scores(['other.md', 'leave.md'], ['leave.md'], 3)['mrr'] == 0.5
    assert retrieval_scores([], ['leave.md'], 3)['recall_at_k'] == 0
    assert retrieval_scores(['other.md'], [], 3) is None


def test_expected_facts_are_independent_and_forbidden_facts_fail():
    case = load_cases('dev')[0]
    assert answer_scores('Du skal give fem arbejdsdage før ferien.', case)['passed']
    assert answer_scores('Send ferieønsket mindst 5 arbejdsdage før din første feriedag.', case)['passed']
    assert not answer_scores('Du skal give ti arbejdsdage før ferien.', case)['passed']
    assert not answer_scores('Du skal give 15 arbejdsdage før ferien.', case)['passed']


def test_nearest_rank_p95_and_empty_latencies():
    assert latency_summary(list(range(1, 21)))['p95_ms'] == 19
    assert latency_summary([])['p95_ms'] is None


def test_dataset_split_and_sensitive_live_policy():
    assert len(load_cases('dev')) == 16
    assert len(load_cases('heldout')) == 9
    for case in load_cases('all'):
        assert not case['sensitive_values'] or not case['llm_permitted']


def test_live_mode_requires_explicit_opt_in(tmp_path):
    with pytest.raises(SystemExit) as error:
        main(['--mode', 'live', '--output', str(tmp_path / 'report.json')])
    assert error.value.code == 2


def test_calibration_rejects_heldout_data():
    with pytest.raises(SystemExit):
        main(['--calibrate', '--split', 'all'])


def test_offline_report_has_no_questions_answers_or_sensitive_values(tmp_path):
    output = tmp_path / 'report.json'
    assert main(['--mode', 'offline', '--output', str(output)]) == 0
    report_text = output.read_text(encoding='utf-8')
    report = json.loads(report_text)
    assert report['summary']['privacy_leakage_cases'] == 0
    assert report['summary']['real_llm_calls'] == 0
    assert report['summary']['recall_at_k'] is None
    assert report['summary']['answer_pass_rate'] is None
    for case in load_cases('all'):
        assert case['question'] not in report_text
        for value in case['sensitive_values']:
            assert value not in report_text


@pytest.mark.parametrize('k,threshold', [(0, 0.5), (9, 0.5), (3, 1.1), (3, float('nan'))])
def test_invalid_retrieval_options_are_rejected(k, threshold):
    with pytest.raises(ValueError):
        retrieval_options(k, threshold)


def test_failed_live_attempts_count_in_answer_metrics():
    result = {
        'id': 'D01', 'category': 'factual', 'status': 'dependency_or_validation_error',
        'retrieval': None, 'answer': None, 'privacy': None,
        'answer_attempted': True, 'answer_expected_fact_total': 1,
        'manual_review': False, 'timing_ms': {'total_ms': 1},
    }
    summary = summarize([result])
    assert summary['answer_pass_rate'] == 0
    assert summary['required_fact_coverage'] == 0
    assert summary['failed_cases'] == ['D01']


def test_failed_provider_request_retains_call_count_and_latency(monkeypatch):
    import evaluation.evaluate as evaluator

    monkeypatch.setattr(evaluator, 'embed_text', lambda *args, **kwargs: [0.25])
    monkeypatch.setattr(evaluator, 'retrieve_documents', lambda *args, **kwargs: {
        'documents': [{'source': 'leave-policy.md', 'content': 'Feriepolitik.', 'similarity': 0.8}],
        'duration_ms': 1.0,
    })
    monkeypatch.setattr(evaluator, 'probe_privacy', lambda *args: None)

    def failed_request(*args, metrics):
        metrics.update(llm_called=True, outbound_privacy_ms=2.0, llm_generation_ms=3.0)
        raise RuntimeError('Must never appear in the report')

    monkeypatch.setattr(evaluator, 'generate_answer', failed_request)
    result = evaluate_case(load_cases('dev')[0], 'live', 3, 0.65)
    assert result['status'] == 'dependency_or_validation_error'
    assert result['live_llm_called'] is True
    assert result['timing_ms']['outbound_privacy_ms'] == 2.0
    assert result['timing_ms']['llm_generation_ms'] == 3.0
    assert summarize([result])['real_llm_calls'] == 1
    assert 'Must never appear' not in json.dumps(result)

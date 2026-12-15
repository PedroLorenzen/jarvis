import json
from pathlib import Path
from unittest.mock import Mock

import httpx
import pytest

import embeddings
import llm
import privacy
from evaluation.privacy_evaluate import evaluate_privacy_case
from evaluation.regression.privacy_compare import verify_frozen_inputs
from evaluation.regression.benchmark import run_profile

DIRECTORY = Path(__file__).resolve().parents[1] / 'evaluation'
CASES = json.loads((DIRECTORY / 'privacy_cases_da.json').read_text(encoding='utf-8'))['cases']
CASES += json.loads((DIRECTORY / 'regression/privacy_regression_da.json').read_text(encoding='utf-8'))['cases']


@pytest.mark.parametrize('case', CASES, ids=[case['id'] for case in CASES])
def test_danish_sensitive_variations_and_negatives_at_mocked_transport(case):
    result = evaluate_privacy_case(case)
    assert result['false_positives'] == result['false_negatives'] == 0
    assert not result['annotated_value_leakage']
    assert not result['detected_value_leakage']
    assert result['transport_calls'] == 1


def test_dataset_freeze_is_enforced():
    verify_frozen_inputs()


def test_native_vector_dimensions_are_detected_without_request_override(monkeypatch):
    def handle(request):
        payload = json.loads(request.content)
        assert 'dimensions' not in payload
        assert payload['model'] == 'qwen3-embedding:0.6b'
        return httpx.Response(200, json={'embeddings': [[0.25] * 1024]})
    client = httpx.Client(transport=httpx.MockTransport(handle))
    monkeypatch.setattr(embeddings.httpx, 'Client', lambda **kwargs: client)
    vector = embeddings.embed_text('Hvem godkender en rejse?', model='qwen3-embedding:0.6b', dimensions=None)
    assert len(vector) == 1024


def test_context_filter_failure_preserves_fail_closed(monkeypatch):
    monkeypatch.setattr(privacy, 'phone_is_identifier_or_date', Mock(side_effect=RuntimeError('private')))
    constructor = Mock()
    monkeypatch.setattr(llm.httpx, 'Client', constructor)
    with pytest.raises(privacy.PrivacyError):
        llm.generate_answer('Testtelefon +45 (00) 00 00 00', [])
    constructor.assert_not_called()


def test_ram_preflight_blocks_before_model_access(monkeypatch):
    import evaluation.regression.benchmark as benchmark
    monkeypatch.setattr(benchmark, 'memory_snapshot', lambda: {
        'available_physical_bytes': 512 * 1024 ** 2, 'ollama_working_set_bytes': 0,
    })
    client = Mock()
    result = run_profile({'model': 'qwen3-embedding:0.6b', 'dimensions': None, 'threshold': 0.5}, [], client, 'http://127.0.0.1:11434')
    assert result['status'] == 'blocked_before_model_load'
    assert result['detected_dimensions'] is None
    assert result['model_loaded_by_this_run'] is False
    client.post.assert_not_called()


def test_no_embedding_dimensions_environment_override(monkeypatch):
    monkeypatch.setenv('EMBEDDING_DIMENSIONS', '1024')
    def handle(request):
        assert json.loads(request.content)['dimensions'] == 768
        return httpx.Response(200, json={'embeddings': [[0.25] * 768]})
    client = httpx.Client(transport=httpx.MockTransport(handle))
    monkeypatch.setattr(embeddings.httpx, 'Client', lambda **kwargs: client)
    assert len(embeddings.embed_text('Hvad er feriefristen?')) == 768


@pytest.mark.parametrize('runner', ['evaluation.evaluate','evaluation.privacy_evaluate','evaluation.danish_benchmark'])
def test_existing_reports_cannot_be_overwritten(tmp_path, runner):
    from importlib import import_module
    output = tmp_path / 'baseline.json'
    output.write_text('{}\n', encoding='utf-8')
    with pytest.raises(SystemExit) as error:
        import_module(runner).main(['--output', str(output)])
    assert error.value.code == 2
    assert output.read_text(encoding='utf-8') == '{}\n'

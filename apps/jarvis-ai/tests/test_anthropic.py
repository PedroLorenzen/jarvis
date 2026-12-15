import json
from unittest.mock import Mock

import httpx
import pytest
from fastapi.testclient import TestClient

import llm
import main
import privacy
import rag
from privacy import PrivacyError
from validation import ResponseValidationError

VALUES = [('CPR', '321399-0000'), ('EMAIL', 'prøve@eksempel.invalid'),
          ('PHONE', '+45 00 00 00 00'), ('ADDRESS', 'Fiktivvej 999'),
          ('CARD', '0000 0000 0000 0000')]
DOCUMENTS = [{'source': 'demo.md', 'content': 'Fem arbejdsdage.', 'similarity': 0.9}]


@pytest.fixture
def boundary(monkeypatch):
    monkeypatch.setenv('ANTHROPIC_API_KEY', 'synthetic-anthropic-placeholder')
    monkeypatch.setenv('ANTHROPIC_MODEL', 'claude-haiku-5-5')
    captured = []
    message = {'type': 'message', 'role': 'assistant', 'stop_reason': 'end_turn',
               'content': [{'type': 'thinking', 'thinking': '', 'signature': 'synthetic'},
                           {'type': 'text', 'text': 'Fem arbejdsdage. Se demo.md'}]}

    def handle(request):
        captured.append(request)
        return httpx.Response(200, json=message)

    client = httpx.Client(transport=httpx.MockTransport(handle))
    constructor = Mock(return_value=client)
    monkeypatch.setattr(llm.httpx, 'Client', constructor)
    return captured, message, constructor


def test_messages_api_contract_and_danish_prompt(boundary):
    captured, _, constructor = boundary
    assert llm.generate_answer('Hvor langt er ferievarslet?', DOCUMENTS).startswith('Fem arbejdsdage.')
    constructor.assert_called_once_with(timeout=30.0, follow_redirects=False)
    request = captured[0]
    assert str(request.url) == 'https://api.anthropic.com/v1/messages'
    assert request.headers['authorization'] == 'Bearer synthetic-anthropic-placeholder'
    assert request.headers['anthropic-version'] == '2026-10-21'
    payload = json.loads(request.content)
    assert payload['model'] == 'claude-haiku-5-5'
    assert payload['max_tokens'] == 1200
    assert payload['output_config'] == {'effort': 'low'}
    assert 'Always answer in natural Danish' in payload['system']
    assert len(payload['messages']) == 1 and payload['messages'][0]['role'] == 'user'
    assert json.loads(payload['messages'][0]['content']) == {
        'question': 'Hvor langt er ferievarslet?',
        'reference_documents': [{'source': 'demo.md', 'content': 'Fem arbejdsdage.'}],
    }


@pytest.mark.parametrize('category,value', VALUES)
def test_sensitive_values_absent_from_actual_anthropic_transport(category, value, boundary):
    captured, _, _ = boundary
    metrics = {}
    llm.generate_answer('Opdigtet spørgsmål ' + value, [{
        'source': 'demo.md', 'content': value, 'metadata': {value: [value]},
    }], metrics=metrics)
    payload = captured[0].content.decode('utf-8')
    assert value not in payload
    assert f'[REDACTED_{category}]' in payload
    assert metrics['outbound_redactions'][category] == 4


@pytest.mark.parametrize('failure', ['recognizer', 'residual', 'oversized'])
def test_privacy_failure_blocks_before_anthropic_client(monkeypatch, boundary, failure):
    captured, _, constructor = boundary
    question, documents = 'Et opdigtet spørgsmål', DOCUMENTS
    if failure == 'recognizer':
        monkeypatch.setattr(privacy.RECOGNIZERS[0], 'analyze', Mock(side_effect=RuntimeError('private')))
    elif failure == 'residual':
        monkeypatch.setattr(privacy, 'sanitize_text', lambda text: (text, {}))
        question = 'prøve@eksempel.invalid'
    else:
        documents = [{'source': 'demo.md', 'content': 'x' * 100001}]
    with pytest.raises(PrivacyError):
        llm.generate_answer(question, documents)
    constructor.assert_not_called()
    assert captured == []


@pytest.mark.parametrize('field,value', [
    ('stop_reason', 'max_tokens'), ('stop_reason', 'refusal'), ('stop_reason', 'tool_use'),
    ('role', 'user'), ('type', 'error'), ('content', []),
    ('content', [{'type': 'text', 'text': ''}]), ('content', [{'type': 'text', 'text': 42}]),
    ('content', [{'type': 'tool_use'}]),
])
def test_incomplete_or_invalid_anthropic_response_rejected(boundary, field, value):
    _, message, _ = boundary
    message[field] = value
    with pytest.raises(ValueError):
        llm.generate_answer('Hvor langt er ferievarslet?', DOCUMENTS)


@pytest.mark.parametrize('answer', [value for _, value in VALUES] + ['Se invented.md'])
def test_anthropic_answer_privacy_and_sources_validated(boundary, answer):
    _, message, _ = boundary
    message['content'] = [{'type': 'text', 'text': answer}]
    with pytest.raises(ResponseValidationError):
        llm.generate_answer('Hvor langt er ferievarslet?', DOCUMENTS)


@pytest.mark.parametrize('status', [302, 401, 429, 500])
def test_provider_failure_has_no_fallback_or_error_body_disclosure(monkeypatch, status):
    monkeypatch.setenv('ANTHROPIC_API_KEY', 'synthetic-anthropic-placeholder')
    monkeypatch.setenv('ANTHROPIC_MODEL', 'claude-haiku-5-5')
    requests = []

    def handle(request):
        requests.append(request)
        return httpx.Response(status, headers={'Location': 'https://other.invalid'},
                              json={'error': {'message': 'private upstream detail'}})

    client = httpx.Client(transport=httpx.MockTransport(handle), follow_redirects=False)
    monkeypatch.setattr(llm.httpx, 'Client', lambda **kwargs: client)
    monkeypatch.setattr(rag, 'embed_text', lambda *args, **kwargs: [0.25])
    monkeypatch.setattr(rag, 'retrieve_documents', lambda *args: {'documents': DOCUMENTS, 'duration_ms': 1})
    response = TestClient(main.app).post('/answer', json={'question': 'Hvor langt er ferievarslet?'})
    assert response.status_code == 502
    assert 'private upstream detail' not in response.text
    assert 'synthetic-anthropic-placeholder' not in response.text
    assert len(requests) == 1

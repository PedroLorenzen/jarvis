from unittest.mock import ANY, Mock

import httpx
import psycopg
import pytest
from fastapi.testclient import TestClient

import main
import rag

client = TestClient(main.app)


def test_health():
    response = client.get('/health')
    assert response.status_code == 200
    assert response.json() == {'status': 'ok'}


@pytest.mark.parametrize('body', [
    {}, {'question': None}, {'question': 12}, {'question': ''},
    {'question': '   '}, {'question': 'x' * 2001},
    {'question': 'hej', 'extra': True},
])
def test_invalid_requests_do_not_call_ollama(monkeypatch, body):
    embed = Mock()
    monkeypatch.setattr(rag, 'embed_text', embed)
    assert client.post('/answer', json=body).status_code == 422
    embed.assert_not_called()


def test_rag_pipeline_with_mocked_services(monkeypatch):
    documents = [{'source': 'leave-policy.md', 'content': 'Giv fem arbejdsdages varsel.', 'similarity': 0.9}]
    embed = Mock(return_value=[1.0])
    retrieve = Mock(return_value={'documents': documents, 'duration_ms': 1.0})
    generate = Mock(return_value='Fem arbejdsdage. [leave-policy.md]')
    monkeypatch.setattr(rag, 'embed_text', embed)
    monkeypatch.setattr(rag, 'retrieve_documents', retrieve)
    monkeypatch.setattr(rag, 'generate_answer', generate)

    response = client.post('/answer', json={'question': '  Hvor langt er varslet?  '})
    assert response.status_code == 200
    result = response.json()
    assert {key: result[key] for key in ('answer', 'sources')} == {
        'answer': 'Fem arbejdsdage. [leave-policy.md]', 'sources': ['leave-policy.md'],
    }
    embed.assert_called_once_with('Hvor langt er varslet?', is_query=True)
    retrieve.assert_called_once_with([1.0])
    generate.assert_called_once_with('Hvor langt er varslet?', documents, metrics=ANY)
    assert result['metrics']['retrieved_source_count'] == 1
    assert result['metrics']['similarity_scores'] == [0.9]
    assert result['metrics']['total_ms'] >= result['metrics']['input_privacy_ms']


def test_empty_store_does_not_call_anthropic(monkeypatch):
    monkeypatch.setattr(rag, 'embed_text', lambda *args, **kwargs: [1.0])
    monkeypatch.setattr(rag, 'retrieve_documents', lambda vector: {'documents': [], 'duration_ms': 1.0})
    generate = Mock()
    monkeypatch.setattr(rag, 'generate_answer', generate)
    result = client.post('/answer', json={'question': 'Hvornår?'}).json()
    assert result['answer'] == rag.INSUFFICIENT_ANSWER
    assert result['sources'] == []
    assert result['metrics']['llm_called'] is False
    generate.assert_not_called()


@pytest.mark.parametrize('stage,error,status', [
    ('embed_text', httpx.ConnectError('private details'), 502),
    ('embed_text', httpx.ReadTimeout('private details'), 503),
    ('embed_text', ValueError('private details'), 502),
    ('retrieve_documents', psycopg.OperationalError('private details'), 503),
    ('generate_answer', httpx.ConnectError('private details'), 502),
])
def test_upstream_errors_are_sanitized(monkeypatch, stage, error, status):
    monkeypatch.setattr(rag, 'embed_text', Mock(return_value=[1.0]))
    monkeypatch.setattr(rag, 'retrieve_documents', Mock(return_value={'documents': [
        {'source': 'demo.md', 'content': 'Opdigtet reference', 'similarity': 0.9},
    ], 'duration_ms': 1.0}))
    monkeypatch.setattr(rag, stage, Mock(side_effect=error))
    response = client.post('/answer', json={'question': 'Hvornår?'})
    assert response.status_code == status
    assert 'private details' not in response.text

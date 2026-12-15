import json
from unittest.mock import Mock

import httpx
import pytest

import embeddings
from config import EMBEDDING_DIMENSIONS


@pytest.mark.parametrize('model,is_query,prefix', [
    ('nomic-embed-text:v1.5', True, 'search_query: '),
    ('nomic-embed-text:v1.5', False, 'search_document: '),
    ('embeddinggemma', True, 'task: search result | query: '),
    ('embeddinggemma', False, 'title: none | text: '),
    ('qwen3-embedding:0.6b', True, 'Instruct: Retrieve Danish company procedures that answer the question.\nQuery: '),
    ('qwen3-embedding:0.6b', False, ''),
])
def test_embedding_request_uses_fixed_model_and_prefix(monkeypatch, model, is_query, prefix):
    vector = [0.25] * EMBEDDING_DIMENSIONS

    def handle(request):
        assert request.url.path == '/api/embed'
        assert json.loads(request.content) == {
            'model': model, 'input': prefix + 'Ferieønsker med æ, ø og å',
            'truncate': False, 'dimensions': EMBEDDING_DIMENSIONS, 'keep_alive': '2m',
            'options': {'num_ctx': 2048, 'num_gpu': 0, 'num_thread': 4},
        }
        return httpx.Response(200, json={'embeddings': [vector]})

    client = httpx.Client(transport=httpx.MockTransport(handle))
    monkeypatch.setattr(embeddings.httpx, 'Client', lambda **kwargs: client)
    assert embeddings.embed_text('Ferieønsker med æ, ø og å', is_query=is_query, model=model) == vector


@pytest.mark.parametrize('vector', [[1.0], [0.0] * EMBEDDING_DIMENSIONS, ['bad'] * EMBEDDING_DIMENSIONS])
def test_invalid_embedding_is_rejected(monkeypatch, vector):
    transport = httpx.MockTransport(lambda request: httpx.Response(200, json={'embeddings': [vector]}))
    client = httpx.Client(transport=transport)
    monkeypatch.setattr(embeddings.httpx, 'Client', lambda **kwargs: client)
    with pytest.raises(ValueError):
        embeddings.embed_text('Ferieønsker med æ, ø og å')


def test_larger_or_unapproved_models_are_rejected_before_http(monkeypatch):
    client = Mock()
    monkeypatch.setattr(embeddings.httpx, 'Client', client)
    with pytest.raises(ValueError, match='approved'):
        embeddings.embed_text('Hvornår skal udlæg afregnes?', model='qwen3-embedding:4b')
    client.assert_not_called()

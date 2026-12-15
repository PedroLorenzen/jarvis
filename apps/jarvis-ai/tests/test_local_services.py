"""Opt-in real Ollama + pgvector knowledge-update check. No external LLM call."""
import os

import psycopg
import pytest

import ingest
import store
from embeddings import embed_text


def test_real_embedding_changes_after_document_update(monkeypatch, tmp_path, test_database):
    if os.getenv('JARVIS_TEST_OLLAMA') != '1':
        pytest.skip('Set JARVIS_TEST_OLLAMA=1 to use the real local embedding model')

    def connect():
        return psycopg.connect(test_database)

    monkeypatch.setattr(ingest, 'connect_database', connect)
    monkeypatch.setattr(store, 'connect_database', connect)
    document = tmp_path / 'demo-update.md'
    document.write_text('Opdigtede udlæg skal afregnes inden for 14 kalenderdage.', encoding='utf-8')
    assert ingest.ingest_documents(tmp_path) == 1
    with connect() as connection:
        before = connection.execute('SELECT id, content, embedding::text FROM documents').fetchone()
    document.write_text('Opdigtede udlæg skal afregnes inden for 21 kalenderdage.', encoding='utf-8')
    assert ingest.ingest_documents(tmp_path) == 1
    with connect() as connection:
        after = connection.execute('SELECT id, content, embedding::text FROM documents').fetchone()
        assert connection.execute('SELECT count(*) FROM documents').fetchone()[0] == 1
    assert before[0] == after[0]
    assert before[1] != after[1]
    assert before[2] != after[2]
    result = store.retrieve_documents(embed_text('Hvornår skal udlæg afregnes?', is_query=True),
                                      top_k=1, min_similarity=0)
    assert result['documents'][0]['source'] == 'demo-update.md'
    assert '21 kalenderdage' in result['documents'][0]['content']

"""Opt-in real PostgreSQL/pgvector checks; embeddings are synthetic test vectors."""
import psycopg
import pytest

import ingest
import store
from config import EMBEDDING_DIMENSIONS


def test_ingestion_upsert_and_cosine_retrieval(monkeypatch, tmp_path, test_database):
    def connect():
        return psycopg.connect(test_database)

    monkeypatch.setattr(ingest, 'connect_database', connect)
    monkeypatch.setattr(store, 'connect_database', connect)
    first = [1.0, 0.0] + [0.0] * (EMBEDDING_DIMENSIONS - 2)
    second = [0.0, 1.0] + [0.0] * (EMBEDDING_DIMENSIONS - 2)
    monkeypatch.setattr(ingest, 'embed_text', lambda text: first if 'ferie' in text else second)
    (tmp_path / 'leave.md').write_text('Opdigtet ferieprocedure', encoding='utf-8')
    (tmp_path / 'equipment.md').write_text('Opdigtet udstyrsprocedure', encoding='utf-8')
    assert ingest.ingest_documents(tmp_path) == 2
    with connect() as connection:
        before = connection.execute("SELECT id, embedding::text FROM documents WHERE source = 'leave.md'").fetchone()
    (tmp_path / 'leave.md').write_text('Opdateret opdigtet ferieprocedure', encoding='utf-8')
    updated = [0.8, 0.6] + [0.0] * (EMBEDDING_DIMENSIONS - 2)
    monkeypatch.setattr(ingest, 'embed_text', lambda text: updated if 'ferie' in text else second)
    assert ingest.ingest_documents(tmp_path) == 2
    with connect() as connection:
        assert connection.execute('SELECT count(*) FROM documents').fetchone()[0] == 2
        after = connection.execute("SELECT id, embedding::text FROM documents WHERE source = 'leave.md'").fetchone()
        assert before[0] == after[0]
        assert before[1] != after[1]
    retrieval = store.retrieve_documents(first, top_k=3, min_similarity=0)
    results = retrieval['documents']
    assert results[0]['source'] == 'leave.md'
    assert results[0]['content'] == 'Opdateret opdigtet ferieprocedure'
    assert results[0]['similarity'] == pytest.approx(0.8)
    assert len(results) == 2
    assert retrieval['duration_ms'] >= 0
    assert store.retrieve_documents(first, min_similarity=0.9)['documents'] == []
    assert len(store.retrieve_documents(first, top_k=1, min_similarity=0)['documents']) == 1
    with connect() as connection:
        connection.execute("COMMENT ON TABLE documents IS 'another embedding model'")
    with pytest.raises(ValueError, match='re-ingest'):
        store.retrieve_documents(first)
    assert ingest.ingest_documents(tmp_path) == 2
    assert store.retrieve_documents(first, min_similarity=0)['documents']

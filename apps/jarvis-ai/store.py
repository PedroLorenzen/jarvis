import json
from time import perf_counter

import psycopg
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict

from config import EMBEDDING_DIMENSIONS, EMBEDDING_MODEL, required_env, retrieval_options


def embedding_metadata() -> str:
    return f'JARVIS embedding model={EMBEDDING_MODEL}; dimensions={EMBEDDING_DIMENSIONS}'


def stored_embedding_metadata(connection):
    return connection.execute("SELECT obj_description('documents'::regclass, 'pg_class')").fetchone()[0]


def mark_embedding_model(connection):
    connection.execute(sql.SQL('COMMENT ON TABLE documents IS {}').format(sql.Literal(embedding_metadata())))


def require_matching_model(connection):
    metadata = stored_embedding_metadata(connection)
    if metadata != embedding_metadata():
        if metadata is None and not connection.execute('SELECT EXISTS (SELECT 1 FROM documents)').fetchone()[0]:
            return
        raise ValueError('Stored embeddings use another or unknown model; re-ingest the complete corpus')


def connect_database():
    database_url = required_env('DATABASE_URL')
    # Preserve connection options such as the isolated schema used by HTTP tests.
    options = conninfo_to_dict(database_url).get('options', '')
    return psycopg.connect(
        database_url,
        connect_timeout=5,
        options=f'{options} -c statement_timeout=5000',
    )


def save_document(connection, source: str, content: str, embedding: list[float]):
    connection.execute(
        '''INSERT INTO documents (source, content, embedding)
           VALUES (%s, %s, %s::vector)
           ON CONFLICT (source) DO UPDATE
           SET content = EXCLUDED.content, embedding = EXCLUDED.embedding''',
        (source, content, json.dumps(embedding, allow_nan=False)),
    )


def retrieve_documents(embedding: list[float], *, top_k=None, min_similarity=None) -> dict:
    started = perf_counter()
    k, threshold = retrieval_options(top_k, min_similarity)
    vector = json.dumps(embedding, allow_nan=False)
    with connect_database() as connection:
        require_matching_model(connection)
        rows = connection.execute(
            '''SELECT source, content, 1 - (embedding <=> %s::vector) AS similarity
               FROM documents
               WHERE 1 - (embedding <=> %s::vector) >= %s
               ORDER BY embedding <=> %s::vector, id LIMIT %s''',
            (vector, vector, threshold, vector, k),
        ).fetchall()
    return {
        'documents': [
            {'source': source, 'content': content, 'similarity': float(similarity)}
            for source, content, similarity in rows
        ],
        'duration_ms': round((perf_counter() - started) * 1000, 3),
        'top_k': k, 'min_similarity': threshold,
    }

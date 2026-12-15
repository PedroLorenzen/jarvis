from pathlib import Path

import httpx
import psycopg

from embeddings import embed_text
from store import connect_database, embedding_metadata, mark_embedding_model, save_document, stored_embedding_metadata

DOCUMENTS_DIR = Path(__file__).with_name('documents')


def ingest_documents(directory: Path = DOCUMENTS_DIR) -> int:
    documents = sorted(directory.glob('*.md'))
    if not documents:
        raise ValueError('No Markdown documents found')
    with connect_database() as connection:
        if stored_embedding_metadata(connection) != embedding_metadata():
            existing_sources = {row[0] for row in connection.execute('SELECT source FROM documents').fetchall()}
            if existing_sources - {path.name for path in documents}:
                raise ValueError('Changing model requires re-ingesting every stored source')
        for path in documents:
            content = path.read_text(encoding='utf-8').strip()
            if not content:
                raise ValueError('A document is empty')
            embedding = embed_text(content)
            save_document(connection, path.name, content, embedding)
        mark_embedding_model(connection)
    return len(documents)


if __name__ == '__main__':
    try:
        count = ingest_documents()
        print(f'Ingested {count} synthetic documents.')
    except (httpx.HTTPError, psycopg.Error, ValueError, KeyError, IndexError, TypeError):
        raise SystemExit(
            'Ingestion failed. Check configuration, PostgreSQL and Ollama.',
        ) from None

CREATE EXTENSION IF NOT EXISTS vector;

-- nomic-embed-text:v1.5 produces 768 dimensions. Re-ingest if this changes.
CREATE TABLE IF NOT EXISTS documents (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    source text NOT NULL UNIQUE,
    content text NOT NULL,
    embedding vector(768) NOT NULL
);

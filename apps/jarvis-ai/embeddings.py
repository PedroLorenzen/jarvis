import math
import os

import httpx

from config import EMBEDDING_DIMENSIONS, EMBEDDING_MODEL, validate_embedding_model


def embedding_input(text: str, model: str, is_query: bool) -> str:
    validate_embedding_model(model)
    if model == 'nomic-embed-text:v1.5':
        return ('search_query: ' if is_query else 'search_document: ') + text
    if model == 'embeddinggemma':
        return ('task: search result | query: ' if is_query else 'title: none | text: ') + text
    if is_query:
        return 'Instruct: Retrieve Danish company procedures that answer the question.\nQuery: ' + text
    return text


def embed_text(text: str, *, is_query: bool = False, model: str | None = None,
               dimensions: int | None = EMBEDDING_DIMENSIONS) -> list[float]:
    model = validate_embedding_model(model or EMBEDDING_MODEL)
    if dimensions is not None and (type(dimensions) is not int or not 32 <= dimensions <= 4096):
        raise ValueError('Invalid embedding dimensions')
    request = {
        'model': model, 'input': embedding_input(text, model, is_query),
        'truncate': False, 'keep_alive': '2m',
        'options': {'num_ctx': 2048, 'num_gpu': 0, 'num_thread': 4},
    }
    # Omit dimensions for native output; the benchmark detects len(vector).
    # The application still explicitly requests its existing 768-D vectors.
    if dimensions is not None:
        request['dimensions'] = dimensions
    with httpx.Client(timeout=30.0) as client:
        response = client.post(
            f"{os.getenv('OLLAMA_URL', 'http://127.0.0.1:11434').rstrip('/')}/api/embed",
            json=request,
        )
        response.raise_for_status()
        embedding = response.json()['embeddings'][0]

    if (
        not isinstance(embedding, list) or not 32 <= len(embedding) <= 4096
        or (dimensions is not None and len(embedding) != dimensions)
        or any(
            type(value) not in (int, float) or not math.isfinite(value)
            for value in embedding
        )
        or not any(embedding)
    ):
        raise ValueError('Ollama returned an invalid embedding')
    return embedding

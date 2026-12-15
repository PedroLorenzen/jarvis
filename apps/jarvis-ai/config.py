import os
from pathlib import Path

from dotenv import dotenv_values

AI_ENV_KEYS = (
    'NODE_ENV', 'APP_ENV', 'DATABASE_URL', 'OLLAMA_URL', 'EMBEDDING_MODEL',
    'RETRIEVAL_TOP_K', 'MIN_COSINE_SIMILARITY', 'MAX_OUTBOUND_CHARACTERS',
    'ANTHROPIC_API_KEY', 'ANTHROPIC_MODEL',
    'JARVIS_TEST_DATABASE_URL', 'JARVIS_TEST_OLLAMA',
)


def load_ai_settings(path: Path) -> None:
    # One root file; export only AI settings, never Zoho or knowledge credentials.
    values = dotenv_values(path, interpolate=False)
    for name in AI_ENV_KEYS:
        value = values.get(name)
        if value and name not in os.environ:
            os.environ[name] = value


load_ai_settings(Path(__file__).resolve().parents[2] / '.env')


# Only these small candidates are permitted. All use the existing 768-D schema.
CANDIDATE_MODELS = ('nomic-embed-text:v1.5', 'embeddinggemma', 'qwen3-embedding:0.6b')
EMBEDDING_MODEL = os.getenv('EMBEDDING_MODEL', 'nomic-embed-text:v1.5')
EMBEDDING_DIMENSIONS = 768
TOP_K = 3


def validate_embedding_model(model: str) -> str:
    if model not in CANDIDATE_MODELS:
        raise ValueError('Only the three approved small embedding models are permitted')
    return model


def retrieval_options(top_k=None, min_similarity=None) -> tuple[int, float]:
    k = int(os.getenv('RETRIEVAL_TOP_K', str(TOP_K))) if top_k is None else top_k
    threshold = (
        float(os.getenv('MIN_COSINE_SIMILARITY', '0.65'))
        if min_similarity is None else min_similarity
    )
    if type(k) is not int or not 1 <= k <= 8:
        raise ValueError('Top K must be an integer from 1 to 8')
    if not -1 <= threshold <= 1:
        raise ValueError('Minimum cosine similarity must be from -1 to 1')
    return k, threshold


def required_env(name: str) -> str:
    value = os.getenv(name, '').strip()
    if not value:
        raise ValueError(f'{name} must be set')
    return value

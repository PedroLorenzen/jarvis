import json
import logging
from time import perf_counter
from uuid import uuid4

from embeddings import embed_text
from llm import generate_answer
from privacy import PrivacyError, sanitize_text
from store import retrieve_documents
from validation import validate_answer

INSUFFICIENT_ANSWER = 'Der er ikke tilstrækkelige oplysninger i de angivne dokumenter.'
logger = logging.getLogger('jarvis.metrics')
logger.setLevel(logging.INFO)
if not logger.handlers:
    logger.addHandler(logging.StreamHandler())
logger.propagate = False


def answer_question(question: str) -> dict:
    started = perf_counter()
    metrics = {
        'request_id': uuid4().hex,
        'input_privacy_ms': 0.0, 'embedding_ms': 0.0, 'retrieval_ms': 0.0,
        'outbound_privacy_ms': 0.0, 'llm_generation_ms': 0.0,
        'input_redactions': {}, 'outbound_redactions': {},
        'retrieved_source_count': 0, 'similarity_scores': [],
        'llm_called': False, 'external_request_blocked': False,
    }
    try:
        stage = perf_counter()
        try:
            safe_question, counts = sanitize_text(question)
            metrics['input_redactions'] = counts
        finally:
            metrics['input_privacy_ms'] = round((perf_counter() - stage) * 1000, 3)
        stage = perf_counter()
        try:
            embedding = embed_text(safe_question, is_query=True)
        finally:
            metrics['embedding_ms'] = round((perf_counter() - stage) * 1000, 3)
        stage = perf_counter()
        try:
            retrieval = retrieve_documents(embedding)
        finally:
            metrics['retrieval_ms'] = round((perf_counter() - stage) * 1000, 3)
        documents = retrieval['documents']
        metrics['retrieved_source_count'] = len(documents)
        metrics['similarity_scores'] = [round(document['similarity'], 6) for document in documents]
        answer = (
            generate_answer(safe_question, documents, metrics=metrics)
            if documents else INSUFFICIENT_ANSWER
        )
        sources = [document['source'] for document in documents]
        validate_answer(answer, sources, documents)
        return {'answer': answer, 'sources': sources, 'metrics': metrics}
    except PrivacyError:
        metrics['external_request_blocked'] = True
        raise
    finally:
        metrics['total_ms'] = round((perf_counter() - started) * 1000, 3)
        # Fixed fields only: no question, answer, prompt, source content or credentials.
        logger.info(json.dumps(metrics, allow_nan=False))

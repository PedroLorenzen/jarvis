import re

from privacy import PrivacyError, require_clean


class ResponseValidationError(ValueError):
    pass


def validate_answer(answer: str, sources: list[str], documents: list[dict]) -> None:
    if not isinstance(answer, str) or not answer.strip() or len(answer) > 8000:
        raise ResponseValidationError('Invalid answer')
    retrieved = {document['source'] for document in documents}
    if any(source not in retrieved for source in sources):
        raise ResponseValidationError('Unretrieved source')
    for source in sources:
        if not re.fullmatch(r'[a-z0-9][a-z0-9_-]*\.md', source):
            raise ResponseValidationError('Invalid source filename')
    mentioned = set(re.findall(r'[\w.-]+\.md\b', answer))
    if not mentioned.issubset(retrieved):
        raise ResponseValidationError('Answer mentions an unretrieved source')
    try:
        for text in [answer, *sources]:
            require_clean(text)
    except PrivacyError:
        raise ResponseValidationError('Response privacy validation failed') from None

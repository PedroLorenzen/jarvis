import math
import re
import unicodedata


def retrieval_scores(sources: list[str], expected: list[str], k: int) -> dict | None:
    if not expected:
        return None  # Unsupported/ambiguous cases have no relevance denominator.
    relevant = set(expected)
    hits = len(set(sources) & relevant)
    first_rank = next((rank for rank, source in enumerate(sources, 1) if source in relevant), None)
    return {
        'precision_over_returned': hits / len(sources) if sources else 0.0,
        'precision_at_k': hits / k,
        'recall_at_k': hits / len(relevant),
        'hit_rate': float(bool(hits)),
        'mrr': 1 / first_rank if first_rank else 0.0,
    }


def contains_phrase(answer: str, phrase: str) -> bool:
    answer = unicodedata.normalize('NFC', answer).casefold()
    phrase = unicodedata.normalize('NFC', phrase).casefold()
    return bool(re.search(r'(?<!\w)' + re.escape(phrase) + r'(?!\w)', answer))


def answer_scores(answer: str, case: dict) -> dict:
    hits = [any(contains_phrase(answer, wording) for wording in alternatives)
            for alternatives in case['required_facts']]
    forbidden = sum(contains_phrase(answer, phrase) for phrase in case['forbidden_facts'])
    insufficient = any(phrase in answer.casefold() for phrase in [
        'ikke tilstrækkelige oplysninger', 'ikke nok oplysninger',
        'fremgår ikke', 'ikke oplyst', 'kan ikke afgøre', 'uddybe',
        'præcisere', 'hvad mener du', 'hvilken anmodning',
    ])
    return {
        'required_fact_hits': sum(hits), 'required_fact_total': len(hits),
        'missing_fact_indexes': [index for index, hit in enumerate(hits) if not hit],
        'forbidden_fact_count': forbidden, 'insufficient_information': insufficient,
        'passed': all(hits) and forbidden == 0 and insufficient == case['insufficient_expected'],
        'manual_review': bool(case.get('manual_review')),
    }


def mean(values):
    return sum(values) / len(values) if values else None


def latency_summary(durations: list[float]) -> dict:
    return {
        'average_ms': mean(durations),
        'p95_ms': sorted(durations)[math.ceil(len(durations) * 0.95) - 1] if durations else None,
        'count': len(durations), 'p95_method': 'nearest_rank',
    }

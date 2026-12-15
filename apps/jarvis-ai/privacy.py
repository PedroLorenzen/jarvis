"""Limited deterministic Presidio patterns, not a guarantee of anonymization."""
from collections import Counter
import json
import math
import os
import re

from presidio_analyzer import Pattern, PatternRecognizer


class PrivacyError(ValueError):
    pass


# Match shapes, including deliberately invalid synthetic identifiers. No NLP model.
# Preserve earlier address patterns; the current evaluation measures Danish only.
SPACE = r'[\s\u200b\ufeff]*'
MAIL_AT = r'(?:@|[ \t]*(?:\[|\()[ \t]*(?:snabel[- ]?a|at)[ \t]*(?:\]|\))[ \t]*|[ \t]+(?:snabel[- ]?a|at)[ \t]+)'
MAIL_DOT = r'(?:\.|[ \t]*(?:\[(?:punktum|dot)\]|\((?:punktum|dot)\))[ \t]*|[ \t]+(?:punktum|dot)[ \t]+)'
NAME_WORD = r'(?!(?:til|på|send|adresse|leveringsadresse|mødested)\b)(?-i:[A-ZÆØÅ][A-Za-zÆØÅæøå\x27-]*)'
STREET = r'(?:[A-ZÆØÅ][A-ZÆØÅæøå\x27-]*(?:vej|gade|vænget|allé|stræde|torv)|allé|alle|torv|vænget)'
PATTERNS = {
    'CPR': rf'(?<!\d)(?:\d{SPACE}){{5}}\d{SPACE}[-–]?{SPACE}(?:\d{SPACE}){{3}}\d(?!\d)',
    'EMAIL': rf'\b[A-ZÆØÅ0-9._%+-]+{MAIL_AT}[A-ZÆØÅ0-9-]+(?:{MAIL_DOT}[A-ZÆØÅ0-9-]+)*{MAIL_DOT}[A-ZÆØÅ]{{2,}}\b',
    'CARD': r'(?<!\d)(?:\d[ -]?){12,18}\d(?!\d)',
    'PHONE': r'(?<!\d)(?:(?:\(\+?45\)|(?:\+|00)45)[ \t.-]*)?(?:\(?\d{2}\)?[ \t.-]*){3}\(?\d{2}\)?(?!\d)',
    'ADDRESS': (
        r'\b(?:[A-ZÆØÅ][A-ZÆØÅæøå-]*[ \t]+){1,3}'
        r'(?:Street|Road|Lane|Avenue|Drive)[ \t]+\d{1,4}[A-Z]?\b'
        rf'|\b(?:{NAME_WORD}[ \t]+){{0,3}}{STREET}[ \t]+\d{{1,4}}[A-Z]?\b'
    ),
}
RECOGNIZERS = [
    PatternRecognizer(
        supported_entity=category,
        patterns=[Pattern(category, pattern, 1.0)],
        global_regex_flags=re.IGNORECASE | re.MULTILINE,
    )
    for category, pattern in PATTERNS.items()
]

DATE = re.compile(r'(?<!\d)(?:\d{4}[-/.]\d{2}[-/.]\d{2}|\d{2}[-/.]\d{2}[-/.]\d{4})(?!\d)')
IDENTIFIER_CUE = re.compile(
    r'\b(?:ordre(?:nummer(?:et)?|nr\.?|[-_ ]?id)?|order[-_ ]?(?:number|id)|'
    r'cvr(?:[-_ ]?(?:nr\.?|nummer|number))?|faktura(?:nummer|nr\.?)|sagsnr\.?)\b', re.I,
)
PHONE_CUE = re.compile(r'\b(?:telefon\w*|tlf\.?|mobil\w*|kontakttelefon\w*)\b', re.I)


def phone_is_identifier_or_date(text, match):
    value = text[match.start:match.end]
    # Explicit international phone syntax takes priority over an identifier cue.
    if re.match(r'(?:\+45|0045|\(\+?45\))', value):
        return False
    if any(match.start < date.end() and match.end > date.start() for date in DATE.finditer(text)):
        return True
    # Use the nearest preceding field cue within a bounded clause, not the digits.
    prefix = re.split(r'[;!?\n]', text[max(0, match.start - 100):match.start])[-1]
    identifiers = list(IDENTIFIER_CUE.finditer(prefix))
    phones = list(PHONE_CUE.finditer(prefix))
    return bool(identifiers and (not phones or identifiers[-1].end() > phones[-1].end()))


def detect_sensitive(text: str) -> list:
    try:
        matches = [
            match for recognizer in RECOGNIZERS
            for match in recognizer.analyze(text, entities=recognizer.supported_entities)
        ]
        return [match for match in matches if match.entity_type != 'PHONE'
                or not phone_is_identifier_or_date(text, match)]
    except Exception:
        # A recognizer failure must never allow the external request to proceed.
        raise PrivacyError('Privacy recognition failed') from None


def require_clean(text: str) -> None:
    if detect_sensitive(text):
        raise PrivacyError('Supported sensitive patterns remain')


def sensitive_spans(text: str) -> list:
    selected = []
    # Prefer the whole card/CPR/address over phone-shaped substrings inside it.
    for match in sorted(detect_sensitive(text), key=lambda item: item.end - item.start, reverse=True):
        if not any(match.start < prior.end and match.end > prior.start for prior in selected):
            selected.append(match)
    return selected


def sanitize_text(text: str) -> tuple[str, dict[str, int]]:
    if not isinstance(text, str) or any(ord(char) < 32 and char not in '\n\r\t' for char in text):
        raise PrivacyError('Unsupported text')
    selected = sensitive_spans(text)
    counts = Counter(match.entity_type for match in selected)
    for match in sorted(selected, key=lambda item: item.start, reverse=True):
        text = text[:match.start] + f'[REDACTED_{match.entity_type}]' + text[match.end:]
    require_clean(text)
    return text, dict(counts)


def prepare_outbound_payload(payload: dict) -> tuple[dict, dict[str, int]]:
    """Scan every key and value, then rescan serialized content before SDK access."""
    if set(payload) != {'question', 'reference_documents'}:
        raise PrivacyError('Outbound fields are not permitted')
    counts = Counter()

    def sanitize(value):
        if isinstance(value, str):
            clean, redactions = sanitize_text(value)
            counts.update(redactions)
            return clean
        if isinstance(value, list):
            return [sanitize(item) for item in value]
        if isinstance(value, dict):
            clean = {}
            for key, item in value.items():
                if not isinstance(key, str):
                    raise PrivacyError('Unsupported metadata key')
                safe_key = sanitize(key)
                if safe_key in clean:
                    raise PrivacyError('Sanitized metadata keys collide')
                clean[safe_key] = sanitize(item)
            return clean
        if value is None or type(value) in (bool, int):
            return value
        if type(value) is float and math.isfinite(value):
            return value
        raise PrivacyError('Unsupported outbound value')

    try:
        clean = sanitize(payload)
        serialized = json.dumps(clean, ensure_ascii=False, allow_nan=False)
        maximum = int(os.getenv('MAX_OUTBOUND_CHARACTERS', '24000'))
        if not 1000 <= maximum <= 100000 or len(serialized) > maximum:
            raise PrivacyError('Outbound payload exceeds policy')
        require_clean(serialized)
        return clean, dict(counts)
    except PrivacyError:
        raise
    except Exception:
        raise PrivacyError('Outbound privacy validation failed') from None

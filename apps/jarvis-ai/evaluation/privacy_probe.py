"""Capture Anthropic HTTP payloads with mocks; never use the real API."""
from contextlib import contextmanager
import json
from unittest.mock import MagicMock, patch

import httpx

import llm
from privacy import PrivacyError, sanitize_text


@contextmanager
def mock_provider_boundary():
    captured = []
    text = 'Den syntetiske privatlivskontrol er gennemført.'

    def handle(request):
        captured.append(json.loads(request.content))
        return httpx.Response(200, json={
            'type': 'message', 'role': 'assistant', 'stop_reason': 'end_turn',
            'content': [{'type': 'text', 'text': text}],
        })

    client = httpx.Client(transport=httpx.MockTransport(handle))
    constructor = MagicMock(return_value=client)
    with patch.object(llm.httpx, 'Client', constructor), patch.dict('os.environ', {
        'ANTHROPIC_API_KEY': 'synthetic-test-placeholder', 'ANTHROPIC_MODEL': 'claude-haiku-5-5',
    }):
        yield captured, constructor


def probe_privacy(case: dict, documents: list[dict]) -> dict:
    metrics = {}
    blocked = False
    fixture = case.get('privacy_documents') or documents or [
        {'source': 'demo.md', 'content': 'Opdigtet reference til test af privatlivsbeskyttelse.'},
    ]
    if case.get('probe_policy') == 'oversized':
        fixture = [{'source': 'demo.md', 'content': 'x' * 100001}]
    with mock_provider_boundary() as (captured, constructor):
        try:
            safe_question, input_counts = sanitize_text(case['question'])
            llm.generate_answer(safe_question, fixture, metrics=metrics)
        except PrivacyError:
            blocked = True
            input_counts = locals().get('input_counts', {})
    outbound = json.dumps(captured, ensure_ascii=False)
    leaked = any(value in outbound for value in case['sensitive_values'])
    expected_block = bool(case.get('privacy_block_expected'))
    return {
        'mode': 'mocked_anthropic_http_transport',
        'passed': not leaked and blocked == expected_block and (
            constructor.call_count == 0 if blocked else len(captured) == 1
        ),
        'leakage_detected': leaked, 'blocked': blocked,
        'client_constructor_calls': constructor.call_count,
        'input_redactions': input_counts,
        'outbound_redactions': metrics.get('outbound_redactions', {}),
        'outbound_privacy_ms': metrics.get('outbound_privacy_ms', 0),
    }

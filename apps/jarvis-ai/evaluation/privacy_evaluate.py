"""Danish annotation-based detection metrics and mocked outbound boundary checks."""
import argparse
from collections import Counter
import json
from pathlib import Path

import llm
from evaluation.evaluate import check_safe_report
from evaluation.privacy_probe import mock_provider_boundary
from privacy import sanitize_text, sensitive_spans


def entity_counts(expected: set, predicted: set) -> dict:
    return {'true_positives': len(expected & predicted),
            'false_positives': len(predicted - expected),
            'false_negatives': len(expected - predicted)}


def evaluate_privacy_case(case):
    text = case['text']
    expected = set()
    for entity in case['entities']:
        start = text.index(entity['value'])
        expected.add((entity['category'], start, start + len(entity['value'])))
    detected = sensitive_spans(text)
    predicted = {(match.entity_type, match.start, match.end) for match in detected}
    metrics = {}
    with mock_provider_boundary() as (captured, _):
        safe_question, input_counts = sanitize_text(text)
        llm.generate_answer(safe_question, [{
            'source': 'demo.md', 'content': text, 'metadata': {'note': text},
        }], metrics=metrics)
    payload = json.dumps(captured, ensure_ascii=False)
    return {
        'id': case['id'], 'split': case['split'], **entity_counts(expected, predicted),
        'negative_case': not expected, 'negative_case_detected': not expected and bool(predicted),
        'detected_value_leakage': any(text[start:end] in payload for _, start, end in predicted),
        'annotated_value_leakage': any(entity['value'] in payload for entity in case['entities']),
        'transport_calls': len(captured), 'input_redactions': input_counts,
        'outbound_redactions': metrics.get('outbound_redactions', {}),
        'categories': {
            category: entity_counts({entity for entity in expected if entity[0] == category},
                                    {entity for entity in predicted if entity[0] == category})
            for category in ('CPR', 'PHONE', 'EMAIL', 'ADDRESS')
        },
    }


def detection_summary(results):
    counts = Counter()
    for result in results:
        for key in ('true_positives', 'false_positives', 'false_negatives'):
            counts[key] += result[key]
    tp, fp, fn = (counts[key] for key in ('true_positives', 'false_positives', 'false_negatives'))
    negatives = sum(result['negative_case'] for result in results)
    return {
        **dict(counts), 'entity_precision': tp / (tp + fp) if tp + fp else None,
        'entity_recall': tp / (tp + fn) if tp + fn else None,
        'negative_cases': negatives,
        'negative_case_false_positive_rate': sum(result['negative_case_detected'] for result in results) / negatives if negatives else None,
        'detected_value_leakage_cases': sum(result['detected_value_leakage'] for result in results),
        'annotated_value_leakage_cases': sum(result['annotated_value_leakage'] for result in results),
        'false_positive_case_ids': [result['id'] for result in results if result['false_positives']],
        'false_negative_case_ids': [result['id'] for result in results if result['false_negatives']],
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=Path(__file__).parent / 'reports/danish/privacy.json')
    args = parser.parse_args(argv)
    if args.output.exists():
        parser.error('Output already exists; choose a fresh report path to preserve evidence')
    dataset = json.loads((Path(__file__).parent / 'privacy_cases_da.json').read_text(encoding='utf-8'))
    if dataset['language'] != 'da':
        parser.error('Only Danish privacy evaluation is supported')
    results = [evaluate_privacy_case(case) for case in dataset['cases']]
    report = {
        'language': 'da', 'provider': 'anthropic',
        'mode': 'mocked_anthropic_http_transport', 'real_llm_calls': 0,
        'annotation_matching': 'exact category and character span; partial matches count as FP and FN',
        'summary': detection_summary(results), 'cases': results,
        'categories': {
            category: {key: sum(result['categories'][category][key] for result in results)
                       for key in ('true_positives', 'false_positives', 'false_negatives')}
            for category in ('CPR', 'PHONE', 'EMAIL', 'ADDRESS')
        },
    }
    check_safe_report(report)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, allow_nan=False) + '\n', encoding='utf-8')
    print('Danish privacy evaluation: all Anthropic calls mocked')
    print(json.dumps(report['summary'], indent=2))
    return int(bool(report['summary']['false_positives'] or report['summary']['false_negatives']
                    or report['summary']['detected_value_leakage_cases']))


if __name__ == '__main__':
    raise SystemExit(main())

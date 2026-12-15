"""Measure annotated privacy cases at the mocked Anthropic HTTP transport."""
import argparse
import hashlib
import json
from pathlib import Path
from time import perf_counter

from evaluation.evaluate import check_safe_report
from evaluation.metrics import latency_summary
from evaluation.privacy_evaluate import detection_summary, evaluate_privacy_case
from evaluation.regression.frozen import DIRECTORY, verify_frozen_inputs


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--phase', choices=['before', 'after'], required=True)
    args = parser.parse_args(argv)
    manifest = verify_frozen_inputs()
    if args.phase == 'before':
        digest = hashlib.sha256((DIRECTORY.parents[1] / 'privacy.py').read_bytes()).hexdigest()
        if digest != manifest['baseline_code']['privacy.py']:
            raise ValueError('Before measurement requires unchanged baseline recognizers')
    output = DIRECTORY / f'privacy-{args.phase}.json'
    if output.exists():
        raise ValueError('Preserve existing regression evidence; choose a new run directory')
    datasets = {}
    for name, path in [('original', DIRECTORY.parent / 'privacy_cases_da.json'),
                       ('new_regression', DIRECTORY / 'privacy_regression_da.json')]:
        dataset = json.loads(path.read_text(encoding='utf-8'))
        results, durations = [], []
        for case in dataset['cases']:
            started = perf_counter()
            results.append(evaluate_privacy_case(case))
            durations.append((perf_counter() - started) * 1000)
        datasets[name] = {'summary': detection_summary(results), 'cases': results,
                          'latency': latency_summary(durations)}
    report = {'phase': args.phase, 'language': 'da', 'mode': 'mocked_anthropic_http_transport',
              'real_provider_calls': 0, 'datasets': datasets}
    check_safe_report(report)
    output.write_text(json.dumps(report, indent=2, allow_nan=False) + '\n', encoding='utf-8')
    for name, result in datasets.items():
        print(name, json.dumps(result['summary']))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

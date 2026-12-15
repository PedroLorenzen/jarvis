"""Lightweight verification of frozen inputs, without loading model clients."""
import hashlib
import json
from pathlib import Path

DIRECTORY = Path(__file__).parent


def verify_frozen_inputs():
    manifest = json.loads((DIRECTORY / 'freeze.json').read_text(encoding='utf-8'))
    for name, digest in manifest['datasets'].items():
        if hashlib.sha256((DIRECTORY / name).read_bytes()).hexdigest() != digest:
            raise ValueError('Frozen dataset changed')
    ai_directory = DIRECTORY.parents[1]
    for name, digest in manifest['baseline_reports'].items():
        if hashlib.sha256((ai_directory / name).read_bytes()).hexdigest() != digest:
            raise ValueError('An original baseline report changed')
    for name, digest in manifest['corpus'].items():
        if hashlib.sha256((ai_directory / 'documents' / name).read_bytes()).hexdigest() != digest:
            raise ValueError('The frozen source corpus changed')
    baseline = json.loads((DIRECTORY.parent / 'reports/danish/live-anthropic.json').read_text(encoding='utf-8'))
    if hashlib.sha256((DIRECTORY.parent / 'cases.json').read_bytes()).hexdigest() != baseline['configuration']['dataset_sha256'].replace(':', ''):
        raise ValueError('Original expected sources or facts changed')
    return manifest

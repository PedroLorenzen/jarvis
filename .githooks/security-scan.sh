#!/bin/sh

set -eu

if ! command -v trivy >/dev/null 2>&1; then
    echo "ERROR: Trivy is required."
    exit 1
fi

echo "Running vulnerability and misconfiguration scan..."

trivy fs \
    --scanners vuln,misconfig \
    --include-dev-deps \
    --severity HIGH,CRITICAL \
    --exit-code 1 \
    .

echo "Security scan passed."

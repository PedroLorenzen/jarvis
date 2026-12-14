#!/bin/sh

set -eu

scan_tree=${1:?A snapshot tree is required}
scan_root=${2:?A disposable report directory is required}
report_script="$(pwd)/.githooks/trivy-report.cjs"

for scanner in trivy node; do
    if ! command -v "$scanner" >/dev/null 2>&1; then
        echo "ERROR: $scanner is required."
        exit 1
    fi
done

echo "Running vulnerability and misconfiguration scan..."

# Avoid reading configuration or ignore files from the original working tree.
printf '{}\n' >"$scan_root/trivy.yaml"
: >"$scan_root/empty-ignore"
rm -f -- "$scan_root/trivy.json"
if ! trivy fs \
    --config "$scan_root/trivy.yaml" \
    --ignorefile "$scan_root/empty-ignore" \
    --scanners vuln,misconfig \
    --include-dev-deps \
    --severity UNKNOWN,LOW,MEDIUM,HIGH,CRITICAL \
    --exit-code 0 \
    --format json \
    --output "$scan_root/trivy.json" \
    "$scan_tree" 2>"$scan_root/trivy.log"; then
    cat "$scan_root/trivy.log" >&2
    echo "ERROR: Trivy execution failed." >&2
    exit 1
fi
cat "$scan_root/trivy.log" >&2
if grep -E '(^|[[:space:]])(WARN|ERROR|FATAL)([[:space:]]|$)' "$scan_root/trivy.log" >/dev/null; then
    echo "ERROR: Trivy reported warnings or errors; scan completeness is uncertain." >&2
    exit 1
else
    [ "$?" -eq 1 ] || { echo "ERROR: Cannot inspect Trivy diagnostics." >&2; exit 1; }
fi

node "$report_script" "$scan_root/trivy.json" "$scan_tree"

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
if trivy fs \
    --config "$scan_root/trivy.yaml" \
    --ignorefile "$scan_root/empty-ignore" \
    --scanners vuln,misconfig \
    --include-dev-deps \
    --severity UNKNOWN,LOW,MEDIUM,HIGH,CRITICAL \
    --exit-code 0 \
    --format json \
    --output "$scan_root/trivy.json" \
    "$scan_tree" 2>"$scan_root/trivy.log"; then
    :
else
    scanner_status=$?
    cat "$scan_root/trivy.log" >&2
    echo "ERROR: Trivy execution failed (exit $scanner_status)." >&2
    exit "$scanner_status"
fi
cat "$scan_root/trivy.log" >&2
# Only these source-verified warnings affect neither enabled security scanner:
# pip license metadata is outside this policy; notifications do not run scans.
# Unknown warnings remain blocking, including parser/skipped-package warnings.
if ! awk '
    /^[^[:space:]]+[[:space:]]+WARN[[:space:]]+\[pip\] Unable to find python `site-packages` directory\. License detection is skipped\.([[:space:]]+err=.*)?[[:space:]]*$/ { next }
    /^[^[:space:]]+[[:space:]]+WARN[[:space:]]+\[notification\] Failed to create a request for Trivy api([[:space:]]+err=.*)?[[:space:]]*$/ { next }
    /(^|[[:space:]])(WARN|ERROR|FATAL)([[:space:]]|$)/ { failed=1 }
    END { exit failed }
' "$scan_root/trivy.log"; then
    echo "ERROR: Trivy reported warnings or errors affecting scan completeness (or diagnostics could not be inspected)." >&2
    exit 1
fi

node "$report_script" "$scan_root/trivy.json" "$scan_tree"

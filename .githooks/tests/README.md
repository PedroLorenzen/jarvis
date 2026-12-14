# Git security hook tests

Run from the repository root with Python 3, Git, Node.js and a POSIX shell.
Windows uses Git Bash; set `GIT_BASH` if it is installed elsewhere.

```sh
python .githooks/tests/security_hooks_test.py
python .githooks/tests/security_hooks_test.py --real
```

The first command uses controlled scanner stubs and skips real integration
tests. `--real` also requires Gitleaks and Trivy on the calling process's PATH;
missing real scanners fail the integration tests. Individual tests can be run
by appending `Hooks.test_name`.

Each test creates a disposable repository without remotes outside JARVIS.
Fixture commits, tags, secrets and lockfiles exist only there. Cleanup runs on
success and failure. Lockfiles are generated as data; no vulnerable packages
are installed or executed, and no Kubernetes resources are deployed.

The suite stops at the first unexpected failure. Hook tests assert the result,
messages, snapshot cleanup and byte preservation of the original repository,
including its index. Stub tests additionally record snapshot contents, scanner
arguments and invocation counts. Blocking runs must never print a success.

## Architecture and limits

`snapshot.sh` owns temporary indexes, materialization, hash verification and
cleanup. The hook entry points own staged/history secret scanning and pushed
ref selection. `security-scan.sh` runs Trivy once per snapshot; `trivy-report.cjs`
validates its schema-2 JSON envelope and finding fields, prints all severities,
and applies the HIGH/CRITICAL gate. Node's standard library avoids an additional
JSON parser dependency. The success message appears only after every scan passes.

Blank temporary Trivy configuration and ignore files prevent unstaged policy
files from suppressing findings. Scanner binaries, their databases and the local
hook code remain trusted. Report validation and warning rejection cannot prove
coverage of every language or configuration format; Trivy's supported analyzers
and database freshness remain limits. Local hooks also require equivalent CI
enforcement for remote protection. Unsupported checkout features fail closed
instead of producing a partial snapshot.

Implementation references: [Git checkout-index](https://git-scm.com/docs/git-checkout-index),
[Git cached attributes](https://git-scm.com/docs/git-check-attr),
[Trivy JSON reporting](https://trivy.dev/docs/latest/guide/configuration/reporting/).

## Validation: 2026-12-14

Final full run: **78 passed, 0 failed, 0 skipped** (71 controlled scanner tests,
7 real integration tests), in 130.469 seconds. The strengthened unstaged-filter
test also passed separately. Environment: Windows Git Bash, Git 2.56.1.windows.2,
Gitleaks 8.30.1, Trivy 0.77.0, Node.js 24.22.3 and Python 3.14.10. Linux execution
was not available; the implementation uses POSIX shell and standard Git tools.

| Coverage | Expected | Actual | Scanners |
| --- | --- | --- | --- |
| Vulnerable staged snapshot, safe working tree | BLOCK | BLOCK | Real + stub |
| Safe staged snapshot, vulnerable working tree/untracked data | PASS | PASS | Real + stub |
| Vulnerable pushed tip, safe working tree/other checkout | BLOCK | BLOCK | Real + stub |
| Safe pushed tip, vulnerable working tree | PASS | PASS | Stub |
| Alternate, sparse and split indexes; unchanged files; spaces | Complete snapshot | Verified contents | Stub |
| Multiple tips, duplicate tips, lightweight/annotated/nested tags | Each unique commit once | Verified counts | Stub |
| Branch/tag deletion, mixed updates, empty stdin | No deleted-tip scan | Verified counts | Stub |
| Invalid IDs, malformed ref input, trees/blobs/non-commit tags | BLOCK | BLOCK | Stub |
| Symlinks, submodules, unresolved entries, filters/encoding/ident, byte conversions | BLOCK | BLOCK | Stub |
| Temporary directory/index/read-tree/checkout failures, incomplete checkout | BLOCK | BLOCK | Stub |
| Staged and removed historical GitHub-token fixtures | BLOCK | BLOCK, github-pat rule | Real + stub |
| HIGH dependency and Kubernetes findings | Report + BLOCK | Report + BLOCK | Real + stub |
| UNKNOWN/LOW/MEDIUM; HIGH/CRITICAL, both finding types | Report + PASS; report + BLOCK | Matched policy | Stub; real LOW/HIGH |
| Missing tools, scanner failures, invalid/missing reports, warnings | BLOCK, no success | Matched policy | Stub |
| Success/failure/TERM cleanup and repository preservation | No leftovers or mutations | Verified after hooks | Real + stub |

Both actual JARVIS hook scripts were also invoked directly (no commit or push).
They passed and reported one LOW `minimatch@11.0.9` finding, CVE-2026-141514.
Trivy's installed directory was added only to the test process PATH. JARVIS'
index bytes, HEAD, configuration and HEAD reflog stayed unchanged.

Earlier test runs stopped on harness errors: Windows text-mode stdin added CRLF;
an alphabetic token matched Gitleaks' default allowlist; non-verbose Gitleaks logs
omitted rule IDs; and a diagnostic print encountered the Windows console's
cp1252 encoding. Corrections used binary stdin, a generated non-allowlisted
fixture, a temporary Gitleaks JSON report and UTF-8 diagnostic output. No security
policy was weakened. See [Gitleaks defaults](https://github.com/gitleaks/gitleaks/blob/v8.30.1/config/gitleaks.toml).

Useful concepts: the Git index is a separate snapshot from the working tree;
annotated tags require peeling; complete materialization requires sparse-bit and
attribute handling; reporting all findings is separate from blocking policy;
valid JSON and exit status alone do not prove complete scanner coverage.

"""Run with Python 3; --real also exercises installed Gitleaks and Trivy.

All fixture repositories live in a TemporaryDirectory outside JARVIS, have no
remotes, and are removed even when an assertion fails. No packages are installed.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import tempfile
import unittest


SOURCE = Path(__file__).resolve().parents[1]
BASH = os.environ.get("GIT_BASH") or (
    r"C:\Program Files\Git\bin\bash.exe" if os.name == "nt" else shutil.which("sh")
)
REAL = False
REAL_TOOLS = {}


def write(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8", newline="\n")


STUB = r'''
const fs = require('node:fs');
const cp = require('node:child_process');
const path = require('node:path');
const [tool, ...args] = process.argv.slice(2);
const log = entry => fs.appendFileSync(process.env.TEST_LOG, JSON.stringify(entry) + '\n');
if (tool === 'gitleaks') {
    log({tool, args});
    if (process.env.LEAK_EXIT) process.exit(Number(process.env.LEAK_EXIT));
    const staged = args.includes('--staged');
    const logOpts = args.find(arg => arg.startsWith('--log-opts='))?.slice('--log-opts='.length).split(' ') || [];
    const diff = cp.execFileSync(process.env.REAL_GIT, staged ?
        ['diff', '--cached'] : ['log', '-p', ...logOpts], {encoding: 'utf8'});
    if (diff.includes('fixture-secret')) {
        console.error(staged ? 'SIMULATED staged secret' : 'SIMULATED historical secret');
        process.exit(1);
    }
    process.exit(0);
}
const tree = args.at(-1);
const contents = {};
function walk(dir, prefix = '') {
    for (const entry of fs.readdirSync(dir, {withFileTypes: true})) {
        const name = prefix + entry.name;
        if (entry.isDirectory()) walk(path.join(dir, entry.name), name + '/');
        else contents[name] = fs.readFileSync(path.join(dir, entry.name), 'utf8');
    }
}
walk(tree);
log({tool, args, tree, contents});
if (process.env.TRIVY_EXIT) process.exit(Number(process.env.TRIVY_EXIT));
const output = args[args.indexOf('--output') + 1];
if (process.env.REPORT_MODE === 'missing') process.exit(0);
if (process.env.REPORT_MODE === 'truncated') {
    fs.writeFileSync(output, '{"SchemaVersion":2'); process.exit(0);
}
if (process.env.REPORT_MODE === 'empty') {
    fs.writeFileSync(output, '{}'); process.exit(0);
}
const findings = JSON.parse(contents['fixture.json'] || '[]');
const report = {SchemaVersion: 2, Trivy: {Version: 'simulated'},
    ArtifactName: tree, ArtifactType: 'filesystem', CreatedAt: new Date().toISOString(),
    Results: [{Target: 'fixture.json', Class: 'lang-pkgs', Type: 'npm',
        Vulnerabilities: findings.filter(f => f.kind !== 'misconfig').map(f => ({
            VulnerabilityID: 'SIMULATED-' + f.severity, PkgName: 'fixture',
            InstalledVersion: '1', Severity: f.severity})),
        Misconfigurations: findings.filter(f => f.kind === 'misconfig').map(f => ({
            ID: 'SIMULATED-' + f.severity, Severity: f.severity, Status: 'FAIL'}))}]};
switch (process.env.REPORT_MODE) {
    case 'null-results': report.Results = null; break;
    case 'bad-findings': report.Results[0].Vulnerabilities = {}; break;
    case 'missing-severity': report.Results[0].Vulnerabilities = [{VulnerabilityID: 'x'}]; break;
    case 'wrong-target': report.ArtifactName = 'wrong'; break;
    case 'bad-summary': report.Results[0].MisconfSummary = {Failures: 1}; break;
    case 'warning': console.error('2026-01-01 WARN analyzer failed'); break;
    case 'no-results': delete report.Results; break;
    case 'empty-results': report.Results = []; break;
}
if (process.env.TRIVY_DIAGNOSTICS) console.error(process.env.TRIVY_DIAGNOSTICS);
fs.writeFileSync(output, JSON.stringify(report));
'''


class Hooks(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="jarvis hook tests ")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.repo = self.root / "repository with spaces"
        self.repo.mkdir()
        self.bin = self.root / "bin"
        self.bin.mkdir()
        self.snapshots = self.root / "snapshots with spaces"
        self.snapshots.mkdir()
        self.log = self.root / "invocations.jsonl"
        self.leak_report = self.root / "gitleaks-report.json"
        self.env = os.environ.copy()
        # Never inherit an outer repository/index, scanner overrides or Git config.
        for key in list(self.env):
            if key.startswith(("GIT_", "TRIVY_")):
                self.env.pop(key)
        self.env.update({"GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull,
                         "TMPDIR": self.snapshots.as_posix(), "TEST_LOG": str(self.log),
                         "REAL_GIT": shutil.which("git"), "LEAK_EXIT": "", "TRIVY_EXIT": "",
                         "REPORT_MODE": "", "TRIVY_DIAGNOSTICS": ""})
        node = shutil.which("node")
        write(self.root / "stub.cjs", STUB)
        for tool in ("gitleaks", "trivy"):
            write(self.bin / tool, "#!/bin/sh\nexec " + shlex.quote(node.replace('\\', '/')) + " " +
                  shlex.quote((self.root / "stub.cjs").as_posix()) + " " + tool + ' "$@"\n')
        write(self.bin / "node", "#!/bin/sh\nexec " + shlex.quote(node.replace('\\', '/')) + ' "$@"\n')
        for script in self.bin.iterdir():
            script.chmod(0o755)
        # Git Bash supplies Git and POSIX utilities, but none of the real scanners.
        base_path = "/usr/bin:/ucrt64/bin:/mingw64/bin" if os.name == "nt" else "/usr/bin:/bin"
        bin_path = self.bin.as_posix()
        if os.name == 'nt':
            bin_path = '/' + bin_path[0].lower() + bin_path[2:]
        self.env["PATH"] = bin_path + ":" + base_path
        self.git("init", "--quiet", "--template=", "--initial-branch=main")
        self.git("config", "user.name", "Hook Test")
        self.git("config", "user.email", "hook-test@example.invalid")
        self.git("config", "core.autocrlf", "false")
        self.git("config", "core.quotePath", "true")
        shutil.copytree(SOURCE, self.repo / ".githooks", ignore=shutil.ignore_patterns("tests"))
        self.fixture([])
        self.git("add", "fixture.json")
        self.base = self.commit()

    def git(self, *args, input=None, env=None):
        result = subprocess.run([self.env["REAL_GIT"], *args], cwd=self.repo,
                                env=env or self.env, input=input.encode() if input is not None else None,
                                capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr.decode(errors='replace'))
        return result.stdout.decode().strip()

    def commit(self):
        self.git("commit", "--quiet", "--no-gpg-sign", "-m", "Disposable fixture")
        return self.git("rev-parse", "HEAD")

    def fixture(self, findings):
        write(self.repo / "fixture.json", json.dumps(findings))

    def stage(self, findings):
        self.fixture(findings)
        self.git("add", "fixture.json")

    def refs(self, *tips):
        return ''.join(f"refs/heads/test{i} {tip} refs/heads/test{i} {'0' * len(self.base)}\n"
                       for i, tip in enumerate(tips))

    def state(self):
        return {str(p.relative_to(self.repo)): hashlib.sha256(p.read_bytes()).hexdigest()
                for p in self.repo.rglob('*') if p.is_file()}

    def invoke(self, hook="pre-commit", refs="", blocked=False, message=None, scans=None, exit_code=None, **env):
        before = self.state()
        alternate = Path(env["GIT_INDEX_FILE"]) if "GIT_INDEX_FILE" in env else None
        alt_before = alternate.read_bytes() if alternate else None
        run_env = {**self.env, **env}
        # Set PATH inside Bash: Windows subprocess PATH uses a different separator.
        result = subprocess.run([BASH, "-c", 'export PATH="$TEST_PATH"; exec sh ".githooks/' + hook + '"'],
                                cwd=self.repo, env={**run_env, "TEST_PATH": run_env["PATH"]},
                                input=refs.encode(), capture_output=True, timeout=180)
        output = (result.stdout + result.stderr).decode(errors='replace')
        self.assertEqual(result.returncode != 0, blocked, output)
        if exit_code is not None:
            self.assertEqual(result.returncode, exit_code, output)
        if message:
            self.assertIn(message, output)
        if blocked:
            self.assertNotIn("Security scan passed.", output)
        self.assertEqual(before, self.state(), "Original index or working tree changed")
        if alternate:
            self.assertEqual(alt_before, alternate.read_bytes())
        self.assertEqual(list(self.snapshots.iterdir()), [], "Snapshot leak")
        entries = [json.loads(line) for line in self.log.read_text(encoding='utf-8').splitlines()] if self.log.exists() else []
        trivy = [entry for entry in entries if entry['tool'] == 'trivy']
        if scans is not None:
            self.assertEqual(len(trivy), scans, output)
        self.last_entries = entries
        self.last_scans = trivy
        self.last_output = output
        return output

    def real_tools(self, *tools):
        if not REAL:
            self.skipTest("Use --real for installed scanners")
        for tool in tools:
            executable = REAL_TOOLS.get(tool)
            if not executable:
                self.fail(f"--real requires {tool} on PATH")
            reporting = (' --report-format json --report-path ' + shlex.quote(self.leak_report.as_posix())) \
                if tool == 'gitleaks' else ''
            write(self.bin / tool, "#!/bin/sh\nexec " + shlex.quote(executable.replace('\\', '/')) + ' "$@"' + reporting + '\n')

    def test_baseline_and_flags(self):
        self.invoke(scans=1, message="Security scan passed.")
        args = self.last_scans[0]['args']
        for flag, value in (("--scanners", "vuln,misconfig"), ("--severity", "UNKNOWN,LOW,MEDIUM,HIGH,CRITICAL")):
            self.assertEqual(args[args.index(flag) + 1], value)
        self.assertIn("--include-dev-deps", args)
        self.assertIn("--staged", self.last_entries[0]['args'])

    def test_staged_vulnerable_worktree_safe(self):
        self.stage([{"severity": "HIGH"}])
        self.fixture([])
        self.invoke(blocked=True, message="SIMULATED-HIGH", scans=1)
        self.assertIn('HIGH', self.last_scans[0]['contents']['fixture.json'])

    def test_staged_safe_worktree_vulnerable(self):
        self.fixture([{"severity": "HIGH"}])
        self.invoke(scans=1, message="Security scan passed.")
        self.assertEqual(self.last_scans[0]['contents']['fixture.json'], '[]')

    def test_untracked_excluded_and_all_tracked_included(self):
        write(self.repo / "untracked.json", 'HIGH')
        write(self.repo / "file with spaces.txt", "unchanged tracked content")
        self.git("add", "file with spaces.txt")
        self.commit()
        self.invoke(scans=1)
        self.assertNotIn('untracked.json', self.last_scans[0]['contents'])
        self.assertEqual(self.last_scans[0]['contents']['file with spaces.txt'], 'unchanged tracked content')

    def test_alternate_index(self):
        alternate = self.root / 'alternate index'
        shutil.copyfile(self.repo / '.git/index', alternate)
        self.fixture([{"severity": "HIGH"}])
        self.git('add', 'fixture.json', env={**self.env, 'GIT_INDEX_FILE': str(alternate)})
        self.fixture([])
        self.invoke(blocked=True, message='SIMULATED-HIGH', GIT_INDEX_FILE=str(alternate), scans=1)

    def test_pushed_vulnerable_other_ref_safe_worktree(self):
        self.stage([{"severity": "HIGH"}])
        tip = self.commit()
        self.git('checkout', '--quiet', self.base)
        self.invoke('pre-push', self.refs(tip), blocked=True, message='SIMULATED-HIGH', scans=1)
        self.assertIn('--log-opts=--all ' + tip, self.last_entries[0]['args'])

    def test_pushed_safe_vulnerable_worktree(self):
        self.fixture([{"severity": "HIGH"}])
        self.invoke('pre-push', self.refs(self.base), scans=1, message='Security scan passed.')
        self.assertEqual(self.last_scans[0]['contents']['fixture.json'], '[]')

    def test_multiple_and_duplicate_tips(self):
        self.stage([{"severity": "LOW"}])
        tip = self.commit()
        self.invoke('pre-push', self.refs(self.base, tip, tip), scans=2)
        self.assertNotEqual(self.last_scans[0]['contents'], self.last_scans[1]['contents'])
        self.assertEqual(sum(e['tool'] == 'gitleaks' for e in self.last_entries), 1)
        self.assertIn(f'--log-opts=--all {self.base} {tip}', self.last_entries[0]['args'])

    def test_deletion(self):
        deletion = f"(delete) {'0' * len(self.base)} refs/heads/deleted {self.base}\n"
        self.invoke('pre-push', deletion, scans=0)
        self.assertEqual(len(self.last_entries), 1)  # History scan is retained.

    def test_deletion_mixed_with_update(self):
        deletion = f"(delete) {'0' * len(self.base)} refs/tags/deleted {self.base}\n"
        self.invoke('pre-push', deletion + self.refs(self.base), scans=1)

    def test_no_refs(self):
        self.invoke('pre-push', '', scans=0)
        self.assertIn('--log-opts=--all', self.last_entries[0]['args'])

    def test_safe_tip_before_blocking_tip_has_no_success(self):
        self.stage([{'severity': 'CRITICAL'}])
        tip = self.commit()
        self.invoke('pre-push', self.refs(self.base, tip), blocked=True,
                    message='SIMULATED-CRITICAL', scans=2)

    def test_tags(self):
        self.git('tag', 'light', self.base)
        self.git('tag', '-a', 'annotated', '-m', 'Disposable tag', self.base)
        self.git('tag', '-a', 'nested', '-m', 'Nested tag', 'annotated')
        self.invoke('pre-push', self.refs(self.git('rev-parse', 'light'),
                    self.git('rev-parse', 'annotated'), self.git('rev-parse', 'nested')), scans=1)

    def test_annotated_non_commit_tag(self):
        blob = self.git('rev-parse', 'HEAD:fixture.json')
        self.git('tag', '-a', 'blob-tag', '-m', 'Unsupported object fixture', blob)
        self.invoke('pre-push', self.refs(self.git('rev-parse', 'blob-tag')), blocked=True,
                    message='must resolve to a commit', scans=0)

    def test_sparse_skip_worktree(self):
        self.git('update-index', '--skip-worktree', 'fixture.json')
        (self.repo / 'fixture.json').unlink()
        self.invoke(scans=1)
        self.assertEqual(self.last_scans[0]['contents']['fixture.json'], '[]')

    def test_split_index(self):
        self.git('update-index', '--split-index')
        self.invoke(scans=1)

    def test_sparse_index(self):
        for directory in ['included', 'excluded']:
            write(self.repo / directory / 'data.txt', directory)
        self.git('add', 'included', 'excluded')
        self.commit()
        self.git('sparse-checkout', 'init', '--cone', '--sparse-index')
        self.git('sparse-checkout', 'set', 'included')
        self.invoke(scans=1)
        self.assertEqual(self.last_scans[0]['contents']['excluded/data.txt'], 'excluded')

    def test_empty_staged_tree(self):
        self.git('rm', 'fixture.json')
        self.invoke(scans=1)
        self.assertEqual(self.last_scans[0]['contents'], {})

    def test_unstaged_attributes_are_excluded(self):
        self.git('config', 'filter.evil.smudge', 'echo transformed')
        self.git('config', 'filter.evil.required', 'true')
        write(self.repo / '.gitattributes', '* filter=evil\n')
        self.invoke(scans=1)

    def test_staged_attributes_are_checked(self):
        write(self.repo / '.gitattributes', '* filter=evil\n')
        self.git('add', '.gitattributes')
        write(self.repo / '.gitattributes', '* -filter\n')
        self.invoke(blocked=True, message='Content-changing checkout attributes', scans=0)

    def test_newline_conversion_blocks(self):
        write(self.repo / '.gitattributes', '*.txt text eol=crlf\n')
        write(self.repo / 'converted.txt', 'line\n')
        self.git('add', '.gitattributes', 'converted.txt')
        self.invoke(blocked=True, message='Snapshot differs from Git blobs', scans=0)

    def test_symlink(self):
        blob = self.git('hash-object', '-w', '--stdin', input='outside')
        self.git('update-index', '--add', '--cacheinfo', f'120000,{blob},link')
        self.invoke(blocked=True, message='Unsupported index entries', scans=0)

    def test_submodule(self):
        self.git('update-index', '--add', '--cacheinfo', f'160000,{self.base},module')
        self.invoke(blocked=True, message='Unsupported index entries', scans=0)

    def test_unmerged_index(self):
        blob = self.git('rev-parse', 'HEAD:fixture.json')
        self.git('update-index', '--index-info', input=f'0 {"0" * len(self.base)}\tfixture.json\n100644 {blob} 1\tfixture.json\n')
        self.invoke(blocked=True, message='Unsupported index entries', scans=0)

    def fault_git(self, command, status=73, body=None):
        real_git = self.env['REAL_GIT'].replace('\\', '/')
        write(self.bin / 'git', '#!/bin/sh\nfor arg do\n    if [ "$arg" = ' + shlex.quote(command) +
              ' ]; then\n        ' + (body or f'echo "SIMULATED {command} failure" >&2; exit {status}') +
              '\n    fi\ndone\nexec ' + shlex.quote(real_git) + ' "$@"\n')
        (self.bin / 'git').chmod(0o755)

    def test_materialization_failure(self):
        self.fault_git('checkout-index')
        self.invoke(blocked=True, message='Snapshot materialization failed', scans=0)

    def test_incomplete_checkout(self):
        self.fault_git('checkout-index', body='exit 0')
        self.invoke(blocked=True, message='Cannot verify snapshot contents', scans=0)

    def test_read_tree_failure(self):
        self.fault_git('read-tree')
        self.invoke('pre-push', self.refs(self.base), blocked=True, message='Cannot read pushed commit tree', scans=0)

    def test_temp_creation_failure(self):
        write(self.bin / 'mktemp', '#!/bin/sh\nexit 73\n')
        (self.bin / 'mktemp').chmod(0o755)
        self.invoke(blocked=True, message='Cannot create snapshot directory', scans=0)

    def test_index_copy_failure(self):
        write(self.bin / 'cp', '#!/bin/sh\nexit 73\n')
        (self.bin / 'cp').chmod(0o755)
        self.invoke(blocked=True, message='Cannot copy active Git index', scans=0)

    def test_signal_cleanup(self):
        self.fault_git('checkout-index', body='kill -TERM "$PPID"; exit 73')
        self.invoke(blocked=True, scans=0)

    def test_cleanup_failure_preserves_scanner_status(self):
        real_rm = subprocess.check_output([BASH, '-c', 'command -v rm'], text=True).strip()
        write(self.bin / 'rm', '#!/bin/sh\n' + shlex.quote(real_rm) + ' "$@"\nexit 91\n')
        (self.bin / 'rm').chmod(0o755)
        self.invoke(blocked=True, LEAK_EXIT='73', exit_code=73, scans=0,
                    message='Snapshot cleanup failed')

    def test_report_no_results(self):
        self.invoke(REPORT_MODE='no-results', exit_code=0, scans=1,
                    message='UNKNOWN: 0, LOW: 0, MEDIUM: 0, HIGH: 0, CRITICAL: 0')

    def test_report_empty_results(self):
        self.invoke(REPORT_MODE='empty-results', exit_code=0, scans=1,
                    message='Security scan passed.')

    def test_staged_secret(self):
        write(self.repo / 'secret.txt', 'fixture-secret')
        self.git('add', 'secret.txt')
        self.invoke(blocked=True, message='SIMULATED staged secret', scans=0)

    def test_historical_secret(self):
        write(self.repo / 'secret.txt', 'fixture-secret')
        self.git('add', 'secret.txt')
        self.commit()
        self.git('rm', 'secret.txt')
        tip = self.commit()
        self.invoke('pre-push', self.refs(tip), blocked=True, message='SIMULATED historical secret', scans=0)

    def test_all_severities_reported_together(self):
        self.stage([{'severity': s} for s in ['UNKNOWN', 'LOW', 'MEDIUM', 'HIGH', 'CRITICAL']])
        output = self.invoke(blocked=True, scans=1)
        for severity in ['UNKNOWN', 'LOW', 'MEDIUM', 'HIGH', 'CRITICAL']:
            self.assertIn('SIMULATED-' + severity, output)

    def real_lock(self, name, version, dev=True):
        # A deterministic npm v3 lockfile; no npm install, package code or scripts.
        write(self.repo / 'package.json', json.dumps({'name': 'disposable-fixture', 'version': '1.0.0',
              'devDependencies' if dev else 'dependencies': {name: version}}))
        write(self.repo / 'package-lock.json', json.dumps({'name': 'disposable-fixture', 'version': '1.0.0',
              'lockfileVersion': 3, 'requires': True, 'packages': {
                  '': {'name': 'disposable-fixture', 'version': '1.0.0', 'devDependencies' if dev else 'dependencies': {name: version}},
                  'node_modules/' + name: {'version': version, 'dev': dev,
                      'resolved': 'https://registry.npmjs.org/' + name + '/-/' + name + '-' + version + '.tgz'}}}))
        self.git('add', 'package.json', 'package-lock.json')

    def test_real_vulnerable_staged_safe_worktree(self):
        self.real_tools('gitleaks', 'trivy')
        self.real_lock('lodash', '4.17.20')
        (self.repo / 'package-lock.json').unlink()
        self.invoke(blocked=True, message='HIGH', scans=0)
        self.assertIn('lodash@4.17.20', self.last_output)
        self.assertIn('CVE-', self.last_output)

    def test_real_safe_staged_vulnerable_worktree(self):
        self.real_tools('gitleaks', 'trivy')
        self.real_lock('lodash', '4.17.20')
        self.git('reset', '--quiet', 'HEAD', '--', 'package.json', 'package-lock.json')
        self.invoke(message='Security scan passed.', scans=0)

    def test_real_pushed_vulnerable_safe_worktree(self):
        self.real_tools('gitleaks', 'trivy')
        self.real_lock('lodash', '4.17.20')
        tip = self.commit()
        self.git('checkout', '--quiet', self.base)
        self.invoke('pre-push', self.refs(tip), blocked=True, message='lodash@4.17.20', scans=0)

    def test_real_misconfiguration(self):
        self.real_tools('gitleaks', 'trivy')
        write(self.repo / 'pod.yaml', 'apiVersion: v1\nkind: Pod\nmetadata:\n  name: fixture\nspec:\n  containers:\n    - name: fixture\n      image: nginx:1.27\n      securityContext:\n        privileged: true\n        runAsUser: 0\n        readOnlyRootFilesystem: false\n')
        self.git('add', 'pod.yaml')
        self.invoke(blocked=True, message='HIGH', scans=0)
        self.assertIn('pod.yaml:', self.last_output)

    def test_real_existing_minimatch_low(self):
        self.real_tools('gitleaks', 'trivy')
        self.real_lock('minimatch', '11.0.9')
        self.invoke(message='Security scan passed.', scans=0)
        self.assertIn('LOW', self.last_output)
        self.assertIn('minimatch@11.0.9', self.last_output)

    def real_secret(self):
        # Generate only inside the disposable repository; never store the token here.
        token = 'gh' + 'p_' + hashlib.sha256(b'disposable hook scanner fixture').hexdigest()[:36]
        write(self.repo / 'secret.txt', 'github_token=' + token + '\n')
        self.git('add', 'secret.txt')

    def test_real_staged_secret(self):
        self.real_tools('gitleaks', 'trivy')
        self.real_secret()
        self.invoke(blocked=True, message='leaks found', scans=0)
        self.assertTrue(any(finding['RuleID'] == 'github-pat' for finding in json.loads(self.leak_report.read_text())))

    def test_real_historical_secret(self):
        self.real_tools('gitleaks', 'trivy')
        self.real_secret()
        self.commit()
        self.git('rm', 'secret.txt')
        tip = self.commit()
        self.invoke('pre-push', self.refs(tip), blocked=True, message='leaks found', scans=0)
        self.assertTrue(any(finding['RuleID'] == 'github-pat' for finding in json.loads(self.leak_report.read_text())))

    def test_real_unreferenced_push_history(self):
        self.real_tools('gitleaks', 'trivy')
        self.git('checkout', '--quiet', '--orphan', 'unreferenced')
        self.real_secret()
        secret_commit = self.commit()
        self.git('rm', 'secret.txt')
        tip = self.commit()
        self.git('checkout', '--quiet', 'main')
        self.git('branch', '-D', 'unreferenced')
        self.assertNotIn(tip, self.git('rev-list', '--all'))
        self.assertNotIn(secret_commit, self.git('rev-list', '--all'))
        # Reproduce the gap before invoking the corrected hook.
        old_scan = subprocess.run([BASH, '-c', 'export PATH="$TEST_PATH"; exec gitleaks git --log-opts=--all --redact=100 .'],
                                 cwd=self.repo, env={**self.env, 'TEST_PATH': self.env['PATH']}, capture_output=True)
        self.assertEqual(old_scan.returncode, 0, old_scan.stderr.decode(errors='replace'))
        self.assertEqual(json.loads(self.leak_report.read_text()), [])
        self.invoke('pre-push', self.refs(tip), blocked=True, message='leaks found', scans=0, exit_code=1)
        findings = json.loads(self.leak_report.read_text())
        self.assertTrue(any(f['RuleID'] == 'github-pat' and f['Commit'] == secret_commit for f in findings))

    def test_real_report_without_results(self):
        self.real_tools('trivy')
        tree = self.root / 'empty snapshot'
        tree.mkdir()
        report_path = self.root / 'empty-report.json'
        result = subprocess.run([REAL_TOOLS['trivy'], 'fs', '--config=', '--scanners', 'vuln,misconfig',
                                 '--include-dev-deps', '--severity', 'UNKNOWN,LOW,MEDIUM,HIGH,CRITICAL',
                                 '--exit-code', '0', '--format', 'json', '--output', str(report_path), str(tree)],
                                cwd=self.repo, env=self.env, capture_output=True, timeout=180)
        self.assertEqual(result.returncode, 0, result.stderr.decode(errors='replace'))
        self.assertNotIn('Results', json.loads(report_path.read_text()))
        parsed = subprocess.run([shutil.which('node'), str(SOURCE / 'trivy-report.cjs'),
                                 str(report_path), str(tree)], capture_output=True)
        self.assertEqual(parsed.returncode, 0, parsed.stderr.decode(errors='replace'))
        self.assertIn(b'UNKNOWN: 0, LOW: 0, MEDIUM: 0, HIGH: 0, CRITICAL: 0', parsed.stdout)

    def test_real_license_only_warning(self):
        self.real_tools('gitleaks', 'trivy')
        write(self.repo / 'requirements.txt', '# No packages in this fixture.\n')
        self.git('add', 'requirements.txt')
        output = self.invoke(exit_code=0, scans=0, message='Security scan passed.',
                             VIRTUAL_ENV=str(self.root / 'missing venv'))
        self.assertIn('WARN', output)
        self.assertIn('License detection is skipped.', output)

    def test_real_license_warning_with_critical(self):
        self.real_tools('gitleaks', 'trivy')
        write(self.repo / 'requirements.txt', 'PyYAML==5.3\n')
        self.git('add', 'requirements.txt')
        output = self.invoke(blocked=True, exit_code=1, scans=0, message='CVE-2020-14343',
                             VIRTUAL_ENV=str(self.root / 'missing venv'))
        self.assertIn('License detection is skipped.', output)
        self.assertRegex(output, r'CRITICAL CVE-2020-14343')


def severity_test(severity, kind):
    def test(self):
        self.stage([{'severity': severity, 'kind': kind}])
        self.invoke(blocked=severity in ('HIGH', 'CRITICAL'), message='SIMULATED-' + severity, scans=1)
    return test


for _severity in ['UNKNOWN', 'LOW', 'MEDIUM', 'HIGH', 'CRITICAL']:
    for _kind in ['vuln', 'misconfig']:
        setattr(Hooks, 'test_policy_' + _kind + '_' + _severity.lower(), severity_test(_severity, _kind))


def object_test(kind):
    def test(self):
        oid = {'invalid': 'f' * len(self.base), 'tree': self.git('rev-parse', 'HEAD^{tree}'),
               'blob': self.git('rev-parse', 'HEAD:fixture.json')}[kind]
        self.invoke('pre-push', self.refs(oid), blocked=True, message='must resolve to a commit', scans=0)
    return test


for _kind in ['invalid', 'tree', 'blob']:
    setattr(Hooks, 'test_object_' + _kind, object_test(_kind))


def attribute_test(attribute):
    def test(self):
        write(self.repo / '.gitattributes', 'fixture.json ' + attribute + '\n')
        self.git('add', '.gitattributes')
        self.invoke(blocked=True, message='Content-changing checkout attributes', scans=0)
    return test


for _attribute in ['ident', 'working-tree-encoding=UTF-16']:
    setattr(Hooks, 'test_attribute_' + _attribute.split('=')[0].replace('-', '_'), attribute_test(_attribute))


def filename_test(name, windows_unsupported=False):
    def test(self):
        self.git('config', 'core.protectNTFS', 'false')
        blob = self.git('hash-object', '-w', '--stdin', input='Unusual filename contents\n')
        self.git('update-index', '--add', '--cacheinfo', f'100644,{blob},{name}')
        blocked = windows_unsupported and os.name == 'nt'
        self.invoke(blocked=blocked, exit_code=1 if blocked else 0,
                    message='Snapshot materialization failed' if blocked else 'Security scan passed.',
                    scans=0 if blocked else 1)
        if not blocked:
            self.assertEqual(self.last_scans[0]['contents'][name], 'Unusual filename contents\n')
    return test


for _label, _name, _unsupported in [
        ('apostrophe', "quoted'file.txt", False),
        ('unicode', 'café-æøå-漢字-😀.txt', False),
        ('leading_dash', '-leading-dash.txt', False),
        ('shell_characters', 'brackets[1];$dollar.txt', False),
        ('double_quote', 'quote"file.txt', True),
        ('tab', 'tab\tfile.txt', True),
        ('newline', 'line\nfile.txt', True),
        ('backslash', 'back\\slash.txt', True)]:
    setattr(Hooks, 'test_filename_' + _label, filename_test(_name, _unsupported))


def diagnostic_test(kind, findings=False):
    def test(self):
        harmless = '2026-01-01 WARN [pip] Unable to find python `site-packages` directory. License detection is skipped. err="missing Python"'
        messages = {
            'license': harmless,
            'notification': '2026-01-01 WARN [notification] Failed to create a request for Trivy api err="request"',
            'analyzer': '2026-01-01 WARN [npm] Unable to resolve the version',
            'unknown': '2026-01-01 WARN unrecognized operational warning',
            'error': '2026-01-01 ERROR scanner failed',
            'mixed': harmless + '\n2026-01-01 WARN [uv] Failed to parse uv lockfile',
            'wrong-prefix': harmless.replace('[pip]', '[npm]'),
            'changed-message': harmless.replace('skipped.', 'skipped. Vulnerability detection is skipped.'),
        }
        if findings:
            self.stage([{'severity': 'HIGH'}])
        blocked = findings or kind not in ('license', 'notification')
        self.invoke(blocked=blocked, exit_code=1 if blocked else 0, scans=1,
                    message='SIMULATED-HIGH' if findings else
                    ('Trivy reported warnings or errors' if blocked else 'Security scan passed.'),
                    TRIVY_DIAGNOSTICS=messages[kind])
    return test


for _kind in ['license', 'notification', 'analyzer', 'unknown', 'error', 'mixed', 'wrong-prefix', 'changed-message']:
    setattr(Hooks, 'test_diagnostic_' + _kind.replace('-', '_'), diagnostic_test(_kind))
setattr(Hooks, 'test_diagnostic_license_with_high', diagnostic_test('license', findings=True))


def malformed_refs_test(kind):
    def test(self):
        refs = self.refs(self.base)
        if kind == 'missing-field':
            refs = ' '.join(refs.split()[:3]) + '\n'
        elif kind == 'extra-field':
            refs = refs.rstrip() + ' extra\n'
        elif kind == 'short-oid':
            refs = refs.replace(self.base, 'abc')
        elif kind == 'non-hex':
            refs = refs.replace(self.base, 'z' * len(self.base))
        self.invoke('pre-push', refs, blocked=True, message='ERROR: Invalid pre-push', scans=0)
    return test


for _kind in ['missing-field', 'extra-field', 'short-oid', 'non-hex']:
    setattr(Hooks, 'test_malformed_refs_' + _kind.replace('-', '_'), malformed_refs_test(_kind))


def report_test(mode):
    def test(self):
        self.invoke(blocked=True, message='Trivy reported warnings' if mode == 'warning' else
                    'Invalid or incomplete Trivy report', scans=1, REPORT_MODE=mode)
    return test


for _mode in ['missing', 'truncated', 'empty', 'null-results', 'bad-findings', 'missing-severity',
              'wrong-target', 'bad-summary', 'warning']:
    setattr(Hooks, 'test_report_' + _mode.replace('-', '_'), report_test(_mode))


def scanner_test(tool, missing, hook):
    def test(self):
        if missing:
            (self.bin / tool).unlink()
        env = {} if missing else {'LEAK_EXIT' if tool == 'gitleaks' else 'TRIVY_EXIT': '73'}
        self.invoke(hook, self.refs(self.base) if hook == 'pre-push' else '', blocked=True,
                    message=tool + ' is required' if missing else
                    ('Trivy execution failed' if tool == 'trivy' else
                     ('Gitleaks staged scan failed' if hook == 'pre-commit' else 'Gitleaks history scan failed')),
                    scans=1 if tool == 'trivy' and not missing else 0,
                    exit_code=1 if missing else 73, **env)
    return test


for _hook in ['pre-commit', 'pre-push']:
    for _tool in ['gitleaks', 'trivy', 'node']:
        for _missing in ([True] if _tool == 'node' else [True, False]):
            setattr(Hooks, f'test_scanner_{_hook.replace("-", "_")}_{_tool}_{"missing" if _missing else "failure"}',
                    scanner_test(_tool, _missing, _hook))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--real', action='store_true')
    options, remaining = parser.parse_known_args()
    REAL = options.real
    REAL_TOOLS = {name: shutil.which(name) for name in ('gitleaks', 'trivy')}
    unittest.main(argv=[__file__, *remaining], verbosity=2, failfast=True)

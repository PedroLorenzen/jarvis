// Parse structured results rather than trusting exit code 0 or matching table text.
const fs = require('node:fs');
const path = require('node:path');
const assert = require('node:assert/strict');

try {
    const report = JSON.parse(fs.readFileSync(process.argv[2], 'utf8'));
    const text = value => typeof value === 'string' && value.trim().length > 0;
    assert.equal(report.SchemaVersion, 2);
    assert.equal(report.ArtifactType, 'filesystem');
    assert.ok(text(report.ArtifactName));
    assert.equal(path.resolve(report.ArtifactName), path.resolve(process.argv[3]));
    assert.ok(text(report.Trivy?.Version));
    assert.ok(text(report.CreatedAt) && !Number.isNaN(Date.parse(report.CreatedAt)));
    // Trivy omits Results when no supported files are found, including an empty tree.
    // This validates report structure, not analyzer coverage of the snapshot.
    const results = report.Results === undefined ? [] : report.Results;
    assert.ok(Array.isArray(results));
    const counts = { UNKNOWN: 0, LOW: 0, MEDIUM: 0, HIGH: 0, CRITICAL: 0 };
    const lines = [];
    for (const result of results) {
        assert.ok(text(result.Target) && text(result.Class) && text(result.Type));
        for (const kind of ['Vulnerabilities', 'Misconfigurations']) {
            const findings = result[kind] === undefined ? [] : result[kind];
            assert.ok(Array.isArray(findings));
            for (const finding of findings) {
                assert.ok(Object.hasOwn(counts, finding.Severity));
                const id = kind === 'Vulnerabilities' ? finding.VulnerabilityID : finding.ID;
                assert.ok(text(id));
                if (kind === 'Vulnerabilities') {
                    assert.ok(text(finding.PkgName) && text(finding.InstalledVersion));
                } else {
                    assert.equal(finding.Status, 'FAIL');
                }
                counts[finding.Severity]++;
                const pkg = kind === 'Vulnerabilities' ? ` ${finding.PkgName}@${finding.InstalledVersion}` : '';
                lines.push(`${result.Target}: ${finding.Severity} ${id}${pkg} ${finding.Title || ''}`);
            }
        }
        if (result.MisconfSummary !== undefined) {
            assert.ok(Number.isInteger(result.MisconfSummary.Failures));
            assert.equal(result.MisconfSummary.Failures, (result.Misconfigurations || []).length);
        }
    }
    for (const line of lines) console.log(line);
    console.log(Object.entries(counts).map(([severity, count]) => `${severity}: ${count}`).join(', '));
    if (counts.HIGH || counts.CRITICAL) {
        console.error('ERROR: HIGH or CRITICAL security findings block this operation.');
        process.exitCode = 1;
    }
} catch (error) {
    console.error(`ERROR: Invalid or incomplete Trivy report: ${error.message}`);
    process.exitCode = 1;
}

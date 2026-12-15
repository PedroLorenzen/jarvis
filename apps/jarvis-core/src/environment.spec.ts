import { mkdtempSync, writeFileSync, unlinkSync, rmdirSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { CORE_ENV_KEYS, loadCoreEnvironment } from './environment.js';

describe('shared root environment with service-specific imports', () => {
  let directory: string;
  let path: string;

  beforeEach(() => {
    directory = mkdtempSync(join(tmpdir(), 'jarvis-environment-'));
    path = join(directory, '.env');
    for (const name of [
      ...CORE_ENV_KEYS,
      'ANTHROPIC_API_KEY',
      'DATABASE_URL',
      'MCP_JARVIS_KNOWLEDGE_TOKEN',
    ]) {
      vi.stubEnv(name, undefined);
    }
    writeFileSync(
      path,
      'CORE_PORT=3456\nZOHO_CLIQ_API_TOKEN=' +
        'a'.repeat(64) +
        '\n' +
        'APP_ENV=øvelse\nANTHROPIC_API_KEY=unrelated-placeholder\n' +
        'DATABASE_URL=unrelated-placeholder\nMCP_JARVIS_KNOWLEDGE_TOKEN=unrelated-placeholder\n',
    );
  });

  afterEach(() => {
    vi.unstubAllEnvs();
    unlinkSync(path);
    rmdirSync(directory);
  });

  it('imports only Core fields and preserves UTF-8', () => {
    loadCoreEnvironment(path);
    expect(process.env.CORE_PORT).toBe('3456');
    expect(process.env.ZOHO_CLIQ_API_TOKEN).toBe('a'.repeat(64));
    expect(process.env.APP_ENV).toBe('øvelse');
    expect(process.env.ANTHROPIC_API_KEY).toBeUndefined();
    expect(process.env.DATABASE_URL).toBeUndefined();
    expect(process.env.MCP_JARVIS_KNOWLEDGE_TOKEN).toBeUndefined();
  });

  it('preserves explicit process values, including blanks', () => {
    vi.stubEnv('CORE_PORT', '4567');
    vi.stubEnv('ZOHO_CLIQ_API_TOKEN', '');
    loadCoreEnvironment(path);
    expect(process.env.CORE_PORT).toBe('4567');
    expect(process.env.ZOHO_CLIQ_API_TOKEN).toBe('');
  });

  it('allows process-only operation without an environment file', () => {
    vi.stubEnv('CORE_PORT', '4567');
    loadCoreEnvironment(join(directory, 'missing.env'));
    expect(process.env.CORE_PORT).toBe('4567');
  });
});

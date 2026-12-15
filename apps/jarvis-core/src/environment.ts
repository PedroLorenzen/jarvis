import { existsSync, readFileSync } from 'node:fs';
import { parseEnv } from 'node:util';

export const REPOSITORY_ENV_URL = new URL('../../../.env', import.meta.url);
export const CORE_ENV_KEYS = [
  'NODE_ENV',
  'APP_ENV',
  'PORT',
  'CORE_PORT',
  'AI_SERVICE_URL',
  'ZOHO_CLIQ_API_TOKEN',
] as const;

export function loadCoreEnvironment(
  path: string | URL = REPOSITORY_ENV_URL,
): void {
  if (!existsSync(path)) return;
  const values = parseEnv(readFileSync(path, 'utf8'));
  for (const name of CORE_ENV_KEYS) {
    // Load only Core's settings; model/database/knowledge credentials stay out.
    if (values[name] !== undefined && process.env[name] === undefined) {
      process.env[name] = values[name];
    }
  }
}

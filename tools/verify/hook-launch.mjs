import { spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import { resolvePython } from '../bootstrap/python-host.mjs';

try {
  const { command, prefix } = await resolvePython();
  const handler = fileURLToPath(new URL('./marrow_verify_hooks.py', import.meta.url));
  const result = spawnSync(command, [...prefix, '-B', handler, ...process.argv.slice(2)], {
    windowsHide: true,
    stdio: 'inherit',
  });
  if (result.error) throw result.error;
  process.exitCode = result.status ?? 1;
} catch {
  console.error('Marrow verification hook requires Python 3.10+ and the shared toolkit.');
  process.exitCode = 1;
}

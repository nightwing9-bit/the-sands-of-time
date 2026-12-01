import { spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import { resolvePython } from './python-host.mjs';

try {
  const { command, prefix } = await resolvePython();
  const handler = fileURLToPath(new URL('./marrow_hooks.py', import.meta.url));
  const result = spawnSync(command, [...prefix, '-B', handler, ...process.argv.slice(2)], {
    windowsHide: true,
    stdio: 'inherit',
  });
  if (result.error) throw result.error;
  process.exitCode = result.status ?? 1;
} catch {
  console.error('Marrow hook could not start. Run the platform host check and restore Python 3.10+.');
  process.exitCode = 2;
}

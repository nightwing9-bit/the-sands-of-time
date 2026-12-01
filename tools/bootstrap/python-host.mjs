import { execFile } from 'node:child_process';
import { promisify } from 'node:util';

const exec = promisify(execFile);

export async function resolvePython(execute = exec, python = process.env.MARROW_PYTHON, opts = { windowsHide: true }) {
  const candidates = python ? [[python]] : process.platform === 'win32'
    ? [['py', '-3'], ['python3'], ['python']] : [['python3'], ['python']];
  for (const [command, ...prefix] of candidates) {
    try {
      const { stdout } = await execute(command, [...prefix, '-I', '-B', '-c',
        'import sys; assert sys.version_info >= (3, 10); print(".".join(map(str, sys.version_info[:3])))'],
      { ...opts, timeout: 2000 });
      const version = stdout.trim();
      if (/^\d+\.\d+\.\d+$/.test(version)) return { command, prefix, version };
    } catch {
      // The next platform candidate may provide a compatible interpreter.
    }
  }
  const error = new Error('Install Python 3.10+ or set MARROW_PYTHON to an installed interpreter.');
  error.code = 'PYTHON_REQUIRED';
  throw error;
}

import { execFile } from 'node:child_process';
import { readFileSync, statSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { promisify } from 'node:util';
import { z } from 'zod';
import { port, target } from './inputs.mjs';
import { resolvePython } from '../bootstrap/python-host.mjs';

const exec = promisify(execFile);
const root = fileURLToPath(new URL('../../', import.meta.url));
const entry = fileURLToPath(new URL('../bootstrap/marrow_local.py', import.meta.url));
const contract = JSON.parse(readFileSync(new URL('../bootstrap/runtime-manifest.schema.json', import.meta.url)));
const fields = contract.$defs.result.properties;
const exits = {
  OK: 0, READY: 0, VERIFIED: 0, STOPPED: 0, INVALID_ARGUMENT: 2,
  MISSING_PREREQUISITE: 3, AUTHORIZATION_REQUIRED: 4, OWNERSHIP_REFUSED: 4,
  INCOMPATIBLE: 5, NOT_READY: 5, VERIFICATION_FAILED: 5,
  PORT_OCCUPIED: 6, INSUFFICIENT_STORAGE: 6, BUSY: 6,
  PROVISION_FAILED: 7, BROWSER_OPEN_FAILED: 7, STATE_ERROR: 7,
};
const resultSchema = z.strictObject({
  schemaVersion: z.literal(fields.schemaVersion.const),
  operation: z.enum(fields.operation.enum),
  ok: z.boolean(),
  code: z.enum(fields.code.enum),
  ownership: z.union([z.enum(fields.ownership.enum.filter(Boolean)), z.null()]),
  path: z.enum(['fresh', 'borrowed']).nullable(),
  data: z.record(z.string(), z.unknown()),
  missingPrerequisites: z.array(z.string()),
  error: z.strictObject({ message: z.string() }).nullable(),
  recovery: z.string().nullable(),
});

export const failureCodes = {
  INVALID_ARGUMENT: 'Supply only the documented runtime selection and arguments.',
  MISSING_PREREQUISITE: 'Review local prerequisites and the platform installation plan.',
  AUTHORIZATION_REQUIRED: 'Supply explicit authorization for the selected operation and runtime.',
  OWNERSHIP_REFUSED: 'Select the authorized Ghost Lap stack or inspect the original toolkit-owned instance.',
  INCOMPATIBLE: 'Check loopback routing, service topology and the required API and Realtime contracts.',
  NOT_READY: 'Check selected service, migrator and frontend readiness.',
  VERIFICATION_FAILED: 'Review the Sentinel verification step and browser prerequisites.',
  PORT_OCCUPIED: 'Choose an available loopback port before allocating a fresh runtime.',
  INSUFFICIENT_STORAGE: 'Use a machine meeting the Stage 02 storage floor.',
  BUSY: 'Wait for the current Stage 02 lifecycle operation to finish.',
  PROVISION_FAILED: 'Review the owned setup checkpoint, including the one-shot migrator if applicable.',
  BROWSER_OPEN_FAILED: 'Review system browser availability.',
  STATE_ERROR: 'Review local state permissions and Docker availability.',
};

export class AdapterError extends Error {
  constructor(code, message) {
    super(message);
    this.code = code;
  }
}

const operations = {
  discover: z.strictObject({ port: port.optional() }),
  preflight: z.strictObject({}),
  status: z.strictObject({ target }),
};

export function bootstrapArguments(operation, input) {
  if (!Object.hasOwn(operations, operation)) {
    throw new AdapterError('UNSUPPORTED_OPERATION', 'Only read-only bootstrap operations are available.');
  }
  const parsed = operations[operation].safeParse(input);
  if (!parsed.success) throw new AdapterError('INVALID_ARGUMENT', failureCodes.INVALID_ARGUMENT);
  const args = [operation, '--json'];
  if (parsed.data.port !== undefined) args.push('--path', 'fresh', '--port', String(parsed.data.port));
  const selection = parsed.data.target;
  if (selection) {
    args.push('--path', selection.path);
    if (selection.path === 'borrowed') {
      args.push('--project', selection.project, '--url', selection.url);
      if (selection.allowBorrow === true) args.push('--allow-borrow');
    }
  }
  return args;
}

function executionError(error) {
  if (error.code === 'ABORT_ERR') return new AdapterError('BOOTSTRAP_CANCELLED', 'The client cancelled the bootstrap operation.');
  if (error.code === 'ERR_CHILD_PROCESS_STDIO_MAXBUFFER') {
    return new AdapterError('BOOTSTRAP_OUTPUT_LIMIT', 'Bootstrap exceeded the maximum output size.');
  }
  if (error.killed) return new AdapterError('BOOTSTRAP_TIMEOUT', 'Bootstrap exceeded the operation timeout.');
  return new AdapterError('BOOTSTRAP_PROCESS_ERROR', 'Bootstrap could not finish. Check the Python interpreter and toolkit files.');
}

export function makeAdapter({ execute = exec, bootstrap = entry, timeout = 45000, python = process.env.MARROW_PYTHON } = {}) {
  let interpreter;
  const opts = { cwd: root, maxBuffer: 256 * 1024, windowsHide: true, killSignal: 'SIGKILL' };


  return async function invoke(operation, input = {}, signal) {
    const args = bootstrapArguments(operation, input);
    if (!statSync(bootstrap, { throwIfNoEntry: false })?.isFile()) {
      throw new AdapterError('BOOTSTRAP_MISSING', 'Restore tools/bootstrap/marrow_local.py in the toolkit checkout.');
    }
    interpreter ??= resolvePython(execute, python, opts).catch(error => {
      interpreter = undefined;
      throw new AdapterError(error.code, error.message);
    });
    const { command, prefix, version } = await interpreter;
    let stdout;
    let exit = 0;
    try {
      ({ stdout } = await execute(command, [...prefix, '-I', '-B', bootstrap, ...args], { ...opts, timeout, signal }));
    } catch (error) {
      if (typeof error.code !== 'number' || error.killed) throw executionError(error);
      ({ code: exit, stdout } = error);
    }
    let parsed;
    try {
      parsed = resultSchema.safeParse(JSON.parse(stdout));
    } catch {
      // Output and stderr may contain arbitrary data. Keep both off the MCP transport.
    }
    const result = parsed?.data;
    if (!result || result.operation !== operation || exits[result.code] !== exit ||
        result.ok !== (exit === 0) || result.ok !== (result.error === null) ||
        (result.ok && result.path !== (input.target?.path ?? (input.port !== undefined ? 'fresh' : null)))) {
      throw new AdapterError('INVALID_BOOTSTRAP_RESULT', 'Bootstrap output did not match its version 1 result and exit contract.');
    }
    return { result, pythonVersion: version };
  };
}

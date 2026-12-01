import assert from 'node:assert/strict';
import { execFile } from 'node:child_process';
import { mkdtemp, copyFile, rm, writeFile } from 'node:fs/promises';
import net from 'node:net';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { test } from 'node:test';
import { fileURLToPath } from 'node:url';
import { promisify } from 'node:util';
import { Client } from '@modelcontextprotocol/sdk/client/index.js';
import { StdioClientTransport } from '@modelcontextprotocol/sdk/client/stdio.js';
import { InMemoryTransport } from '@modelcontextprotocol/sdk/inMemory.js';
import { bootstrapArguments, makeAdapter } from '../bootstrap-adapter.mjs';
import { makeServer } from '../server.mjs';

const exec = promisify(execFile);
const launcher = fileURLToPath(new URL('../launch.mjs', import.meta.url));
const expectedTools = ['inspect_environment', 'check_dependencies', 'check_ports', 'inspect_stack',
  'check_migrations', 'get_health_report', 'inspect_runtime_failure', 'get_application_urls'];
const fixtureTarget = { path: 'borrowed', project: 'fixture', url: 'http://localhost:5181/', allowBorrow: true };
const live = process.env.MARROW_TEST_PROJECT && process.env.MARROW_GHOSTLAP_URL;
const client = () => new Client({ name: 'stage03-test', version: '0.1.0' });

class ObservedStdioTransport extends StdioClientTransport {
  async start() {
    const deliver = this.onmessage;
    this.onmessage = message => {
      this.protocolVersion ??= message.result?.protocolVersion;
      deliver(message);
    };
    await super.start();
  }
}

async function stdio(t) {
  const connection = client();
  const transport = new ObservedStdioTransport({ command: process.execPath, args: [launcher, 'runtime'], cwd: tmpdir() });
  t.after(() => connection.close());
  await connection.connect(transport);
  assert.equal(transport.protocolVersion, '2025-11-25');
  return connection;
}

async function fixture(t, adapter) {
  const [clientTransport, serverTransport] = InMemoryTransport.createLinkedPair();
  const connection = client();
  const server = makeServer(adapter);
  t.after(async () => {
    await connection.close();
    await server.close();
  });
  await server.connect(serverTransport);
  await connection.connect(clientTransport);
  return connection;
}

async function tool(connection, name, args = {}, { ok = true, code } = {}) {
  const result = await connection.callTool({ name, arguments: args });
  assert.equal(Boolean(result.isError), !ok);
  assert.equal(result.structuredContent.ok, ok);
  if (code) assert.equal(result.structuredContent.code, code);
  assert.deepEqual(JSON.parse(result.content[0].text), result.structuredContent);
  return result.structuredContent;
}

test('stdio negotiates with the official SDK and discovers exactly eight typed tools from another cwd', async t => {
  const connection = await stdio(t);
  assert.deepEqual(connection.getServerVersion(), { name: 'marrow-runtime', version: '0.1.0' });
  assert.ok(connection.getServerCapabilities().tools);
  const { tools } = await connection.listTools();
  assert.deepEqual(tools.map(row => row.name), expectedTools);
  for (const row of tools) {
    assert.equal(row.inputSchema.type, 'object');
    assert.equal(row.inputSchema.additionalProperties, false);
    assert.equal(row.outputSchema.type, 'object');
    assert.equal(row.annotations.readOnlyHint, true);
  }
  for (const args of [{ port: 80 }, { port: '5174' }, { port: 65536 }, { allowProvision: true }]) {
    assert.equal((await connection.callTool({ name: 'check_ports', arguments: args })).isError, true);
  }
  for (const url of ['file:///etc/hosts', 'https://localhost:5174/', 'http://example.test:5174/',
    'http://localhost.example.test:5174/', 'http://user:synthetic@localhost:5174/',
    'http://localhost:80/', 'http://localhost:70000/', 'http://localhost:5174/?token=fixture',
    'http://localhost:5174/\n']) {
    const result = await connection.callTool({ name: 'inspect_stack', arguments: { target: { ...fixtureTarget, url } } });
    assert.equal(result.isError, true);
    assert.equal(result.structuredContent, undefined);
  }
  assert.equal((await connection.callTool({
    name: 'inspect_runtime_failure', arguments: { failureCode: 'BUSY', target: fixtureTarget },
  })).isError, true);
  assert.equal((await connection.callTool({ name: 'launch', arguments: {} })).isError, true);
  assert.throws(() => bootstrapArguments('launch', {}), { code: 'UNSUPPORTED_OPERATION' });
  assert.throws(() => bootstrapArguments('status', { target: { ...fixtureTarget, allowProvision: true } }), { code: 'INVALID_ARGUMENT' });
});

test('all eight tools against the explicitly authorized borrowed runtime over stdio', { skip: !live }, async t => {
  const connection = await stdio(t);
  const target = { path: 'borrowed', project: process.env.MARROW_TEST_PROJECT,
    url: process.env.MARROW_GHOSTLAP_URL, allowBorrow: true };
  const { data: environment } = await tool(connection, 'inspect_environment');
  assert.ok(environment.candidates.some(row => row.project === target.project));
  const { data: deps } = await tool(connection, 'check_dependencies');
  assert.match(deps.tools.pythonVersion, /^3\./);
  const { data: occupied } = await tool(connection, 'check_ports', { port: Number(new URL(target.url).port) });
  assert.equal(occupied.available, false);

  const { data: stack, ownership } = await tool(connection, 'inspect_stack', { target }, { code: 'READY' });
  assert.equal(ownership, 'borrowed');
  assert.equal(stack.project, target.project);
  assert.ok(stack.containers.some(row => row.service === 'api' && row.health === 'healthy'));
  assert.equal(stack.provenance.classification, 'exact_revision_unverified');
  const { data: migration } = await tool(connection, 'check_migrations', { target });
  assert.equal(migration.migrationJob, 'complete');
  assert.equal(migration.migrator.exitCode, 0);
  assert.equal(migration.perMigrationAttestation, 'unverified');
  const { data: health } = await tool(connection, 'get_health_report', { target });
  assert.equal(health.gameplayExecuted, false);
  assert.equal(health.liveReadiness.routing.realtimeSchemaVersion, 1);
  const { data: diagnosis } = await tool(connection, 'inspect_runtime_failure', { failureCode: 'BUSY' });
  assert.equal(diagnosis.source, 'supplied_code');
  assert.equal(diagnosis.failureCode, 'BUSY');
  const { data: url } = await tool(connection, 'get_application_urls', { target });
  assert.equal(url.verifiedUrl, target.url);
  await tool(connection, 'get_application_urls', { target: { ...target, allowBorrow: false } },
    { ok: false, code: 'AUTHORIZATION_REQUIRED' });
  if (process.env.MARROW_TEST_UNRELATED_PROJECT) {
    const rejected = await tool(connection, 'inspect_stack', { target: { ...target, project: process.env.MARROW_TEST_UNRELATED_PROJECT } },
      { ok: false, code: 'OWNERSHIP_REFUSED' });
    assert.equal(rejected.ownership, 'unrelated');
    assert.equal(rejected.data.containers, undefined);
  }
});

test('adapter failures remain valid MCP results', async t => {
  const missingPython = await fixture(t, makeAdapter({ python: join(tmpdir(), 'marrow-absent-python') }));
  await tool(missingPython, 'inspect_environment', {}, { ok: false, code: 'PYTHON_REQUIRED' });
  const missingBootstrap = await fixture(t, makeAdapter({ bootstrap: join(tmpdir(), 'marrow-absent-bootstrap.py') }));
  await tool(missingBootstrap, 'inspect_environment', {}, { ok: false, code: 'BOOTSTRAP_MISSING' });
  const bad = await fixture(t, makeAdapter({ execute: async (_command, args) => ({
    stdout: args.includes('-c') ? '3.14.2' : 'invalid json: password=bad-fixture',
  }) }));
  const result = await tool(bad, 'inspect_environment', {}, { ok: false, code: 'INVALID_BOOTSTRAP_RESULT' });
  assert.doesNotMatch(JSON.stringify(result), /bad-fixture/);
  const incomplete = await fixture(t, makeAdapter({ execute: async (_command, args) => ({
    stdout: args.includes('-c') ? '3.14.2' : JSON.stringify({
      schemaVersion: 1, operation: 'discover', ok: true, code: 'OK', path: null, ownership: null,
      data: {}, missingPrerequisites: [], error: null, recovery: null,
    }),
  }) }));
  await tool(incomplete, 'inspect_environment', {}, { ok: false, code: 'INVALID_BOOTSTRAP_RESULT' });
});

test('structured nonzero exits preserve diagnosis and strip synthetic secrets', async t => {
  const secrets = ['synthetic-password', 'synthetic-csrf', 'synthetic-cookie', 'synthetic-kiro-key',
    'synthetic-connection-string', 'synthetic-env-value'];
  const failure = {
    schemaVersion: 1, operation: 'status', ok: false, code: 'PROVISION_FAILED', ownership: 'toolkit-owned', path: 'fresh',
    data: { checkpoint: 'migration', migration: 'exited', password: secrets[0], csrf: secrets[1], cookie: secrets[2],
      credentials: secrets[3], details: { connectionString: secrets[4], environment: secrets[5] } },
    missingPrerequisites: [secrets[3]], error: { message: secrets.join(' ') }, recovery: secrets[5],
  };
  const connection = await fixture(t, makeAdapter({ execute: async (_command, args) => {
    if (args.includes('-c')) return { stdout: '3.14.2' };
    throw Object.assign(new Error(secrets[0]), { code: 7, stdout: JSON.stringify(failure), stderr: secrets[3] });
  } }));
  const result = await tool(connection, 'inspect_runtime_failure', { target: { path: 'fresh' } },
    { ok: false, code: 'PROVISION_FAILED' });
  assert.equal(result.data.checkpoint, 'migration');
  assert.equal(result.data.migrationJob, 'exited');
  assert.equal(result.data.source, 'live_status');
  for (const secret of secrets) assert.ok(!JSON.stringify(result).includes(secret));
});

test('real timeout kills the owned Python process', async t => {
  const directory = await mkdtemp(join(tmpdir(), 'marrow timeout '));
  t.after(() => rm(directory, { recursive: true, force: true }));
  const entry = join(directory, 'slow fixture.py');
  const pidFile = join(directory, 'pid');
  await writeFile(entry, `import os, time\nfrom pathlib import Path\nPath(${JSON.stringify(pidFile)}).write_text(str(os.getpid()))\ntime.sleep(30)\n`);
  const connection = await fixture(t, makeAdapter({ bootstrap: entry, timeout: 1000 }));
  await tool(connection, 'inspect_environment', {}, { ok: false, code: 'BOOTSTRAP_TIMEOUT' });
  const { readFile } = await import('node:fs/promises');
  const pid = Number(await readFile(pidFile, 'utf8'));
  assert.throws(() => process.kill(pid, 0), { code: 'ESRCH' });
});

test('a controlled bound port is reported as occupied by the shared bootstrap', async t => {
  const server = net.createServer();
  await new Promise((resolve, reject) => server.listen(0, '127.0.0.1', resolve).once('error', reject));
  t.after(() => server.close());
  const connection = await stdio(t);
  const { data } = await tool(connection, 'check_ports', { port: server.address().port });
  assert.equal(data.available, false);
});

test('launcher gives actionable stderr and no stdout when packages or browser are absent', async t => {
  const directory = await mkdtemp(join(tmpdir(), 'marrow missing '));
  t.after(() => rm(directory, { recursive: true, force: true }));
  for (const name of ['launch.mjs', 'dependencies.mjs', 'package.json']) {
    await copyFile(new URL(`../${name}`, import.meta.url), join(directory, name));
  }
  await assert.rejects(exec(process.execPath, [join(directory, 'launch.mjs'), 'runtime']), error => {
    assert.equal(error.stdout, '');
    assert.match(error.stderr, /prepare-local/);
    return true;
  });
  await assert.rejects(exec(process.execPath, [launcher, 'playwright'], {
    env: { ...process.env, MARROW_GHOSTLAP_URL: fixtureTarget.url,
      MARROW_BROWSER_EXECUTABLE: join(directory, 'absent') },
  }), error => {
    assert.equal(error.stdout, '');
    assert.match(error.stderr, /installed executable/);
    assert.doesNotMatch(error.stderr, /downloading/i);
    return true;
  });
});

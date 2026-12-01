import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { appendFileSync, copyFileSync, mkdirSync, mkdtempSync, rmSync, symlinkSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { test } from 'node:test';
import { Client } from '@modelcontextprotocol/sdk/client/index.js';
import { StdioClientTransport } from '@modelcontextprotocol/sdk/client/stdio.js';
import { loadCatalog, validateCatalog } from '../catalog-validation.mjs';

const root = fileURLToPath(new URL('../../../../', import.meta.url));
const launcher = fileURLToPath(new URL('../../launch.mjs', import.meta.url));
const catalog = loadCatalog();
const knownTools = ['list_capabilities', 'inspect_engine_contracts', 'inspect_domain_adapters',
  'get_integration_requirements', 'inspect_history_model', 'get_invariant_catalog',
  'recommend_adapter_pattern', 'verify_dependency_boundary'];

class ObservedTransport extends StdioClientTransport {
  async start() {
    const receive = this.onmessage;
    this.onmessage = message => {
      this.protocolVersion ??= message.result?.protocolVersion;
      receive?.(message);
    };
    await super.start();
  }
}

function temp(t) {
  const path = mkdtempSync(join(tmpdir(), 'Marrow source test '));
  t.after(() => rmSync(path, { recursive: true, force: true }));
  return path;
}

function fixture(t) {
  const path = temp(t);
  for (const relative of Object.keys(catalog.sourceHashes)) {
    const to = join(path, relative);
    mkdirSync(dirname(to), { recursive: true });
    copyFileSync(join(root, relative), to);
  }
  return path;
}

async function connect(t, { cwd = root, engineRoot } = {}) {
  const client = new Client({ name: 'intelligence-test', version: '1.0.0' });
  const env = Object.fromEntries(Object.entries(process.env).filter(([key]) => key !== 'MARROW_ENGINE_ROOT'));
  if (engineRoot) env.MARROW_ENGINE_ROOT = engineRoot;
  const transport = new ObservedTransport({ command: process.execPath, args: [launcher, 'intelligence'], cwd, env });
  t.after(() => client.close());
  await client.connect(transport);
  return { client, transport };
}

async function call(client, name, args = {}, code = 'OK') {
  const result = await client.callTool({ name, arguments: args });
  const payload = result.structuredContent;
  assert.equal(payload.code, code, name + ' returned ' + JSON.stringify(payload));
  assert.equal(result.isError, code !== 'OK');
  assert.deepEqual(JSON.parse(result.content[0].text), payload);
  assert.ok(Buffer.byteLength(result.content[0].text) <= 18_000);
  return payload;
}

test('catalog schema, source fingerprints, unique IDs, source anchors and dependency graph', () => {
  assert.equal(validateCatalog(catalog).code, 'OK');
  assert.deepEqual(catalog.projects.find(p => p.id === 'Marrow.Timeline').references, ['Marrow.Kernel']);
  assert.deepEqual(catalog.projects.find(p => p.id === 'Marrow.Infrastructure').references, ['Marrow.Kernel', 'Marrow.Timeline']);
  assert.ok(catalog.invariants.some(entry => entry.classification === 'requires_new_adapter'));
  assert.ok(catalog.capabilities.some(entry => entry.classification === 'unsupported'));
  assert.ok(catalog.invariants.every(entry => entry.verification.procedure));
});

test('invalid schema, duplicate IDs, dangling references and unsupported pattern memberships fail validation', () => {
  const malformed = structuredClone(catalog);
  malformed.metadata.schemaVersion = 4;
  assert.equal(validateCatalog(malformed).code, 'CATALOG_INVALID');
  const duplicate = structuredClone(catalog);
  duplicate.capabilities.push(duplicate.capabilities[0]);
  assert.match(validateCatalog(duplicate).issues[0], /Duplicate ID/);
  const dangling = structuredClone(catalog);
  dangling.patterns[0].capabilities.push('external-distribution');
  assert.match(validateCatalog(dangling).issues[0], /Unresolved reference/);
  dangling.patterns[0].sources[0].path = 'src/../../private.cs';
  assert.equal(validateCatalog(dangling).code, 'CATALOG_INVALID');
});

test('changed graph claims, invalid anchors and declarations are detected independently of hashes', () => {
  const wrong = structuredClone(catalog);
  wrong.projects.find(p => p.id === 'Marrow.Timeline').references = [];
  wrong.contracts[0].sources[0].symbol = 'public interface MadeUpEngine';
  wrong.contracts[0].declaration = 'public interface MadeUpEngine {}';
  const status = validateCatalog(wrong);
  assert.equal(status.code, 'STALE_CATALOG');
  assert.deepEqual(status.issues.map(x => x.split(':')[0]), ['Missing anchor', 'Changed declaration', 'Changed project facts']);
});

test('SDK initializes, discovers exactly eight typed read-only tools, calls all eight and closes', async t => {
  const { client, transport } = await connect(t);
  assert.equal(transport.protocolVersion, '2025-11-25');
  assert.deepEqual(client.getServerVersion(), { name: 'marrow-intelligence', version: '0.1.0' });
  const { tools } = await client.listTools();
  assert.deepEqual(tools.map(t => t.name), knownTools);
  assert.ok(tools.every(t => !t.inputSchema.additionalProperties && t.outputSchema && t.annotations.readOnlyHint));
  const capabilities = (await call(client, 'list_capabilities')).data;
  assert.equal(capabilities.items[0].id, 'ordered-journal');
  assert.equal(capabilities.nextOffset, 4);
  assert.equal((await call(client, 'list_capabilities', { offset: 4 })).data.nextOffset, null);
  const contract = (await call(client, 'inspect_engine_contracts', { id: 'ITimelineEngine' })).data.items[0];
  assert.match(contract.declaration, /Task<Result<VerifiedState<TState>, TimelineError>> RestoreAsync\(\s+TimelineId history, long position, CancellationToken ct\);/);
  assert.equal(contract.sources[0].path, 'src/Marrow.Timeline/TimelineEngine.cs');
  assert.match(contract.sources[0].sha256, /^[a-f0-9]{64}$/);
  const adapters = (await call(client, 'inspect_domain_adapters')).data.items;
  assert.deepEqual(adapters.map(x => x.id), ['ghost-lap', 'revenant']);
  assert.ok(adapters[0].sources.some(ref => ref.path === 'src/GhostLap/Solo/TickRecorder.cs'));
  assert.ok(adapters[1].sources.some(ref => ref.path === 'src/Revenant/Counterfactual/V4ReplayWorker.cs'));
  assert.equal((await call(client, 'get_integration_requirements')).data.primaryPattern, 'P06');
  const model = (await call(client, 'inspect_history_model')).data;
  assert.ok(model.items.some(item => item.id === 'INV-BRANCH'));
  assert.match(model.coordinates[1].coordinate, /fact sequence/);
  const checkpoint = (await call(client, 'get_invariant_catalog', { id: 'INV-CKPT' })).data.items[0];
  assert.ok(checkpoint.tests.some(ref => ref.kind === 'test' && ref.symbol.startsWith('A_rehashed_forged_checkpoint')));
  assert.equal((await call(client, 'recommend_adapter_pattern')).data.primaryPattern, 'P06');
  const boundary = (await call(client, 'verify_dependency_boundary', {
    mode: 'shipped-engine', components: ['Marrow.Infrastructure'],
    references: [{ from: 'Marrow.Infrastructure', to: 'Marrow.Timeline' }],
  })).data;
  assert.deepEqual(boundary.transitive, ['Marrow.Kernel', 'Marrow.Timeline']);
  assert.equal(boundary.verdict, 'conditional');
  await client.close();
  assert.equal(transport.pid, null);
});

test('representative profiles yield direct, frontend, ordered, service, CRUD and incomplete patterns', async t => {
  const { client } = await connect(t);
  const cases = [
    [{ language: 'csharp', backend: 'dotnet', framework: 'net10.0', history: 'ordered', state: 'event-sourced' }, ['P01', 'P04']],
    [{ language: 'typescript', backend: 'dotnet', framework: 'net10.0', frontend: 'react' }, ['P02']],
    [{ language: 'python', backend: 'non-dotnet', history: 'none', state: 'mutable-crud' }, ['P03', 'P05']],
    [{ language: 'javascript', backend: 'non-dotnet' }, ['P03']],
    [{ language: 'csharp', backend: 'dotnet', framework: 'net10.0', history: 'none', state: 'mutable-crud' }, ['P01', 'P05']],
    [{ language: 'csharp', framework: 'net8.0' }, ['P06']],
    [{}, ['P06']],
  ];
  for (const [profile, ids] of cases) {
    const { data } = await call(client, 'recommend_adapter_pattern', profile);
    assert.deepEqual(data.patterns.map(p => p.id), ids);
    if (ids.includes('P03')) assert.equal(data.patterns[0].classification, 'requires_new_service_boundary');
    if (ids.includes('P05')) assert.ok(data.missing.some(x => x.includes('Earlier history')));
  }
});

test('unknown IDs, unsupported domain, malformed/oversized input and path traversal are refused safely', async t => {
  const { client } = await connect(t);
  await call(client, 'inspect_engine_contracts', { id: 'TimeTravelAsync' }, 'NOT_FOUND');
  await call(client, 'list_capabilities', { id: 'arbitrary-undo' }, 'NOT_FOUND');
  await call(client, 'inspect_domain_adapters', { domain: 'third-app' }, 'UNSUPPORTED');
  await call(client, 'inspect_engine_contracts', { id: '../../private.txt' }, 'INVALID_INPUT');
  const secrets = await call(client, 'inspect_engine_contracts', { arbitraryPrivateKey: '/private/example' }, 'INVALID_INPUT');
  assert.doesNotMatch(JSON.stringify(secrets), /arbitraryPrivateKey|\/private\/example/);
  await call(client, 'inspect_engine_contracts', { id: 'a'.repeat(5000) }, 'INVALID_INPUT');
  await call(client, 'get_invariant_catalog', { limit: 'six' }, 'INVALID_INPUT');
  await call(client, 'verify_dependency_boundary', { mode: 'shipped-engine', components: [], references: [] }, 'INVALID_INPUT');
});

test('boundary check distinguishes missing infrastructure, invalid edges, domain dependencies and unsupported bindings', async t => {
  const { client } = await connect(t);
  const mode = 'shipped-engine';
  const missing = await call(client, 'verify_dependency_boundary', { mode, components: ['Marrow.Timeline'] }, 'INCOMPATIBLE');
  assert.deepEqual(missing.data.missing, ['Marrow.Infrastructure']);
  const domain = await call(client, 'verify_dependency_boundary', { mode, components: ['Marrow.Infrastructure', 'GhostLap'],
    references: [{ from: 'Marrow.Kernel', to: 'GhostLap' }] }, 'INCOMPATIBLE');
  assert.deepEqual(domain.data.unnecessary, ['GhostLap']);
  assert.equal(domain.data.conflicts.length, 2);
  await call(client, 'verify_dependency_boundary', { mode: 'native-binding', components: ['Marrow.Timeline'] }, 'UNSUPPORTED');
  await call(client, 'verify_dependency_boundary', { mode: 'contracts-only', components: ['Marrow.Timeline', 'External.App'] }, 'UNVERIFIED');
});

test('default and explicit engine roots work from unrelated caller cwd with spaces', async t => {
  const cwd = temp(t);
  const source = fixture(t);
  const a = await connect(t, { cwd });
  const b = await connect(t, { cwd, engineRoot: source });
  const [defaultResult, explicitResult] = await Promise.all([
    call(a.client, 'inspect_engine_contracts', { id: 'ITimelineEngine' }),
    call(b.client, 'inspect_engine_contracts', { id: 'ITimelineEngine' }),
  ]);
  assert.deepEqual(defaultResult, explicitResult);
});

test('missing root reports sanitized error and withholds facts', async t => {
  const missing = temp(t);
  const { client } = await connect(t, { engineRoot: missing });
  const result = await call(client, 'list_capabilities', {}, 'ENGINE_ROOT_MISSING');
  assert.equal(result.sourceIdentity, null);
  assert.ok(!JSON.stringify(result).includes(missing));
});

test('missing, changed or redirected evidence yields stale catalog and withholds factual results', async t => {
  const path = fixture(t);
  const { client } = await connect(t, { engineRoot: path });
  await call(client, 'inspect_engine_contracts', { id: 'ITimelineEngine' });
  const evidence = 'src/Marrow.Timeline/TimelineEngine.cs';
  appendFileSync(join(path, evidence), '\n// fixture change\n');
  const changed = await call(client, 'inspect_engine_contracts', { id: 'ITimelineEngine' }, 'STALE_CATALOG');
  assert.match(changed.data.issues[0], /Changed evidence: src\/Marrow.Timeline\/TimelineEngine.cs/);
  assert.equal(changed.sourceIdentity, null);
  const testEvidence = 'tests/Marrow/Timeline/TimelineRulesTests.cs';
  rmSync(join(path, testEvidence));
  assert.ok(validateCatalog(catalog, path).issues.some(issue => issue.includes('Missing or inaccessible evidence: ' + testEvidence)));
  const unrelated = join(temp(t), 'unrelated.txt');
  writeFileSync(unrelated, 'unrelated sentinel');
  symlinkSync(unrelated, join(path, testEvidence));
  const redirected = await call(client, 'get_invariant_catalog', { id: 'INV-ORDER' }, 'STALE_CATALOG');
  assert.doesNotMatch(JSON.stringify(redirected), /unrelated sentinel|unrelated.txt/);
});

test('intelligence launcher gives an actionable dependency error without installing packages', t => {
  const path = temp(t);
  for (const file of ['launch.mjs', 'dependencies.mjs', 'package.json']) {
    copyFileSync(join(dirname(launcher), file), join(path, file));
  }
  const result = spawnSync(process.execPath, [join(path, 'launch.mjs'), 'intelligence'], { cwd: path, encoding: 'utf8' });
  assert.equal(result.status, 1);
  assert.equal(result.stdout, '');
  assert.match(result.stderr, /npm --prefix tools\/marrow-runtime-mcp run prepare-local/);
});

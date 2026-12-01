/** Exercise the actual registered and materialized bindings from an external cwd. */
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { Client } from '@modelcontextprotocol/sdk/client/index.js';
import { StdioClientTransport } from '@modelcontextprotocol/sdk/client/stdio.js';

const [target, power] = process.argv.slice(2);
assert.ok(target && power, 'Pass the registered target and materialized or installed Power directories.');
const server = 'marrow-intelligence';
const read = path => JSON.parse(readFileSync(path, 'utf8'));
const workspace = read(resolve(target, '.kiro/settings/mcp.json')).mcpServers[server];
const installed = read(resolve(power, 'mcp.json')).mcpServers[server];
assert.equal(installed.type, 'stdio');
for (const key of ['command', 'args', 'env']) assert.deepEqual(workspace[key], installed[key]);

const cases = [
  ['list_capabilities', {}, 'OK', data => assert.equal(data.items[0].id, 'ordered-journal')],
  ['inspect_engine_contracts', { id: 'ITimelineEngine' }, 'OK', data => {
    assert.match(data.items[0].declaration, /RestoreAsync/);
    assert.equal(data.items[0].sources[0].path, 'src/Marrow.Timeline/TimelineEngine.cs');
  }],
  ['inspect_domain_adapters', {}, 'OK', data => assert.deepEqual(data.items.map(x => x.id), ['ghost-lap', 'revenant'])],
  ['get_integration_requirements', {}, 'OK', data => assert.equal(data.primaryPattern, 'P06')],
  ['inspect_history_model', {}, 'OK', data => assert.ok(data.items.some(x => x.id === 'INV-BRANCH'))],
  ['get_invariant_catalog', { id: 'INV-CKPT' }, 'OK', data => assert.equal(data.items[0].id, 'INV-CKPT')],
  ['recommend_adapter_pattern', { language: 'python', backend: 'non-dotnet', history: 'ordered' }, 'OK',
    data => assert.equal(data.primaryPattern, 'P03')],
  ['verify_dependency_boundary', { mode: 'shipped-engine', components: ['Marrow.Infrastructure'] }, 'OK',
    data => assert.equal(data.verdict, 'conditional')],
  ['inspect_domain_adapters', { domain: 'third-app' }, 'UNSUPPORTED', data => assert.deepEqual(data, {})],
];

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

async function exercise(binding, cwd) {
  const transport = new ObservedTransport({
    command: binding.command, args: binding.args, env: { ...process.env, ...binding.env }, cwd,
  });
  const client = new Client({ name: 'marrow-registration-check', version: '1.0.0' });
  const outcomes = [];
  try {
    await client.connect(transport);
    assert.equal(transport.protocolVersion, '2025-11-25');
    assert.deepEqual(client.getServerVersion(), { name: server, version: '0.1.0' });
    const { tools } = await client.listTools();
    assert.deepEqual(tools.map(tool => tool.name), cases.slice(0, 8).map(([name]) => name));
    assert.ok(tools.every(tool => tool.annotations.readOnlyHint && tool.inputSchema && tool.outputSchema));
    let identity;
    for (const [name, args, code, check] of cases) {
      const result = await client.callTool({ name, arguments: args });
      const payload = result.structuredContent;
      assert.equal(payload.code, code);
      assert.equal(Boolean(result.isError), code !== 'OK');
      assert.deepEqual(JSON.parse(result.content[0].text), payload);
      check(payload.data);
      assert.match(payload.sourceIdentity.head, /^[a-f0-9]{40}$/);
      identity ??= { catalogVersion: payload.catalogVersion, source: payload.sourceIdentity };
      assert.equal(payload.catalogVersion, identity.catalogVersion);
      assert.deepEqual(payload.sourceIdentity, identity.source);
      outcomes.push({ name, args, code });
    }
    return { server: client.getServerVersion(), protocolVersion: transport.protocolVersion,
      engineRoot: binding.env.MARROW_ENGINE_ROOT, ...identity, outcomes };
  } finally {
    await client.close();
    assert.equal(transport.pid, null);
  }
}

const workspaceResult = await exercise(workspace, target);
const powerResult = await exercise(installed, target);
assert.deepEqual(powerResult, workspaceResult);
console.log(JSON.stringify({ workspace: workspaceResult, power: powerResult, cleanShutdown: true }, null, 2));

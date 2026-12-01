import assert from 'node:assert/strict';
import { test } from 'node:test';
import { fileURLToPath } from 'node:url';
import { Client } from '@modelcontextprotocol/sdk/client/index.js';
import { StdioClientTransport } from '@modelcontextprotocol/sdk/client/stdio.js';

test('official tool catalog is scoped and navigation requires current launch state', async t => {
  const client = new Client({ name: 'workflow-test', version: '1.0.0' });
  const launcher = fileURLToPath(new URL('../launch.mjs', import.meta.url));
  const env = Object.fromEntries(Object.entries(process.env).filter(([key]) => key !== 'MARROW_GHOSTLAP_URL'));
  await client.connect(new StdioClientTransport({
    command: process.execPath, args: [launcher, 'workflow-playwright'], env,
  }));
  t.after(() => client.close());
  const { tools } = await client.listTools();
  assert.deepEqual(tools.map(tool => tool.name).sort(), [
    'bind_launch_run', 'browser_click', 'browser_close', 'browser_navigate', 'browser_snapshot', 'verify_prepared_revenant',
  ]);
  const navigation = await client.callTool({ name: 'browser_navigate', arguments: { url: 'https://example.test/' } });
  assert.equal(navigation.isError, true);
  assert.match(navigation.content[0].text, /Bind an authorized launch run/);
  const invalid = await client.callTool({ name: 'bind_launch_run', arguments: { runId: 'invalid' } });
  assert.equal(invalid.isError, true);
  assert.match(invalid.content[0].text, /exact current run identifier/);
});

import { execFile } from 'node:child_process';
import { mkdtempSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { promisify } from 'node:util';
import { Client } from '@modelcontextprotocol/sdk/client/index.js';
import { InMemoryTransport } from '@modelcontextprotocol/sdk/inMemory.js';
import { Server } from '@modelcontextprotocol/sdk/server/index.js';
import { StdioServerTransport } from '@modelcontextprotocol/sdk/server/stdio.js';
import { CallToolRequestSchema, ListToolsRequestSchema } from '@modelcontextprotocol/sdk/types.js';
import { resolvePython } from '../bootstrap/python-host.mjs';
import { selectBrowser } from './browser.mjs';
import { toolkitRequire } from './dependencies.mjs';
import { localUrl } from './inputs.mjs';
import { preparedUrl, verifyRevenant } from './revenant-browser.mjs';

const runIdPattern = '^[a-f0-9]{32}$';
const runId = new RegExp(runIdPattern);
const operations = ['browser_navigate', 'browser_snapshot', 'browser_click', 'browser_close'];
const helper = fileURLToPath(new URL('../bootstrap/ghostlap_workflow.py', import.meta.url));
const exec = promisify(execFile);

let interpreter;
export async function privateRun(operation, ...args) {
  interpreter ??= resolvePython().catch(error => {
    interpreter = undefined;
    throw error;
  });
  const { command, prefix } = await interpreter;
  let stdout;
  try {
    ({ stdout } = await exec(command, [...prefix, '-B', helper, operation, ...args], { timeout: 40000, windowsHide: true }));
  } catch (error) {
    stdout = error.stdout;
  }
  const result = stdout && JSON.parse(stdout);
  if (result?.ok !== true) {
    throw new Error(result?.error?.message ?? 'Launch state unavailable. Check Python and the current Runtime step.');
  }
  return result.data;
}

async function connectOfficial(origin, directory, browser, application) {
  const { createConnection } = toolkitRequire('@playwright/mcp');
  const official = await createConnection({
    browser: {
      browserName: 'chromium',
      isolated: true,
      launchOptions: { headless: true, executablePath: browser },
      contextOptions: {
        serviceWorkers: 'block',
        ...(application === 'revenant' ? { reducedMotion: 'reduce', viewport: { width: 1440, height: 960 } } : {}),
      },
    },
    network: { allowedOrigins: [origin] },
    imageResponses: 'omit',
    ignoreRoots: true,
    outputDir: directory,
  });
  const client = new Client({ name: 'marrow-workflow-playwright', version: '1.0.0' });
  const [incoming, outgoing] = InMemoryTransport.createLinkedPair();
  await official.connect(incoming);
  await client.connect(outgoing);
  return client;
}

function text(payload) {
  return (payload.content ?? []).filter(part => part.type === 'text').map(part => part.text).join('\n');
}

function error(message) {
  return { isError: true, content: [{ type: 'text', text: message }] };
}

export async function start() {
  const directory = mkdtempSync(join(tmpdir(), 'marrow-workflow-playwright-'));
  process.once('exit', () => rmSync(directory, { recursive: true, force: true }));

  // The official schemas are available during session initialization, before a run is
  // selected. This catalog connection is closed without executing any browser tool.
  const catalog = await connectOfficial('http://127.0.0.1:1', directory);
  const { tools } = await catalog.listTools();
  await catalog.close();
  const allowed = tools.filter(tool => operations.includes(tool.name));
  if (allowed.length !== operations.length) throw new Error('The pinned Playwright tool catalog is incomplete.');

  let active;
  let pending = false;
  const server = new Server({ name: 'marrow-workflow-playwright', version: '1.0.0' },
    { capabilities: { tools: {} }, instructions: 'Bind the current workflow run before using the isolated Microsoft Playwright MCP tools.' });
  server.setRequestHandler(ListToolsRequestSchema, async () => ({
    tools: [{
      name: 'bind_launch_run',
      description: 'Bind an isolated browser to the authorized URL and identity of the current Marrow launch run.',
      inputSchema: { type: 'object', properties: { runId: { type: 'string', pattern: runIdPattern } },
        required: ['runId'], additionalProperties: false },
    }, {
      name: 'verify_prepared_revenant',
      description: 'Exercise the prepared Revenant scenario, verify the comparison and principal screens, and close the isolated browser. Requires a bound Revenant launch run.',
      inputSchema: { type: 'object', additionalProperties: false },
    }, ...allowed],
  }));
  server.setRequestHandler(CallToolRequestSchema, async request => {
    if (pending) return error('Wait for the current isolated browser operation to finish.');
    pending = true;
    try {
      const { name, arguments: input = {} } = request.params;
      if (name === 'bind_launch_run') {
        if (active || typeof input.runId !== 'string' || !runId.test(input.runId)) {
          return error('Provide the exact current run identifier before opening an isolated browser.');
        }
        const browser = selectBrowser();
        const { runtime, ticket, application } = await privateRun('browser-target', input.runId);
        const url = application === 'revenant' ? preparedUrl(runtime.url) : localUrl.parse(runtime.url);
        const client = await connectOfficial(new URL(url).origin, directory, browser, application);
        active = { client, url, ticket, application, runId: input.runId, stage: 'bound', soloRef: undefined };
        return { content: [{ type: 'text', text: JSON.stringify({ ok: true, runId: input.runId, application, url }) }] };
      }
      if (name === 'verify_prepared_revenant') {
        if (active?.application !== 'revenant' || Object.keys(input).length) return error('Bind the current Revenant run first.');
        const bound = active;
        active = undefined;
        try {
          const { prepared, calls } = await verifyRevenant(bound.client, bound.url);
          await privateRun('browser-pass', bound.runId, bound.ticket, '--prepared-result', JSON.stringify(prepared));
          return { content: [{ type: 'text', text: JSON.stringify({ ok: true, prepared, calls }) }] };
        } finally {
          await bound.client.close();
        }
      }
      if (active?.application === 'revenant' && name !== 'browser_close') {
        return error('Use only the bounded prepared Revenant scenario for this run.');
      }
      if (!active || !operations.includes(name)) return error('Bind an authorized launch run before calling a permitted browser tool.');
      if (name === 'browser_navigate' && (input.url !== active.url || active.stage !== 'bound')) {
        return error('Navigate once to the exact bound Ghost Lap root URL.');
      }
      if (name === 'browser_click' && (active.stage !== 'menu' || !active.soloRef || input.target !== active.soloRef)) {
        return error('Click only the Solo Run reference captured in the current menu snapshot.');
      }
      // Use only the inline snapshot and fixed action arguments. In particular, no filename
      // or modifiers from the tool call can reach the official browser.
      const args = name === 'browser_click' ? { target: active.soloRef, element: 'Solo Run' }
        : name === 'browser_navigate' ? { url: active.url } : {};
      const result = await active.client.callTool({ name, arguments: args });
      if (name === 'browser_close') {
        const closed = active;
        active = undefined;
        await closed.client.close();
        if (!result.isError && closed.stage === 'selector') {
          await privateRun('browser-pass', closed.runId, closed.ticket);
        }
        return result;
      }
      if (!result.isError) {
        if (name === 'browser_navigate') active.stage = 'navigated';
        if (name === 'browser_snapshot' && active.stage === 'navigated') {
          const snapshot = text(result);
          const ref = /button "Solo Run"[^\n]*\[ref=([a-z0-9]+)\]/i.exec(snapshot)?.[1];
          if (ref && snapshot.includes('Main menu')) {
            active.soloRef = ref;
            active.stage = 'menu';
          }
        }
        if (name === 'browser_click') active.stage = 'clicked';
        if (name === 'browser_snapshot' && active.stage === 'clicked'
            && text(result).includes('Choose your head') && text(result).includes('Begin run')) {
          active.stage = 'selector';
        }
      }
      return result;
    } catch (cause) {
      return error(cause.message);
    } finally {
      pending = false;
    }
  });
  server.onclose = () => { void active?.client.close(); };
  await server.connect(new StdioServerTransport());
}

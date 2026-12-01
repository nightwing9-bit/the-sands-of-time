import { McpServer } from '@modelcontextprotocol/sdk/server/mcp.js';
import { StdioServerTransport } from '@modelcontextprotocol/sdk/server/stdio.js';
import { z } from 'zod';
import { AdapterError, failureCodes, makeAdapter } from './bootstrap-adapter.mjs';
import { port, target } from './inputs.mjs';
import { privateRun } from './workflow-playwright.mjs';
import { report } from './report.mjs';

const selection = z.strictObject({ target });
const tools = {
  inspect_environment: ['Discover local tools, storage, loopback port and Ghost Lap runtime candidates.', 'discover', z.strictObject({})],
  check_dependencies: ['Run read-only Stage 02 base preflight and report installation prerequisites.', 'preflight', z.strictObject({})],
  check_ports: ['Check one local loopback port by attempting a temporary bind. Defaults to the Stage 02 fresh port.', 'discover',
    z.strictObject({ port: port.optional() })],
  inspect_stack: ['Inspect ownership, services and compatibility for the selected Ghost Lap runtime.', 'status', selection],
  check_migrations: ['Report migration job and schema-readiness evidence for the selected runtime.', 'status', selection],
  get_health_report: ['Report current Ghost Lap readiness and any previous functional verification.', 'status', selection],
  inspect_runtime_failure: ['Diagnose a live selection or a supplied Stage 02 failure code.', 'status', z.strictObject({
    target: target.optional(), failureCode: z.enum(Object.keys(failureCodes)).optional(),
  }).refine(input => Boolean(input.target) !== Boolean(input.failureCode), 'Supply exactly one of target or failureCode.')],
  get_application_urls: ['Return the live Ghost Lap or current-run Revenant frontend URL.', 'status',
    z.strictObject({ target: target.optional(), application: z.literal('revenant').optional(),
      runId: z.string().regex(/^[a-f0-9]{32}$/).optional() }).refine(
      input => input.target ? !input.application && !input.runId : input.application === 'revenant' && Boolean(input.runId),
      'Supply Ghost Lap target, or Revenant application and current runId.')],
};

const outputSchema = z.object({
  schemaVersion: z.literal(1), tool: z.string(), operation: z.string().nullable(),
  ok: z.boolean(), code: z.string(), path: z.string().nullable(), ownership: z.string().nullable(),
  data: z.record(z.string(), z.unknown()), missingPrerequisites: z.array(z.string()),
  error: z.object({ message: z.string() }).nullable(),
});

export function makeServer(invoke = makeAdapter()) {
  const server = new McpServer({ name: 'marrow-runtime', version: '0.1.0' }, {
    instructions: 'Read-only intelligence for Marrow Local Ghost Lap runtimes. Borrowed selections require explicit authorization.',
  });
  for (const [tool, [description, operation, inputSchema]] of Object.entries(tools)) {
    server.registerTool(tool, {
      description, inputSchema, outputSchema,
      annotations: { readOnlyHint: true, destructiveHint: false, idempotentHint: true, openWorldHint: false },
    }, async (input, { signal }) => {
      let output;
      try {
        if (input.failureCode) {
          output = { schemaVersion: 1, tool, operation: null, ok: true, code: 'OK', path: null, ownership: null,
            data: { source: 'supplied_code', failureCode: input.failureCode, diagnosis: failureCodes[input.failureCode] },
            missingPrerequisites: [], error: null };
        } else if (tool === 'get_application_urls' && input.application === 'revenant') {
          const { runtime, readiness } = await privateRun('runtime-url', input.runId);
          output = { schemaVersion: 1, tool, operation: 'status', ok: true, code: 'OK',
            path: runtime.ownership === 'borrowed' ? 'borrowed' : 'prepared', ownership: runtime.ownership,
            data: { application: 'revenant', frontendUrl: runtime.url, readiness }, missingPrerequisites: [], error: null };
        } else {
          const { result, pythonVersion } = await invoke(operation, input, signal);
          output = report(tool, result, pythonVersion);
        }
      } catch (error) {
        output = { schemaVersion: 1, tool, operation, ok: false,
          code: error instanceof AdapterError ? error.code : 'ADAPTER_ERROR',
          path: null, ownership: null, data: {},
          missingPrerequisites: error.code === 'PYTHON_REQUIRED' ? ['python>=3.10'] : [],
          error: { message: error instanceof AdapterError ? error.message : 'The Runtime MCP operation failed.' } };
      }
      // JSON roundtrip removes undefined fields from optional projections for both encodings.
      const json = JSON.stringify(output);
      return { structuredContent: JSON.parse(json), content: [{ type: 'text', text: json }], isError: !output.ok };
    });
  }
  return server;
}

export async function start() {
  await makeServer().connect(new StdioServerTransport());
}

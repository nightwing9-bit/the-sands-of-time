import { Server } from '@modelcontextprotocol/sdk/server/index.js';
import { StdioServerTransport } from '@modelcontextprotocol/sdk/server/stdio.js';
import { CallToolRequestSchema, ListToolsRequestSchema } from '@modelcontextprotocol/sdk/types.js';
import { z } from 'zod';
import { loadCatalog, validateCatalog } from './catalog-validation.mjs';
import { context, tools } from './tools.mjs';

const name = 'marrow-intelligence';
const version = '0.1.0';
const codes = ['OK', 'INVALID_INPUT', 'NOT_FOUND', 'UNSUPPORTED', 'INCOMPATIBLE', 'UNVERIFIED',
  'ENGINE_ROOT_MISSING', 'STALE_CATALOG', 'CATALOG_INVALID', 'RESULT_LIMIT', 'INTERNAL_ERROR'];
const output = z.strictObject({
  schemaVersion: z.literal(1), tool: z.string(), ok: z.boolean(), code: z.enum(codes),
  catalogVersion: z.string().nullable(), sourceIdentity: z.object({
    timelineApi: z.literal(1), framework: z.string(), sdk: z.string(), rollForward: z.string(),
    head: z.string(), tree: z.string(),
  }).nullable(),
  message: z.string().nullable(), data: z.record(z.string(), z.unknown()),
});

const definitions = Object.entries(tools).map(([name, tool]) => ({
  name, description: tool.description,
  inputSchema: z.toJSONSchema(tool.input, { target: 'draft-7' }),
  outputSchema: z.toJSONSchema(output, { target: 'draft-7' }),
  annotations: { readOnlyHint: true, destructiveHint: false, idempotentHint: true, openWorldHint: false },
}));

function response(tool, code, message, data = {}, metadata = null) {
  const payload = output.parse({
    schemaVersion: 1, tool, ok: code === 'OK', code, message, data,
    catalogVersion: metadata?.catalogVersion ?? null, sourceIdentity: metadata?.engine ?? null,
  });
  const json = JSON.stringify(payload);
  if (Buffer.byteLength(json) > 18_000) return response(tool, 'RESULT_LIMIT', 'Narrow the query or select a smaller page.');
  return { content: [{ type: 'text', text: json }], structuredContent: payload, isError: !payload.ok };
}

export function makeServer() {
  const server = new Server({ name, version }, {
    capabilities: { tools: {} },
    instructions: 'Read-only, source-grounded Marrow knowledge. Recommendations are conditional on declared target facts. Referenced tests are definitions, not executions.',
  });
  server.setRequestHandler(ListToolsRequestSchema, () => ({ tools: definitions }));
  server.setRequestHandler(CallToolRequestSchema, ({ params }) => {
    if (!Object.hasOwn(tools, params.name)) return response('unknown', 'NOT_FOUND', 'Unknown Intelligence tool.');
    const name = params.name;
    try {
      const tool = tools[name];
      const input = params.arguments ?? {};
      if (JSON.stringify(input).length > 4096) return response(name, 'INVALID_INPUT', 'Request exceeds the input limit.');
      const parsed = tool.input.safeParse(input);
      if (!parsed.success) return response(name, 'INVALID_INPUT', 'Use the tool input schema and bounded catalog selectors.');

      const state = validateCatalog(loadCatalog());
      if (state.code !== 'OK') return response(name, state.code, 'Catalog evidence is unavailable; validate against the reviewed engine source.', { issues: state.issues });

      const result = tool.run(context(state.catalog), parsed.data);
      return response(name, result.code, result.message, result.data, state.catalog.metadata);
    } catch {
      return response(name, 'INTERNAL_ERROR', 'The Intelligence tool could not complete the operation.');
    }
  });
  return server;
}

export async function start() {
  await makeServer().connect(new StdioServerTransport());
}

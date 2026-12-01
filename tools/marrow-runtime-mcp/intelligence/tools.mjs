import { z } from 'zod';

const id = z.string().regex(/^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$/);
const category = id.optional();
const domain = id.optional();
const page = { limit: z.int().min(1).max(6).optional(), offset: z.int().min(0).max(99).optional() };
const target = z.strictObject({
  language: z.enum(['csharp', 'javascript', 'typescript', 'python', 'other', 'unknown']).optional(),
  backend: z.enum(['dotnet', 'non-dotnet', 'none', 'unknown']).optional(),
  framework: id.optional(),
  frontend: z.enum(['react', 'other', 'none', 'unknown']).optional(),
  history: z.enum(['ordered', 'partial', 'none', 'unknown']).optional(),
  state: z.enum(['event-sourced', 'mutable-crud', 'simulation', 'other', 'unknown']).optional(),
  persistence: z.enum(['postgres', 'other', 'none', 'unknown']).optional(),
  versions: z.enum(['pinned', 'unpinned', 'unknown']).optional(),
  features: z.array(z.enum(['record', 'restore', 'replay', 'fork', 'compare'])).min(1).max(5).optional(),
});
const proposal = z.strictObject({
  mode: z.enum(['contracts-only', 'shipped-engine', 'proposed-service', 'native-binding']),
  components: z.array(id).min(1).max(10),
  references: z.array(z.strictObject({ from: id, to: id })).max(16).optional(),
});

const answer = data => ({ code: 'OK', message: null, data });
const issue = (code, message, data = {}) => ({ code, message, data });
const unknown = (field) => issue('NOT_FOUND', `Unknown catalog ${field}.`);

function browse(ctx, entries, args, predicate) {
  const selected = entries.filter(predicate);
  if (!selected.length) return unknown('selection');
  const offset = args.offset ?? 0;
  const limit = args.limit ?? 4;
  if (offset >= selected.length) return unknown('page');
  const items = selected.slice(offset, offset + limit).map(ctx.ground);
  return answer({ items, total: selected.length, nextOffset: offset + limit < selected.length ? offset + limit : null });
}

function assess(ctx, input) {
  const { catalog, ground } = ctx;
  const missing = [];
  const conflicts = [];
  const patterns = [];
  const nativeCandidate = input.backend === 'dotnet' ||
    (input.language === 'csharp' && (input.backend === undefined || input.backend === 'unknown'));
  const serviceCandidate = input.backend === 'non-dotnet' || input.backend === 'none' ||
    (!nativeCandidate && ['javascript', 'typescript', 'python', 'other'].includes(input.language));

  if (nativeCandidate && input.framework === catalog.metadata.engine.framework) {
    patterns.push(input.frontend && !['none', 'unknown'].includes(input.frontend) ? 'P02' : 'P01');
  } else if (serviceCandidate) {
    patterns.push('P03');
  } else {
    patterns.push('P06');
    if (nativeCandidate && input.framework && input.framework !== 'unknown') {
      conflicts.push('The declared framework differs from the reviewed net10.0 target. Verify compatibility or retarget before direct reuse.');
    } else {
      missing.push('Evidence for backend runtime and framework compatibility.');
    }
  }

  if (input.history === 'ordered') patterns.push('P04');
  if (input.state === 'mutable-crud' || ['partial', 'none'].includes(input.history)) patterns.push('P05');
  if (input.history === 'unknown' || !input.history) missing.push('Genesis, history completeness and deterministic ordering evidence.');
  if (patterns.includes('P05')) missing.push('Authoritative capture coverage and backfill boundary. Earlier history cannot be assumed recoverable.');
  if (!input.state || input.state === 'unknown') missing.push('State ownership, mutation paths and transition boundary.');
  if (!input.persistence || input.persistence === 'unknown') missing.push('Persistence and transaction boundaries.');
  if (input.persistence && !['postgres', 'unknown'].includes(input.persistence)) {
    conflicts.push('The shipped store uses PostgreSQL. Provision it separately or plan new persistence implementation.');
  }
  if (input.versions !== 'pinned') missing.push('Historical versions and a retention policy for reducers, codecs and context artifacts.');
  if (!input.features) missing.push('Desired temporal operations and domain definition of their coordinates and outcomes.');

  return {
    basis: 'Declared profile only; target evidence is unverified.',
    primaryPattern: patterns[0], patterns: patterns.map(id => ground(catalog.patterns.find(p => p.id === id))),
    framework: catalog.metadata.engine.framework, directReuse: ['P01', 'P02'].includes(patterns[0]) ? 'conditional' : 'unconfirmed',
    projects: { domainContracts: ['Marrow.Timeline'], shippedComposition: ['Marrow.Infrastructure'], transitive: ['Marrow.Kernel'] },
    requiredContracts: ['ITimelineEngine', 'IDeterministicTransition', 'IStateCodec', 'IInputCodec', 'IContextCodec', 'TimelineComponents', 'AddMarrowTimeline'],
    source: ground(catalog.capabilities.find(c => c.id === 'postgres-composition')).sources,
    unsupported: ['Shipped NuGet distribution', 'Native JavaScript/Python binding', 'Generic remote Marrow engine API'],
    missing, conflicts,
  };
}

function dependencyBoundary({ catalog, ground }, input) {
  const byId = new Map(catalog.projects.map(project => [project.id, project]));
  const selected = [...new Set(input.components)];
  const requested = [...new Set([...selected, ...(input.references ?? []).flatMap(edge => [edge.from, edge.to])])];
  const unknownCount = requested.filter(id => !byId.has(id)).length;
  const recognized = requested.filter(id => byId.has(id));
  const closure = new Set();
  function visit(id) {
    if (closure.has(id) || !byId.has(id)) return;
    closure.add(id);
    for (const reference of byId.get(id).references) visit(reference);
  }
  for (const id of selected) visit(id);
  const unnecessary = recognized.filter(id => ['host', 'domain'].includes(byId.get(id).layer));
  const conflicts = unnecessary.map(id => `${id} is application or host code outside the reusable engine boundary.`);
  for (const { from, to } of input.references ?? []) {
    if (byId.has(from) && byId.has(to) && !byId.get(from).references.includes(to)) {
      conflicts.push(`No direct project edge ${from} -> ${to} in the reviewed source.`);
    }
  }
  const required = input.mode === 'contracts-only' ? ['Marrow.Timeline'] : ['Marrow.Timeline', 'Marrow.Infrastructure'];
  const missing = required.filter(id => !closure.has(id));
  const data = {
    recognized: recognized.map(id => ground(byId.get(id))), unnecessary,
    transitive: [...closure].filter(id => !selected.includes(id)), missing, conflicts, unknownCount,
    basis: 'Known project edges checked against source. External project dependencies and fitness remain unverified.',
  };
  if (input.mode === 'native-binding') return issue('UNSUPPORTED', 'No native cross-language Marrow binding is shipped.',
    { ...data, verdict: 'unsupported', evidence: ground(catalog.capabilities.find(c => c.id === 'external-distribution')).sources });
  if (conflicts.length || missing.length) return issue('INCOMPATIBLE', 'Proposal does not satisfy the selected reuse boundary.', { ...data, verdict: 'incompatible' });
  if (unknownCount) return issue('UNVERIFIED', 'Proposal includes external or unknown components.', { ...data, verdict: 'unverified' });
  return answer({ ...data, verdict: 'conditional' });
}

export const tools = {
  list_capabilities: {
    description: 'List reusable capabilities and unsupported boundaries, with source and tests. Filter by category, id or ghost-lap/revenant. Paginate with offset/limit.',
    input: z.strictObject({ id: id.optional(), category, domain, ...page }),
    run: (ctx, args) => browse(ctx, ctx.catalog.capabilities, args, item =>
      (!args.id || args.id === item.id) && (!args.category || args.category === item.category) &&
      (!args.domain || item.domains.includes(args.domain))),
  },
  inspect_engine_contracts: {
    description: 'Read exact declarations and semantics from the reviewed source. Use id ITimelineEngine for the lifecycle interface; filter or paginate associated types.',
    input: z.strictObject({ id: id.optional(), category, ...page }),
    run: (ctx, args) => browse(ctx, ctx.catalog.contracts, args, item =>
      (!args.id || args.id === item.id) && (!args.category || args.category === item.category)),
  },
  inspect_domain_adapters: {
    description: 'Read authoritative Ghost Lap Solo or Revenant Replay integration evidence. Use domain ghost-lap, revenant or both.',
    input: z.strictObject({ domain }),
    run: (ctx, { domain = 'both' }) => {
      const items = ctx.catalog.adapters.filter(adapter => domain === 'both' || adapter.id === domain);
      if (!items.length) return issue('UNSUPPORTED', 'The reviewed domain adapters are ghost-lap and revenant.');
      return answer({ items: items.map(ctx.ground),
        shared: 'Both provide domain state, input, context, pure transition and canonical codecs; the same Timeline implementation owns the verified journal lifecycle.' });
    },
  },
  get_integration_requirements: {
    description: 'Return conditional framework, project, persistence, history and versioning requirements based on a bounded declared target profile.',
    input: target,
    run: (ctx, input) => answer(assess(ctx, input)),
  },
  inspect_history_model: {
    description: 'Read source-grounded ordering, restore, checkpoint, branch, comparison and version semantics. Optional topic: ordering, restore, branching, comparison, versioning, invalid, coordinates.',
    input: z.strictObject({ topic: id.optional() }),
    run: (ctx, { topic }) => {
      const topics = {
        ordering: ['INV-ORDER'], restore: ['INV-EXACT', 'INV-CKPT'], branching: ['INV-FORK', 'INV-SOURCE', 'INV-BRANCH'],
        comparison: ['INV-COMPARE'], versioning: ['INV-VERSIONS'], invalid: ['INV-INVALID'],
        coordinates: ['INV-EXACT'],
      };
      if (topic && !Object.hasOwn(topics, topic)) return unknown('history topic');
      const selected = topic ? topics[topic] : ['INV-ORDER', 'INV-EXACT', 'INV-CKPT', 'INV-FORK', 'INV-SOURCE', 'INV-BRANCH', 'INV-COMPARE', 'INV-INVALID', 'INV-VERSIONS'];
      return answer({
        items: ctx.catalog.invariants.filter(item => selected.includes(item.id)).map(ctx.ground),
        coordinates: ctx.catalog.adapters.map(adapter => ({ id: adapter.id, coordinate: adapter.coordinate, sources: ctx.ground(adapter).sources.slice(0, 2) })),
        topics: Object.keys(topics),
      });
    },
  },
  get_invariant_catalog: {
    description: 'List invariant preconditions, generators, test definitions and proposed verification. Filter by id or scope: core, history, checkpoints, branching, comparison, ghost-lap, revenant, integration.',
    input: z.strictObject({ id: id.optional(), scope: id.optional(), ...page }),
    run: (ctx, args) => browse(ctx, ctx.catalog.invariants, args, item =>
      (!args.id || args.id === item.id) && (!args.scope || args.scope === item.category)),
  },
  recommend_adapter_pattern: {
    description: 'Select a conditional direct .NET, frontend, proposed service, ordered-history, CRUD or insufficient-evidence pattern for declared target facts.',
    input: target,
    run: (ctx, input) => {
      const result = assess(ctx, input);
      return answer({ ...result, requiredInvariants: [...new Set(result.patterns.flatMap(p => p.invariants))] });
    },
  },
  verify_dependency_boundary: {
    description: 'Check proposed component IDs and direct project edges. Use mode contracts-only, shipped-engine, proposed-service or native-binding.',
    input: proposal,
    run: dependencyBoundary,
  },
};

export function context(catalog) {
  const withHash = ref => ({ ...ref, sha256: catalog.sourceHashes[ref.path] });
  return {
    catalog,
    ground(item) {
      return { ...item, sources: item.sources.map(withHash), ...(item.tests ? { tests: item.tests.map(withHash) } : {}) };
    },
  };
}

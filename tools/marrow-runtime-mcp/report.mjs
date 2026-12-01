import { z } from 'zod';
import { AdapterError, failureCodes } from './bootstrap-adapter.mjs';
import { localUrl, port, project } from './inputs.mjs';

const number = z.number().int().nonnegative();
const health = z.enum(['Healthy', 'Degraded', 'Unhealthy']);
const state = z.enum(['created', 'running', 'paused', 'restarting', 'removing', 'exited', 'dead']);
const service = z.enum(['api', 'realtime', 'migrate', 'postgres', 'redis', 'gateway']);
const revision = z.string().regex(/^[a-f0-9]{40}$/);
const version = z.string().regex(/^v?\d+\.\d+\.\d+(?:-desktop\.\d+)?$/);
const checkpoint = z.enum(['allocated', 'data_services', 'migration', 'backend_services', 'gateway',
  'ready', 'stopped', 'borrowed-verified']);
const toolFlags = z.object({
  git: z.boolean(), dockerCli: z.boolean(), localDockerDaemon: z.boolean(), composeSupported: z.boolean(),
  composeVersion: version.nullable().catch(null), node: z.boolean(), npm: z.boolean(), browserOpening: z.boolean(),
});
const machine = z.object({
  os: z.enum(['Darwin', 'Linux', 'Windows', 'FreeBSD']).catch('Other'),
  architecture: z.enum(['arm64', 'aarch64', 'x86_64', 'AMD64', 'x64', 'i386', 'armv7l']).catch('Other'),
  storageFreeBytes: number, stateStorageFreeBytes: number, minimumFreshStorageBytes: number,
  revision: revision.nullable().catch(null), tools: toolFlags,
});
const containers = z.array(z.unknown()).transform(rows => rows.flatMap(row => {
  const result = z.object({
    id: z.string().regex(/^[a-f0-9]{64}$/),
    imageId: z.string().regex(/^sha256:[a-f0-9]{64}$/),
    service, state, health: z.enum(['healthy', 'unhealthy', 'starting']).nullable(),
    startedAt: z.iso.datetime(), exitCode: z.number().int(),
  }).safeParse(row);
  return result.success ? [result.data] : [];
}));
const backend = z.union([z.literal('dependency_healthcheck'), z.object({
  status: z.literal(200), port, dependencies: z.object({ postgres: health, redis: health }),
})]);
const readiness = z.object({
  frontend: z.object({ http: z.literal(200), entry: z.enum(['vite', 'production']), arenaAsset: z.literal(200) }),
  routing: z.object({
    apiContract: z.literal('1.0.0'), realtimeSchemaVersion: z.literal(1),
    unauthenticatedGuest: z.literal(401), unauthenticatedSolo: z.literal(401),
  }),
  backends: z.object({ api: backend, realtime: backend }),
});
const provenance = z.object({
  classification: z.enum(['matching_revision_labels', 'exact_revision_unverified', 'owned_configuration_labels']),
  imageRevisions: z.object({ api: revision.nullable().optional(), realtime: revision.nullable().optional() }),
});
const previous = z.discriminatedUnion('status', [
  z.object({ status: z.literal('previously_verified'), verifiedAt: z.iso.datetime({ offset: true }), matchesCurrentRuntime: z.boolean() }),
  z.object({ status: z.enum(['unavailable', 'unreadable']) }),
]);
const candidates = z.array(z.unknown()).transform(rows => rows.flatMap(row => {
  const result = z.object({ project, classification: z.enum(['ownership_unverified', 'candidate_requires_authorization']) }).safeParse(row);
  return result.success ? [result.data] : [];
}));
const discovery = z.object({
  machine: machine.optional().catch(undefined),
  candidates: candidates.optional().catch(undefined),
  supportedPaths: z.object({ borrowed: z.boolean(), fresh: z.boolean() }).optional().catch(undefined),
  freshPort: z.object({ port, available: z.boolean() }).optional().catch(undefined),
  installation: z.object({
    documentation: z.array(z.string().regex(/^https:\/\/docs\.docker\.com\/(?:desktop\/setup\/install\/(?:mac|windows)-install\/|engine\/install\/|compose\/install\/linux\/)$/)),
  }).optional().catch(undefined),
});
const selected = z.object({
  project: project.optional().catch(undefined),
  containers: containers.optional().catch(undefined),
  frontendUrl: localUrl.optional().catch(undefined),
  readiness: readiness.optional().catch(undefined),
  provenance: provenance.optional().catch(undefined),
  checkpoint: checkpoint.optional().catch(undefined),
  migration: z.union([state, z.enum(['complete', 'missing'])]).optional().catch(undefined),
  previousVerification: previous.optional().catch(undefined),
});
const prerequisiteNames = ['git checkout', 'Docker CLI', 'local Linux Docker daemon', 'Docker Compose >= 2.24',
  'node', 'playwright', 'playwright/browser', 'python>=3.10'];

export function evidence(tool, result, pythonVersion) {
  if (tool === 'inspect_environment' || tool === 'check_dependencies' || tool === 'check_ports') {
    const { machine: host, candidates: detected, supportedPaths, freshPort, installation } = discovery.parse(result.data);
    if (result.ok && (!host || !detected || !supportedPaths || !freshPort || !installation)) {
      throw new AdapterError('INVALID_BOOTSTRAP_RESULT', 'Bootstrap omitted required discovery evidence.');
    }
    const tools = { ...host?.tools, pythonVersion };
    const requirements = {
      required: ['Git', 'Python >= 3.10', 'local Linux Docker daemon'],
      freshOnly: ['Docker Compose >= 2.24', 'Stage 02 free-space floor'],
      browserAcceptance: ['Node.js', 'Playwright', 'compatible Chromium browser'],
      ordinaryBrowserOpen: ['platform browser opener'],
    };
    if (tool === 'check_ports') return freshPort ? { probe: 'local_bind', ...freshPort } : {};
    if (tool === 'inspect_environment') {
      const missingPrerequisites = [
        ...(!tools.git ? ['git checkout'] : []),
        ...(!tools.dockerCli ? ['Docker CLI'] : !tools.localDockerDaemon ? ['local Linux Docker daemon'] : []),
      ];
      return { machine: host && { ...host, tools }, missingPrerequisites, candidates: detected, supportedPaths, freshPort };
    }
    return { tools, requirements, supportedPaths, installation: {
      status: result.ok ? 'base_prerequisites_ready' : 'review_prerequisites',
      approval: 'Manual authorization is required for installation or provisioning.',
      documentation: installation?.documentation ?? [],
    } };
  }

  // An unrelated project's metadata is outside the selected Ghost Lap runtime.
  const selection = result.ownership === 'unrelated' ? {} : selected.parse(result.data);
  const { readiness: ready, frontendUrl, migration, containers: rows, checkpoint: stage } = selection;
  if (result.ok && (!selection.project || !frontendUrl || !ready || !selection.provenance || !migration || !rows?.length)) {
    throw new AdapterError('INVALID_BOOTSTRAP_RESULT', 'Bootstrap omitted required runtime readiness evidence.');
  }
  const recorder = ready?.routing.unauthenticatedSolo === 401 ? 'authentication_gate_observed' : 'unverified';
  if (tool === 'get_application_urls') {
    return { status: result.ok && frontendUrl ? 'verified_running' : frontendUrl ? 'unverified_candidate'
      : result.path === 'fresh' && result.ownership === 'missing' ? 'not_provisioned' : 'unavailable',
    verifiedUrl: result.ok ? frontendUrl ?? null : null, candidateUrl: result.ok ? null : frontendUrl ?? null };
  }
  if (tool === 'check_migrations') return {
    migrationJob: migration ?? 'unverified',
    migrator: rows?.find(row => row.service === 'migrate') ?? null, checkpoint: stage ?? null,
    schemaReadiness: ready?.routing ?? null, recorder, perMigrationAttestation: 'unverified',
  };
  if (tool === 'get_health_report') return {
    project: selection.project, liveReadiness: ready ?? null, recorder, provenance: selection.provenance,
    previousVerification: selection.previousVerification ?? { status: 'unavailable' }, gameplayExecuted: false,
  };
  if (tool === 'inspect_runtime_failure') return {
    source: 'live_status', diagnosis: failureCodes[result.code] ?? null,
    checkpoint: stage ?? null, migrationJob: migration ?? 'unverified', liveReadiness: ready ?? null,
  };
  return { ...selection, lifecycle: result.ok ? 'ready' : result.ownership === 'missing' ? 'missing' : 'unavailable' };
}

export function report(tool, result, pythonVersion) {
  return {
    schemaVersion: 1, tool, operation: result.operation, ok: result.ok, code: result.code,
    path: result.path, ownership: result.ownership,
    data: evidence(tool, result, pythonVersion),
    missingPrerequisites: result.missingPrerequisites.filter(name => prerequisiteNames.includes(name)),
    error: result.ok ? null : { message: failureCodes[result.code] },
  };
}

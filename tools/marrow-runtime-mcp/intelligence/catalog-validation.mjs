import { createHash } from 'node:crypto';
import { readFileSync, realpathSync, statSync } from 'node:fs';
import { isAbsolute, resolve } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { z } from 'zod';

const catalogFile = new URL('./catalog/engine.json', import.meta.url);
const defaultRoot = fileURLToPath(new URL('../../../', import.meta.url));
const identifier = z.string().regex(/^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$/);
const sourcePath = z.string().regex(/^(?:(?:src|tests|scripts\/db\/migrations|web\/packages)\/(?:[\w-][\w.-]*\/)*[\w-][\w.-]*\.(?:cs|csproj|sql|ts|tsx)|global\.json|TheSandsOfTime\.slnx)$/);
const reference = z.strictObject({
  path: sourcePath, symbol: z.string().min(1).max(200),
  lines: z.tuple([z.int().positive(), z.int().positive()]), kind: z.enum(['source', 'test']),
});
const words = z.string().min(1);
const sourceRefs = z.array(reference).min(1).max(12);
const entry = z.strictObject({
  id: identifier, category: identifier, summary: words, sources: sourceRefs,
  classification: z.enum(['implemented', 'demonstrated_by_existing_domain', 'test_defined',
    'recommended_pattern', 'requires_new_adapter', 'requires_new_service_boundary', 'unsupported', 'unverified']),
});
const documented = entry.extend({ contracts: z.array(identifier).min(1), tests: z.array(reference) });
const catalogSchema = z.strictObject({
  metadata: z.strictObject({
    schemaVersion: z.literal(1), catalogVersion: z.string().regex(/^\d+\.\d+\.\d+$/),
    engine: z.strictObject({
      timelineApi: z.literal(1), framework: words, sdk: words, rollForward: words,
      head: z.string().regex(/^[a-f0-9]{40}$/), tree: z.string().regex(/^[a-f0-9]{40}$/),
    }),
    evidencePolicy: words,
  }),
  capabilities: z.array(documented.extend({ domains: z.array(identifier), preconditions: words, limitations: words })).min(1),
  contracts: z.array(entry.extend({
    namespace: words, project: identifier, visibility: z.enum(['public', 'internal']),
    declaration: words, tests: z.array(reference).optional(),
  })).min(1),
  adapters: z.array(documented.extend({
    state: words, coordinate: words, transition: words, branching: words, authority: words, limitations: words,
  })).min(2),
  invariants: z.array(documented.extend({
    preconditions: words, generatedDimensions: words, expected: words,
    verification: z.strictObject({ project: words, procedure: words }),
  })).min(1),
  patterns: z.array(entry.extend({
    capabilities: z.array(identifier).min(1), invariants: z.array(identifier).min(1), requiredWork: words, limitations: words,
  })).min(6),
  projects: z.array(z.strictObject({
    id: identifier, path: sourcePath, framework: words, assembly: words,
    layer: z.enum(['core', 'infrastructure', 'domain', 'host']), references: z.array(identifier),
    packages: z.record(words, words), frameworkReferences: z.array(words), sources: sourceRefs,
  })).min(3),
  sourceHashes: z.record(sourcePath, z.string().regex(/^[a-f0-9]{64}$/)),
});

export function loadCatalog() {
  return JSON.parse(readFileSync(catalogFile, 'utf8'));
}

function readEvidence(root, file) {
  const absolute = resolve(root, file);
  if (realpathSync(absolute) !== absolute) throw new Error();
  const stat = statSync(absolute);
  if (!stat.isFile() || stat.size > 2_000_000) throw new Error();
  return readFileSync(absolute);
}

function projectFacts(raw, project) {
  // The reviewed projects use literal Include/Version attributes. Anything more complex requires catalog review.
  const xml = raw.replace(/<!--[\s\S]*?-->/g, '');
  const matches = (tag) => [...xml.matchAll(new RegExp(`<${tag}\\s+Include="([^"]+)"[^>]*>`, 'g'))];
  const directPaths = matches('ProjectReference').map(([, path]) => path.replaceAll('\\', '/'));
  if (directPaths.some(path => !/^\.\.\/[\w.]+\/[\w.]+\.csproj$/.test(path)) ||
      directPaths.length !== (xml.match(/<ProjectReference\b/g) ?? []).length) throw new Error();
  const references = directPaths.map(path => {
    const [, folder, file] = path.split('/');
    if (file !== `${folder}.csproj`) throw new Error();
    return folder;
  });
  const packages = Object.fromEntries(matches('PackageReference').map(([tag, name]) => [name, tag.match(/\bVersion="([^"]+)"/)?.[1]]));
  return {
    references, packages, frameworkReferences: matches('FrameworkReference').map(([, name]) => name),
    framework: xml.match(/<TargetFramework>([^<]+)<\/TargetFramework>/)?.[1],
    assembly: xml.match(/<AssemblyName>([^<]+)<\/AssemblyName>/)?.[1] ?? project,
  };
}

export function declarationSlice(lines) {
  return lines.filter(line => !line.trimStart().startsWith('///')).join('\n');
}

export function validateCatalog(input, root = process.env.MARROW_ENGINE_ROOT ?? defaultRoot) {
  const parsed = catalogSchema.safeParse(input);
  if (!parsed.success) return { code: 'CATALOG_INVALID', issues: ['Catalog schema failed validation.'] };

  const catalog = parsed.data;
  const groups = [catalog.capabilities, catalog.contracts, catalog.adapters, catalog.invariants, catalog.patterns, catalog.projects];
  const issues = [];
  const ids = new Set();
  const projectIds = new Set(catalog.projects.map(({ id }) => id));
  const contractIds = new Set(catalog.contracts.map(({ id }) => id));
  const invariantIds = new Set(catalog.invariants.map(({ id }) => id));
  const supportedCaps = new Set(catalog.capabilities.filter(c => c.classification === 'implemented').map(c => c.id));
  const domainIds = new Set(catalog.adapters.map(({ id }) => id));
  for (const item of groups.flat()) {
    if (ids.has(item.id)) issues.push(`Duplicate ID: ${item.id}.`);
    ids.add(item.id);
    for (const [values, known] of [[item.contracts, contractIds], [item.invariants, invariantIds],
      [item.capabilities, supportedCaps], [item.references, projectIds], [item.domains, domainIds],
      [item.project ? [item.project] : [], projectIds]]) {
      for (const id of values ?? []) if (!known.has(id)) issues.push(`Unresolved reference: ${item.id} -> ${id}.`);
    }
    if (item.tests?.some(source => source.kind !== 'test')) issues.push(`Invalid test evidence: ${item.id}.`);
    for (const source of [...item.sources, ...(item.tests ?? [])]) {
      if (!Object.hasOwn(catalog.sourceHashes, source.path) || source.lines[1] < source.lines[0] ||
          (source.kind === 'test' && !source.path.startsWith('tests/'))) issues.push(`Invalid evidence: ${item.id} / ${source.path}.`);
    }
  }
  if (issues.length) return { code: 'CATALOG_INVALID', issues: issues.slice(0, 12) };

  try {
    if (!isAbsolute(root)) throw new Error();
    root = realpathSync(root);
    readEvidence(root, 'global.json');
    readEvidence(root, 'TheSandsOfTime.slnx');
    readEvidence(root, 'src/Marrow.Timeline/Marrow.Timeline.csproj');
  } catch {
    return { code: 'ENGINE_ROOT_MISSING', issues: ['Provide an absolute MARROW_ENGINE_ROOT containing the reviewed engine tree, solution and global.json.'] };
  }

  const reviewed = new Map();
  for (const [path, fingerprint] of Object.entries(catalog.sourceHashes)) {
    try {
      const bytes = readEvidence(root, path);
      reviewed.set(path, bytes.toString('utf8'));
      if (createHash('sha256').update(bytes).digest('hex') !== fingerprint) issues.push(`Changed evidence: ${path}.`);
    } catch {
      issues.push(`Missing or inaccessible evidence: ${path}.`);
    }
  }
  const linesFor = ({ path, lines: [start, end] }) => reviewed.get(path)?.split(/\r?\n/).slice(start - 1, end) ?? [];
  for (const item of groups.flat()) {
    for (const source of [...item.sources, ...(item.tests ?? [])]) {
      const lines = linesFor(source);
      if (lines.length !== source.lines[1] - source.lines[0] + 1 || !lines.some(line => line.includes(source.symbol))) {
        issues.push(`Missing anchor: ${item.id} / ${source.path}.`);
      }
    }
    if (item.declaration && declarationSlice(linesFor(item.sources[0])) !== item.declaration) {
      issues.push(`Changed declaration: ${item.id}.`);
    }
  }
  for (const { id, path, references, packages, frameworkReferences, framework, assembly } of catalog.projects) {
    try {
      const expected = { references, packages, frameworkReferences, framework, assembly };
      if (path !== `src/${id}/${id}.csproj` || JSON.stringify(projectFacts(reviewed.get(path), id)) !== JSON.stringify(expected)) throw new Error();
    } catch {
      issues.push(`Changed project facts: ${id}.`);
    }
  }
  try {
    const { sdk } = JSON.parse(reviewed.get('global.json'));
    if (sdk.version !== catalog.metadata.engine.sdk || sdk.rollForward !== catalog.metadata.engine.rollForward ||
        catalog.projects.some(project => project.framework !== catalog.metadata.engine.framework)) throw new Error();
  } catch {
    issues.push('Changed engine SDK or framework.');
  }
  return issues.length ? { code: 'STALE_CATALOG', issues: [...new Set(issues)].slice(0, 12) } : { code: 'OK', issues: [], catalog };
}

if (process.argv[1] && import.meta.url === pathToFileURL(resolve(process.argv[1])).href) {
  let status;
  try {
    const { code, issues, catalog } = validateCatalog(loadCatalog());
    status = { code, issues, reviewedFiles: Object.keys(catalog?.sourceHashes ?? {}).length };
  } catch {
    status = { code: 'CATALOG_INVALID', issues: ['Unable to read bundled catalog.'] };
  }
  console.log(JSON.stringify(status));
  process.exitCode = status.code === 'OK' ? 0 : 1;
}

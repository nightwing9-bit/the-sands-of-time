import { mkdtempSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join } from 'node:path';
import { missingPackages, toolkitRequire } from './dependencies.mjs';

const mode = process.argv[2];
const preparation = 'Run npm --prefix tools/marrow-runtime-mcp run prepare-local from the checkout root.';
if (Number(process.versions.node.split('.')[0]) < 20) {
  console.error('The Marrow MCP toolkit requires Node.js 20 or newer.');
  process.exit(1);
}
const missing = missingPackages();
if (missing.length) {
  console.error(`Marrow MCP packages are missing or mismatched: ${missing.join(', ')}. ${preparation}`);
  process.exit(1);
}
if (mode === 'runtime') {
  try {
    await (await import('./server.mjs')).start();
  } catch {
    console.error(`Runtime MCP could not initialize. Check the Stage 02 contract and toolkit dependencies. ${preparation}`);
    process.exitCode = 1;
  }
} else if (mode === 'intelligence') {
  try {
    await (await import('./intelligence/server.mjs')).start();
  } catch {
    console.error(`Intelligence MCP could not initialize. ${preparation}`);
    process.exitCode = 1;
  }
} else if (mode === 'workflow-playwright') {
  try {
    await (await import('./workflow-playwright.mjs')).start();
  } catch {
    console.error(`Workflow Playwright MCP could not initialize. ${preparation}`);
    process.exitCode = 1;
  }
} else if (mode === 'playwright') {
  const { localUrl } = await import('./inputs.mjs');
  const { selectBrowser } = await import('./browser.mjs');
  const target = localUrl.safeParse(process.env.MARROW_GHOSTLAP_URL);
  if (!target.success) {
    console.error('Set MARROW_GHOSTLAP_URL to the authorized Ghost Lap loopback HTTP root with an explicit port, then start a new Kiro session.');
    process.exit(1);
  }
  let browser;
  try {
    browser = selectBrowser();
  } catch (error) {
    console.error(error.message);
    process.exit(1);
  }
  // Keep ambient upstream settings from changing isolation, transport, or browser attachment.
  for (const key of Object.keys(process.env)) {
    if (key.toUpperCase().startsWith('PLAYWRIGHT_MCP_')) delete process.env[key];
  }
  process.env.PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD = '1';
  try {
    const manifest = toolkitRequire.resolve('@playwright/mcp/package.json');
    const cli = join(dirname(manifest), toolkitRequire(manifest).bin['playwright-mcp']);
    const output = mkdtempSync(join(tmpdir(), 'marrow-playwright-mcp-'));
    process.once('exit', () => rmSync(output, { recursive: true, force: true }));
    process.argv = [process.execPath, cli, '--headless', '--isolated', '--browser', 'chrome',
      '--executable-path', browser, '--allowed-origins', new URL(target.data).origin,
      '--block-service-workers', '--no-webmcp', '--ignore-roots', '--image-responses', 'omit', '--output-dir', output];
    // Run the pinned Microsoft CLI in this stdio process so session shutdown reaches it directly.
    toolkitRequire(cli);
  } catch {
    console.error(`Playwright MCP could not initialize. Check the toolkit dependencies and temporary directory. ${preparation}`);
    process.exitCode = 1;
  }
} else {
  console.error('Select the runtime, intelligence, playwright or workflow-playwright MCP entry.');
  process.exitCode = 1;
}

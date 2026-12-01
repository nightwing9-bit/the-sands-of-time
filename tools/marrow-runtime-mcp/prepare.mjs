import { spawnSync } from 'node:child_process';
import { missingPackages } from './dependencies.mjs';

if (Number(process.versions.node.split('.')[0]) < 20) {
  console.error('The Marrow MCP toolkit requires Node.js 20 or newer.');
  process.exit(1);
}
const missing = missingPackages();
if (missing.length === 0) {
  console.log('The pinned Marrow MCP packages are present.');
} else {
  const npm = process.env.npm_execpath;
  if (!npm) {
    console.error('Run npm --prefix tools/marrow-runtime-mcp run prepare-local from the checkout root.');
    process.exit(1);
  }
  console.log(`Preparing the pinned Marrow MCP packages (missing or mismatched: ${missing.join(', ')}).`);
  const result = spawnSync(process.execPath, [npm, 'ci', '--ignore-scripts', '--no-audit', '--no-fund'], {
    cwd: new URL('./', import.meta.url), stdio: 'inherit',
    env: { ...process.env, PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD: '1' },
  });
  process.exitCode = result.status ?? 1;
}

import { createRequire } from 'node:module';
import { readFileSync } from 'node:fs';

export const toolkitRequire = createRequire(import.meta.url);
const { dependencies } = toolkitRequire('./package.json');

export function missingPackages() {
  return Object.entries(dependencies).flatMap(([name, version]) => {
    try {
      const installed = JSON.parse(readFileSync(new URL(`./node_modules/${name}/package.json`, import.meta.url)));
      return installed.version === version ? [] : [`${name}@${version}`];
    } catch {
      return [`${name}@${version}`];
    }
  });
}

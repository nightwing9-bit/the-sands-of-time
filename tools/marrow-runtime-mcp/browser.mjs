import { accessSync, constants, statSync } from 'node:fs';
import { delimiter, isAbsolute, join } from 'node:path';
import { toolkitRequire } from './dependencies.mjs';

function executable(path) {
  try {
    accessSync(path, constants.X_OK);
    return statSync(path).isFile();
  } catch {
    return false;
  }
}

export function selectBrowser(playwright = toolkitRequire('playwright')) {
  const override = process.env.MARROW_BROWSER_EXECUTABLE;
  if (override) {
    if (isAbsolute(override) && executable(override)) return override;
    throw new Error('MARROW_BROWSER_EXECUTABLE must be an absolute path to an installed executable.');
  }
  const managed = playwright.chromium.executablePath();
  const candidates = [managed];
  if (process.platform === 'darwin') {
    candidates.push('/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
      '/Applications/Chromium.app/Contents/MacOS/Chromium',
      '/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge');
  } else if (process.platform === 'win32') {
    for (const base of [process.env.PROGRAMFILES, process.env['PROGRAMFILES(X86)'], process.env.LOCALAPPDATA].filter(Boolean)) {
      candidates.push(join(base, 'Google', 'Chrome', 'Application', 'chrome.exe'),
        join(base, 'Microsoft', 'Edge', 'Application', 'msedge.exe'),
        join(base, 'Chromium', 'Application', 'chrome.exe'));
    }
  } else {
    for (const dir of (process.env.PATH ?? '').split(delimiter).filter(isAbsolute)) {
      for (const name of ['google-chrome', 'google-chrome-stable', 'chromium', 'chromium-browser', 'microsoft-edge']) {
        candidates.push(join(dir, name));
      }
    }
  }
  const browser = candidates.find(executable);
  if (!browser) throw new Error('An existing compatible Chromium, Chrome or Edge executable is required. Set MARROW_BROWSER_EXECUTABLE if installed at a custom path.');
  return browser;
}

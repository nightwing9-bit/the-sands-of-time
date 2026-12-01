import { setTimeout as delay } from 'node:timers/promises';
import { existsSync } from 'node:fs';
import { selectBrowser } from '../../tools/marrow-runtime-mcp/browser.mjs';
import { createRequire } from 'node:module';
import { resolve } from 'node:path';

const require = createRequire(import.meta.url);
const [url, permission, mode] = process.argv.slice(2);
const result = { ok: false, step: 'arguments' };
const historyPath = '/api/ghostlap/solo/originals';
let browser;
const check = (condition) => { if (!condition) throw new Error('verification failed'); };

async function waitFor(read, ms = 15000) {
  const end = Date.now() + ms;
  do {
    const value = read();
    if (value) return value;
    await delay(60);
  } while (Date.now() < end);
  throw new Error('verification timed out');
}

// Read only the needed fields from the actual SignalR JSON frames. The app owns the connection.
function observe(page, path) {
  const wire = { handshake: false, open: false, lobby: false, frames: [] };
  page.on('websocket', socket => {
    if (new URL(socket.url()).pathname !== path) return;
    wire.open = true;
    socket.on('close', () => { wire.open = false; });
    socket.on('framereceived', ({ payload }) => {
      for (const part of payload.toString().split('\u001e').filter(Boolean)) {
        let message;
        try { message = JSON.parse(part); } catch { continue; }
        if (Object.keys(message).length === 0) wire.handshake = true;
        // Transport receives a successful CreateRoom result before showing the lobby.
        if (message.type === 3 && message.result?.ok === true) wire.lobby = true;
        if (message.target === 'RunEnded') wire.endReason = message.arguments?.[0]?.reason;
        if (message.target === 'Frame') {
          const { tick, xFixed, yFixed, ackedInputSeq } = message.arguments[0];
          wire.frames.push({ tick, xFixed, yFixed, ack: ackedInputSeq ?? -1 });
          if (wire.frames.length > 180) wire.frames.shift();
        }
      }
    });
  });
  return wire;
}

async function move(page, wire, key, axis, direction) {
  const before = wire.frames.at(-1);
  await page.keyboard.down(key);
  let moved;
  try {
    moved = await waitFor(() => {
      const frame = wire.frames.at(-1);
      return frame.tick > before.tick && frame.ack > before.ack
        && direction * (frame[axis] - before[axis]) >= 1024 && frame;
    }, 2500);
  } finally {
    await page.keyboard.up(key);
  }
  const afterRelease = await waitFor(() => wire.frames.at(-1).tick >= moved.tick + 18 && wire.frames.at(-1));
  const later = await waitFor(() => wire.frames.at(-1).tick >= afterRelease.tick + 10 && wire.frames.at(-1));
  check(afterRelease.ack > moved.ack && later.xFixed === afterRelease.xFixed && later.yFixed === afterRelease.yFixed && wire.open);
  return { key, before, moved, afterRelease, stationaryAtTick: later.tick };
}

try {
  const local = new URL(url);
  check(/^http:\/\/(localhost|127\.0\.0\.1):[1-9]\d*\/$/.test(url));
  check(permission === '--allow-test-guest' && ['smoke', 'history'].includes(mode));
  result.step = 'browser';
  const toolkitRequire = createRequire(new URL('../../tools/marrow-runtime-mcp/package.json', import.meta.url));
  let modulePath;
  if (process.env.MARROW_PLAYWRIGHT_MODULE) {
    modulePath = resolve(process.env.MARROW_PLAYWRIGHT_MODULE);
  } else {
    try {
      modulePath = require.resolve('playwright');
    } catch (error) {
      if (error.code !== 'MODULE_NOT_FOUND') throw error;
      modulePath = toolkitRequire.resolve('playwright');
    }
  }
  const playwright = require(modulePath);
  const channel = process.env.MARROW_BROWSER_CHANNEL;
  const installed = process.env.MARROW_BROWSER_EXECUTABLE || !existsSync(playwright.chromium.executablePath());
  browser = await playwright.chromium.launch({
    ...(channel ? { channel } : installed ? { executablePath: selectBrowser(playwright) } : {}),
    args: ['--host-resolver-rules=MAP localhost 127.0.0.1'],
  });
  const context = await browser.newContext({ serviceWorkers: 'block' });
  const page = await context.newPage();
  page.setDefaultTimeout(15000);
  const solo = observe(page, '/hubs/ghostlap-solo');
  const multiplayer = observe(page, '/hubs/ghostlap');

  result.step = 'production_menu';
  const navigation = await page.goto(url, { timeout: 20000 });
  check(navigation?.ok() && page.url() === url);
  await page.getByTestId('home-screen').waitFor();
  check(await page.evaluate(() => window.isSecureContext));
  result.mainMenu = true;

  result.step = 'guest_and_library';
  const start = await page.evaluate(async () => {
    const r = await fetch('/auth/guest/start', { method: 'POST', redirect: 'error' });
    if (!r.ok) return null;
    const { subject, resumed } = await r.json();
    return { subject, resumed };
  });
  check(start?.resumed === false);
  result.testGuestCreated = true;
  const authenticated = await page.evaluate(async path => {
    const me = await fetch('/auth/guest/me', { redirect: 'error' });
    const records = await fetch(path, { redirect: 'error' });
    return {
      subject: me.ok ? (await me.json()).subject : null,
      empty: records.ok && (await records.json()).length === 0,
      csrf: document.cookie.split('; ').some(cookie => cookie.startsWith('__Host-sands_csrf_guest=')),
    };
  }, historyPath);
  check(authenticated.subject === start.subject && authenticated.empty && authenticated.csrf);
  result.guest = { fresh: true, me: true, csrfCookie: true, ownLibraryInitiallyEmpty: true };

  result.step = 'multiplayer_lobby';
  await page.getByTestId('menu-multiplayer').click();
  await page.getByTestId('mp-submit').click();
  await page.getByTestId('mp-lobby').waitFor();
  check(multiplayer.open && multiplayer.handshake && multiplayer.lobby);
  result.multiplayer = { websocket: true, signalRHandshake: true, authoritativeLobbyCreated: true };
  const home = await page.goto(url, { timeout: 20000 });
  check(home?.ok() && page.url() === url);

  result.step = 'solo_frames';
  await page.getByTestId('menu-solo').click();
  await page.getByTestId('solo-begin').click();
  await waitFor(() => solo.frames.at(-1)?.tick > 2);
  result.testRunStarted = true;
  check(solo.open && solo.handshake);
  await page.locator('[data-testid=hud-connection][data-state=live]').waitFor();
  result.solo = { websocket: true, signalRHandshake: true, recorder: true };
  result.step = 'authoritative_movement';
  result.solo.arrow = await move(page, solo, 'ArrowRight', 'xFixed', 1);
  result.solo.wasd = await move(page, solo, 's', 'yFixed', 1);
  result.step = 'history';
  if (mode === 'history') {
    result.step = 'history_save';
    const saved = page.locator('[data-testid=solo-finish][data-save=saved]');
    if (await page.getByTestId('solo-show-finish').isVisible()) await page.getByTestId('solo-show-finish').click();
    try {
      await saved.waitFor({ timeout: 135000 });
    } catch {
      const state = await page.getByTestId('solo-finish').getAttribute('data-save', { timeout: 1500 }).catch(() => null);
      result.saveProgress = {
        state: ['saving', 'pending', 'failed', 'interrupted'].includes(state) ? state : null,
        tick: solo.frames.at(-1)?.tick ?? null,
        final: solo.endReason === 'final',
        socketOpen: solo.open,
      };
      check(false);
    }
    result.testOriginalSaved = true;
    result.step = 'history_reopen';
    await page.reload({ timeout: 20000 });
    const movement = result.solo.arrow.moved;
    const proof = await page.evaluate(async ({ path, movement }) => {
      const read = async (route, step) => {
        const response = await fetch(route, { redirect: 'error' });
        if (!response.ok) throw new Error(step + ':' + response.status);
        return response.json();
      };
      const originals = await read(path, 'library');
      if (originals.length !== 1 || !/^[0-9a-f-]{36}$/.test(originals[0].id)) return null;
      const original = await read(path + '/' + originals[0].id, 'original');
      const inspected = await read(path + '/' + original.id + '/inspect/' + movement.tick + '?v=solo-history%2F1', 'inspect');
      const frame = inspected.frame;
      return {
        originalId: original.id, finalTick: original.finalTick, score: original.score,
        recordedTick: frame.tick, xFixed: frame.xFixed, yFixed: frame.yFixed,
        sourceMatched: inspected.source.originalId === original.id &&
          inspected.source.finalStateHash === original.finalStateHash && inspected.contractVersion === 'solo-history/1',
      };
    }, { path: historyPath, movement }).catch(error => {
      const detail = error.message.match(/\b(library|original|inspect):([1-5][0-9][0-9])\b/);
      if (detail) result.historyRequest = { route: detail[1], status: Number(detail[2]) };
      return null;
    });
    result.history = proof;
    check(proof?.sourceMatched && proof.finalTick === 2700 && Number.isInteger(proof.score)
      && proof.recordedTick === movement.tick && proof.xFixed === movement.xFixed && proof.yFixed === movement.yFixed);
    result.step = 'history_replay_ui';
    const replay = new URL(url);
    replay.search = new URLSearchParams({ screen: 'replay', replay: 'original', id: proof.originalId });
    check((await page.goto(replay.href, { timeout: 20000 }))?.ok());
    await page.getByTestId('replay-score').waitFor();
    await page.locator('[data-testid=history-dock][data-locked="0"]').waitFor();
    result.step = 'history_seek_ui';
    await page.getByTestId('dock-rail').press('End');
    await page.locator('[data-testid=replay-score][data-tick="2700"]').waitFor();
    result.history = { ...proof, browserReplaySeekTick: 2700 };
  } else {
    await page.getByRole('button', { name: 'Leave', exact: true }).click();
    await page.getByTestId('solo-leave-confirm').click();
    result.history = { completed: false, mode: 'smoke' };
  }

  result.step = 'csrf_signout';
  check(await page.evaluate(async () => {
    const token = document.cookie.split('; ').find(value => value.startsWith('__Host-sands_csrf_guest='))?.split('=')[1];
    if (!token) return false;
    const r = await fetch('/auth/guest/signout', {
      method: 'POST', headers: { 'X-CSRF-Token': decodeURIComponent(token) }, redirect: 'error',
    });
    return r.status === 204 && (await fetch('/auth/guest/me', { redirect: 'error' })).status === 401;
  }));
  result.guest.csrfProtectedSignout = true;
  result.step = 'complete';
  result.ok = true;
} catch {
  process.exitCode = 1;
} finally {
  if (browser) await browser.close().catch(() => {});
  console.log(JSON.stringify(result));
}

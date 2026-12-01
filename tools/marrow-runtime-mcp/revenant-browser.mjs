import { setTimeout as delay } from 'node:timers/promises';

export function preparedUrl(value) {
  const parsed = new URL(value);
  if (!/^http:\/\/127\.0\.0\.1:[1-9][0-9]{3,4}\/\?view=r8&demo=1$/.test(value)
      || Number(parsed.port) < 1024) throw new Error('Invalid bound prepared Revenant URL.');
  return value;
}

// The only arguments come from this recipe and the bound launch state. Raw
// snapshots and network details stay inside the isolated browser connection.
export async function verifyRevenant(client, url) {
  let stage = 'navigation';
  const calls = {};
  async function call(name, args = {}) {
    calls[name] = (calls[name] ?? 0) + 1;
    const result = await client.callTool({ name, arguments: args });
    if (result.isError) throw new Error('The official browser tool failed.');
    return (result.content ?? []).filter(part => part.type === 'text').map(part => part.text).join('\n');
  }

  async function snapshot(predicate) {
    for (let attempt = 0; attempt < 10; attempt += 1) {
      const page = await call('browser_snapshot');
      if (predicate(page)) return page;
      await delay(200);
    }
    throw new Error('Expected prepared UI content was absent.');
  }

  async function click(role, label) {
    const pattern = new RegExp(`\\b${role} "${label}[^"\\n]*"[^\\n]*\\[ref=([a-z0-9]+)\\]`, 'i');
    const page = await snapshot(value => pattern.test(value));
    await call('browser_click', { target: pattern.exec(page)[1], element: label });
  }

  try {
    await call('browser_navigate', { url: preparedUrl(url) });
    stage = 'prepared sign-in';
    await snapshot(page => page.includes('No MFA code is needed for the prepared demo.'));
    await click('button', 'Sign in');
    stage = 'Control Tower';
    await snapshot(page => ['Demo · Prepared Scenario', 'Money is moving across six banks',
      'Circular route detected'].every(marker => page.includes(marker)));
    stage = 'Rewind and 09:00 fork';
    await click('link', 'Rewind');
    await snapshot(page => page.includes('Fork here 09:00') && page.includes('original history'));
    await click('button', 'Fork here 09:00');
    stage = 'policy-v8 comparison';
    await call('browser_click', { target: '[data-testid="r8-test-policy"]', element: 'TEST NEW POLICY' });
    await call('browser_wait_for', { text: 'policy-v8 projects a higher network position.', time: 25 });
    await snapshot(page => ['09:00', 'original vs prepared alternate', 'Net financial effect',
      '+$1,923,487'].every(marker => page.includes(marker)));
    stage = 'Held Queue';
    await click('link', 'Held Queue');
    await snapshot(page => page.includes('HELD PAYMENT QUEUE') && page.includes('synthetic review cases'));
    stage = 'Liquidity Fan';
    await click('link', 'Liquidity Fan');
    await snapshot(page => page.includes('LIQUIDITY · PREPARED SCENARIO') && page.includes('prepared forecast'));
    stage = 'Audit';
    await click('link', 'Audit');
    await snapshot(page => page.includes('s-0007 · v7 → v8') && page.includes('prepared audit records'));
    stage = 'static resources and network isolation';
    const network = await call('browser_network_requests', { static: true, all: true });
    const origin = new URL(url).origin;
    const requests = [...network.matchAll(/\[(?:GET|POST|PUT|PATCH|DELETE|HEAD|OPTIONS)\] (http[^\s]+)/g)]
      .map(match => new URL(match[1]));
    if (!['.js', '.css', '.woff2'].every(ext => requests.some(item => item.pathname.endsWith(ext)))
        || requests.some(item => item.origin !== origin || (item.pathname !== '/' && !item.pathname.startsWith('/assets/')))
        || /=> \[(?:[45]\d\d|FAILED)\]/i.test(network)) {
      throw new Error('The isolated browser requested non-static resources or static assets failed.');
    }
    stage = 'close';
    await call('browser_close');
    return { prepared: { preparedMode: true, controlTower: true, scenario: 's-0007', forkUtc: '09:00',
      policy: 'policy-v8', netFinancialEffect: '+$1,923,487', heldQueue: true, liquidityFan: true, audit: true }, calls };
  } catch (error) {
    if (stage !== 'close') await client.callTool({ name: 'browser_close' }).catch(() => {});
    throw new Error(`Prepared Revenant verification stopped at ${stage}. ${error.message}`);
  }
}

import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import vm from 'node:vm';

import * as time from '../webui/js/time-utils.js';

const text = readFileSync(new URL('../webui/js/messages.js', import.meta.url), 'utf8');
const updateHeader = text.slice(
  text.indexOf('function updateProcessGroupHeader('),
  text.indexOf('// manually complete last process group'),
);

function headerTime(start) {
  const value = {}, container = { dataset: {} };
  const metrics = {
    querySelector: selector => selector === '.metric-time' ? container
      : selector === '.metric-time .metric-value' ? value : null,
  };
  const group = {
    dataset: {}, hasAttribute: () => false,
    getAttribute: name => name === 'data-start-timestamp' ? String(start.getTime() / 1000) : null,
    querySelector: selector => selector === '.process-group-header'
      ? { querySelector: name => name === '.group-metrics' ? metrics : null } : null,
    querySelectorAll: () => [],
  };
  const sandbox = vm.createContext({ ...time });
  vm.runInContext(updateHeader, sandbox);
  sandbox.updateProcessGroupHeader(group);
  return { shown: value.textContent, tooltip: container.title };
}

for (const [timezone, timeFormat] of [['America/Los_Angeles', '12h'], ['Asia/Tokyo', '24h']]) {
  test(`a step from an earlier day shows its date in ${timezone}, today's shows the time only`, () => {
    time.setConfiguredTimezone(timezone);
    time.setConfiguredTimeFormat(timeFormat);
    const now = new Date();
    const today = headerTime(now);
    const earlier = headerTime(new Date(now.getTime() - 48 * 3600 * 1000));

    assert.match(today.shown, timeFormat === '12h' ? /^\d{1,2}:\d{2}\s?[AP]M$/ : /^\d{2}:\d{2}$/);
    assert.equal(today.tooltip, time.formatDateTime(now.toISOString(), 'short'));
    assert.equal(earlier.shown, earlier.tooltip);
    assert.notEqual(earlier.shown, today.tooltip);
    assert.match(earlier.shown, /\d{1,4}[\/.-]\d{1,2}[\/.-]\d{1,4}/);
  });
}

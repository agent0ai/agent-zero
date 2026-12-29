import assert from 'node:assert/strict';
import test from 'node:test';

import { formatDateTime } from '../webui/js/time-utils.js';

const instant = '2026-01-01T01:02:03Z';

for (const timeFormat of ['12h', '24h']) {
  test(`formatDateTime respects date and time presets with a ${timeFormat} clock`, t => {
    const previous = globalThis.runtimeInfo;
    t.after(() => {
      if (previous === undefined) delete globalThis.runtimeInfo;
      else globalThis.runtimeInfo = previous;
    });

    // The configured date is still the previous day at this instant.
    const timeZone = 'Etc/GMT+5';
    globalThis.runtimeInfo = { timezone: timeZone, timeFormat };
    const hour12 = timeFormat === '12h';
    const expected = options =>
      new Intl.DateTimeFormat(undefined, { timeZone, ...options }).format(new Date(instant));

    assert.deepEqual(
      ['date', 'time', 'full', 'short'].map(mode => formatDateTime(instant, mode)),
      [
        expected({ dateStyle: 'medium' }),
        expected({ timeStyle: 'medium', hour12 }),
        expected({ dateStyle: 'medium', timeStyle: 'medium', hour12 }),
        expected({ dateStyle: 'short', timeStyle: 'short', hour12 }),
      ]
    );
  });
}

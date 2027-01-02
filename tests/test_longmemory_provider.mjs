import assert from 'node:assert/strict';
import { copyFile, mkdtemp, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { pathToFileURL } from 'node:url';
import test from 'node:test';

import {
  LONG_MEMORY_PROVIDER_ID,
  createLongMemoryProvider,
} from '../plugins/_memory/helpers/longmemory_provider.mjs';

test('LongMemory provider stays off without an explicit opt-in', async (t) => {
  const folder = await mkdtemp(join(tmpdir(), 'longmemory-provider-'));
  const isolated = join(folder, 'longmemory_provider.mjs');
  t.after(() => rm(folder, { recursive: true, force: true }));

  await copyFile(new URL('../plugins/_memory/helpers/longmemory_provider.mjs', import.meta.url), isolated);
  const { createLongMemoryProvider: createIsolated } = await import(pathToFileURL(isolated));

  assert.equal(await createIsolated(), null);
  assert.equal(await createIsolated({ provider: 'native' }), null);
});

test('LongMemory provider ingests, recalls and closes through the installed package', async () => {
  const memory = await createLongMemoryProvider({
    enabled: true,
    tenant_id: 'acme',
    user_id: 'alice',
  });

  assert.equal(memory.provider, LONG_MEMORY_PROVIDER_ID);
  for (const method of ['ingest', 'recall', 'close']) {
    assert.equal(typeof memory[method], 'function');
  }

  await memory.ingest({ user_id: 'alice', text: 'I prefer TypeScript' });
  const result = await memory.recall({ text: 'What language?', mode: 'strict' });
  assert.notEqual(result, undefined);
  await memory.close();
});

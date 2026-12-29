import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import vm from 'node:vm';

function setup() {
  const requests = [];
  const errors = [];
  const source = readFileSync(new URL('../webui/components/chat/attachments/attachmentsStore.js', import.meta.url), 'utf8')
    .replace(/^import .*;$/gm, '').replace('export { store };', '');
  const store = vm.runInNewContext(source + '\nstore', {
    console, File, URL, crypto, createStore: (_name, model) => model,
    fetchWorkDirFileLimits: () => new Promise(resolve => requests.push(bytes => resolve({ max_file_bytes: bytes }))),
    toastFrontendError: message => errors.push(message),
  });
  return { store, requests, errors };
}

test('picker and folder batches share readiness until both have finished', async () => {
  const { store, requests } = setup();
  const selection = { 0: new File(['one'], 'one.txt'), length: 1 };
  const picker = store.handleFiles(selection);
  selection.length = 0;
  let finishFolder;
  const drop = store.handleFiles(new Promise(resolve => { finishFolder = resolve; }));
  const ready = store.pendingFiles.ready;
  await new Promise(setImmediate);
  requests.shift()(8);
  await picker;
  assert.equal(store.pendingFiles.ready, ready);
  finishFolder([new File(['two'], 'two.txt')]);
  await new Promise(setImmediate);
  requests.shift()(8);
  assert.equal(await ready, true);
  await drop;
  assert.deepEqual(Array.from(store.getAttachmentsForSending(), item => item.name), ['one.txt', 'two.txt']);
  assert.equal(store.pendingFiles, null);
});

test('reset releases a pending send immediately and a late result cannot attach to the new draft', async () => {
  const { store, requests, errors } = setup();
  const old = store.handleFiles([new File(['old'], 'old.txt'), new File(['oversized'], 'large.txt')]);
  const oldReady = store.pendingFiles.ready;
  await new Promise(setImmediate);
  store.clearAttachments();
  assert.equal(await oldReady, false);
  const current = store.handleFiles([new File(['new'], 'new.txt')]);
  await new Promise(setImmediate);
  requests[1](8);
  await current;
  requests[0](8);
  await old;
  assert.deepEqual(Array.from(store.attachments, item => item.name), ['new.txt']);
  assert.deepEqual(errors, []);
});

test('pasted images respect the file limit, including equality', async () => {
  const { store, requests, errors } = setup();
  const blob = new Blob(['png'], { type: 'image/png' });
  for (const limit of [2, 3]) {
    const added = store.handleClipboardImage(blob);
    await new Promise(setImmediate);
    requests.shift()(limit);
    await added;
  }
  assert.equal(errors.length, 1);
  assert.equal(store.attachments.length, 1);
  assert.equal(store.attachments[0].type, 'image');
  const preview = store.attachments[0].url;
  assert.equal(await (await fetch(preview)).text(), 'png');
  const supplied = URL.createObjectURL(blob);
  store.addAttachment({ file: blob, type: 'image', name: 'annotation.png', url: supplied });
  store.clearAttachments();
  await assert.rejects(fetch(preview));
  assert.equal(await (await fetch(supplied)).text(), 'png');
  URL.revokeObjectURL(supplied);
});

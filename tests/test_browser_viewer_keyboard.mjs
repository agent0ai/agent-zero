import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import vm from 'node:vm';

const source = readFileSync(new URL('../plugins/_browser/webui/clipboard.js', import.meta.url), 'utf8')
  .replace(/^import .*;$/m, '').replace('export function', 'function');

for (const apple of [false, true]) {
  const modifier = apple ? 'Meta' : 'Control';
  test(`${modifier} chords on a non-Latin layout preserve clipboard gestures and held keys`, () => {
    const screen = new EventTarget();
    const keys = [];
    let writes = 0;
    const rfb = Object.assign(new EventTarget(), { sendKey: (...key) => keys.push(key) });
    const disconnect = vm.runInNewContext(source + '\nconnectClipboard(screen, rfb)', {
      screen, rfb, window: new EventTarget(), HTMLCanvasElement: EventTarget, AbortController,
      isMac: () => apple, isIOS: () => false, setTimeout, clearTimeout,
      ClipboardItem: class {}, navigator: { clipboard: { write: async () => { writes++; } } },
    });
    const keydown = (code, key, extra = {}) => screen.dispatchEvent(Object.assign(
      new Event('keydown', { cancelable: true }), { code, key, [apple ? 'metaKey' : 'ctrlKey']: true, ...extra },
    ));
    try {
      const held = modifier + 'Left';
      keydown(held, modifier);
      for (const [code, key] of [['KeyC', 'с'], ['KeyX', 'ч']]) {
        assert.equal(keydown(code, key), false);
        keydown(code, key, { repeat: true });
      }
      assert.equal(writes, 2);
      assert.equal(keydown('KeyV', 'м'), true, 'the browser must deliver the paste event');
      assert.equal(keydown('KeyA', 'ф'), false);
      assert.deepEqual(keys.at(-1), [apple ? 0xffe9 : 0xffe3, held, true]);
      assert.ok(keys.some(([sym, code]) => sym === 97 && code === 'Unidentified'));
      const count = keys.length;
      assert.equal(keydown('KeyA', 'a'), true);
      assert.equal(keydown('KeyA', 'ф', { altKey: true }), true);
      assert.equal(keys.length, count);
      if (!apple) {
        assert.equal(keydown('KeyA', 'ф', { ctrlKey: false, metaKey: true }), false);
        assert.deepEqual(keys.slice(count), [[97, 'Unidentified']], 'Super stays held on the guest');
      }
    } finally {
      disconnect();
    }
  });
}

import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import { setImmediate as flush } from 'node:timers/promises';
import vm from 'node:vm';

const source = readFileSync(new URL('../setup.js', import.meta.url), 'utf8');

function ui(models_directory) {
  const requests = [], sheets = [], notices = [];
  let prompt;
  const walk = (nodes) => nodes.flatMap((n) => n?.children ? [n, ...walk(n.children)] : []);
  const context = vm.createContext({
    h(tag, attrs, ...children) {
      const node = { tag, attrs, children, hidden: attrs.class?.split(' ').includes('hidden'),
        classList: { toggle() {}, remove(name) { if (name === 'hidden') node.hidden = false; } },
        replaceChildren(...next) { this.children = next; } };
      return node;
    },
    tr: (text) => text,
    fetch: async (url, opts) => {
      assert.equal(url, '/m/settings');
      const change = opts.body ? JSON.parse(opts.body) : null;
      if (change) requests.push(change);
      return { ok: true, json: async () => ({ ok: true, settings: { models_dir: change?.models_dir || 'auto' },
        models_directory: change ? { ...models_directory, path: change.models_dir } : models_directory }) };
    },
    openSheet: (children) => { sheets.push(children); return { close() {} }; },
    openPrompt: (opts) => { prompt = opts; }, toast: (msg) => notices.push(msg),
    Store: { on() {} }, setTimeout() {},
    Models: { list: { launcher: true, models: [] } }, Spec: { v: {} }, loadModels: async () => {},
    engineModelReady: () => false, sharedRow: () => null, dlActive: () => false, fmtGiB: String,
  });

  vm.runInContext(source, context);
  return { setup: vm.runInContext('Setup', context), requests, notices,
    get prompt() { return prompt; }, find: (text) => walk(sheets.at(-1)).find((n) => n.children.includes(text)) };
}

test('first-run shortcut opens just the current model directory and saves a new absolute path', async () => {
  const u = ui({ configurable: true, path: '/old/models' });
  u.setup.openGuide();
  await flush();
  const shortcut = u.find('Model directory');
  assert.equal(shortcut.hidden, false);
  shortcut.attrs.onclick();
  await flush();
  assert.ok(u.find('/old/models'));
  assert.equal(u.find('Tail skip at start'), undefined);
  u.find('Change folder…').attrs.onclick();
  assert.equal(u.prompt.value, '/old/models');
  await u.prompt.onSubmit('/another drive/models');
  assert.deepEqual(u.requests, [{ models_dir: '/another drive/models' }]);
  assert.ok(u.find('/another drive/models'));
  assert.match(u.notices[0], /Stop everything and reopen/);
});

test('the shortcut stays hidden when the server does not allow changing the directory', async () => {
  for (const dir of [undefined, { configurable: false, path: '/fixed' }]) {
    const u = ui(dir);
    const shortcut = u.setup.modelDirectoryShortcut();
    await flush();
    assert.equal(shortcut.hidden, true);
  }
});

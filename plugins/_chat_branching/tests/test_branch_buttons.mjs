import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

const source = await readFile(new URL("../extensions/webui/set_messages_after_loop/inject-branch-buttons.js", import.meta.url), "utf8");
const header = `
const createActionButton = (_icon, _label, action) => action;
const callJsonApi = (...args) => globalThis.__branchApi(...args);
const chatsStore = { selectChat: (id) => globalThis.__events.push(["select", id]) };
`;
const body = header + source.slice(source.indexOf("export default"));
const { default: inject } = await import(`data:text/javascript;base64,${Buffer.from(body).toString("base64")}`);

async function branchAction() {
  let action;
  const bar = { closest: () => null, querySelector: () => null, appendChild: (button) => { action = button; } };
  await inject({ results: [{ args: { no: 4, id: "message" }, result: { element: { querySelectorAll: () => [bar] } } }] });
  return action;
}

test("a successful branch announces both chats and selects the branch", async () => {
  globalThis.__events = [];
  let current = "source";
  globalThis.getContext = () => current;
  globalThis.document = { dispatchEvent: (event) => globalThis.__events.push([event.type, event.detail]) };
  globalThis.__branchApi = async () => { current = "other"; return { ok: true, ctxid: "branch" }; };
  await (await branchAction())();
  assert.deepEqual(globalThis.__events, [
    ["chat-branched", { ctxid: "branch", source_ctxid: "source" }], ["select", "branch"],
  ]);
});

test("a failed branch announces nothing", async () => {
  globalThis.__events = [];
  globalThis.getContext = () => "source";
  globalThis.__branchApi = async () => ({ ok: false, message: "no" });
  await assert.rejects((await branchAction())(), /no/);
  assert.deepEqual(globalThis.__events, []);
});

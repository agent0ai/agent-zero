import { store } from "/plugins/_a0_acp/webui/direct-chat-store.js";

// A chat answered by a coding agent needs no model of Agent Zero's own, so its held message can be sent.
export default async function acpDirectChatReady(check) {
  if (!check.ready) check.ready = await store.answers(check.contextId);
}

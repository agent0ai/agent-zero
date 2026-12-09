import { store as browserStore } from "/plugins/_browser/webui/browser-store.js";
import { attachChromeToChat, hasSharedChromeTab } from "/plugins/_browser/webui/chrome-sidebar.js";

export default async function attachChromeForMessage(message) {
  if (!hasSharedChromeTab() || (!message.message && !message.attachments?.length)) return;
  try {
    const contextId = message.context || await browserStore.ensureContextId();
    await attachChromeToChat(contextId);
  } catch (error) {
    console.warn("Could not connect the shared Chrome tab to this chat", error);
  }
}

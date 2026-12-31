import { getContext } from "/index.js";
import { createNamespacedClient } from "/js/websocket.js";

const CONTRACT = "a0.chrome-tab.v1";
const EXTENSION_ORIGINS = new Set([
  "chrome-extension://nhliclifilepdkoolioacpjpijomfplj",
  "chrome-extension://paoagmddepkmonpeboobaijlenlcokpc",
]);
const WS_HANDLER = "plugins/_browser/ws_chrome";
let port;
let shareId;
let attachedContext;
let client;
let socketReady;
let initializationStarted = false;

function sendToPanel(type, data = {}) {
  port?.postMessage({ contract: CONTRACT, type, ...data });
}

function relayOperation({ data }) {
  if (!data || !shareId || data.chrome_share_id !== shareId
      || data.context_id !== attachedContext || getContext() !== attachedContext) return;
  sendToPanel("operation", { operation: data });
}

function getClient() {
  if (!client) {
    client = createNamespacedClient("/ws");
    client.addHandlers([WS_HANDLER]);
    client.onDisconnect(() => { attachedContext = null; });
  }
  socketReady ??= client.on("connector_browser_op", relayOperation).catch((error) => {
    socketReady = null;
    throw error;
  });
  return client;
}

function detach() {
  const socket = client;
  shareId = null;
  attachedContext = null;
  if (socket?.isConnected()) void socket.emit("chrome_browser_detach", {}).catch(() => undefined);
}

async function receivePanelMessage(event) {
  const data = event.data;
  if (data?.contract !== CONTRACT) return;
  if (data.type === "revoke") {
    detach();
  } else if (data.type === "share" && typeof data.shareId === "string") {
    detach();
    shareId = data.shareId;
    if (getContext()) await attachChromeToChat(getContext());
  } else if (data.type === "result") {
    const result = data.result;
    if (!client?.isConnected() || !shareId || !attachedContext
        || result?.chrome_share_id !== shareId || result?.context_id !== attachedContext) return;
    await client.emit("chrome_browser_result", result);
  }
}

export function initializeChromeSidebar() {
  if (initializationStarted || window.parent === window) return;
  const parentOrigin = location.ancestorOrigins?.[0];
  if (!EXTENSION_ORIGINS.has(parentOrigin)) return;
  initializationStarted = true;
  window.addEventListener("message", (event) => {
    if (event.origin !== parentOrigin || event.source !== window.parent
        || event.data?.contract !== CONTRACT || event.data?.type !== "connect"
        || event.ports.length !== 1) return;
    detach();
    port?.close();
    port = event.ports[0];
    port.onmessage = (message) => { void receivePanelMessage(message).catch(() => undefined); };
    sendToPanel("connected");
  });
  window.addEventListener("pagehide", () => {
    detach();
    port?.close();
    port = null;
    void client?.disconnect();
  });
  window.parent.postMessage({ contract: CONTRACT, type: "ready" }, parentOrigin);
}

export function hasSharedChromeTab() {
  return Boolean(port && shareId);
}

export async function attachChromeToChat(contextId) {
  if (!hasSharedChromeTab() || !contextId) return false;
  const share = shareId;
  const socket = getClient();
  await socketReady;
  const response = await socket.request("chrome_browser_attach", {
    context_id: contextId,
    chrome_share_id: share,
  }, { timeoutMs: 5_000 });
  const result = response.results.find((item) => item.ok && item.data?.attached);
  const reason = response.results.find((item) => item.data?.reason || item.error?.error);
  if (shareId !== share) return false;
  attachedContext = result ? contextId : null;
  sendToPanel("status", { attached: Boolean(result), reason: reason?.data?.reason || reason?.error?.error });
  return Boolean(result);
}

import { createStore } from "/js/AlpineStore.js";
import * as api from "/js/api.js";
import { toastFrontendError } from "/components/notifications/notification-store.js";

const endpoint = "plugins/_a0_acp/direct_chat";
// mono logos are drawn in black and inverted on dark themes
const mono = new Set(["opencode", "pi", "copilot", "grok"]);

// plan limits as agents name them
const limits = { five_hour: "5-hour limit", seven_day: "Weekly limit", seven_day_opus: "Weekly Opus limit", seven_day_sonnet: "Weekly Sonnet limit" };

function resets(at) {
  const seconds = Number(at) > 1e12 ? Number(at) / 1000 : Number(at);
  const minutes = Math.round((seconds * 1000 - Date.now()) / 60000);
  if (!seconds || minutes <= 0) return "";
  if (minutes < 60) return `resets in ${minutes}m`;
  return minutes < 2880 ? `resets in ${Math.round(minutes / 60)}h` : `resets in ${Math.round(minutes / 1440)}d`;
}

const model = {
  enabled: false, // direct chat is chosen in the Agent Client Protocol settings; the picker exists only then
  contextId: "",
  agents: [],
  agent: "",
  cwd: "",
  options: [],
  config: {},
  problem: null, // why the agent cannot answer: { label, heading, text, kind, sign_in }
  sign_in: null, // a sign-in in progress: { running, signed, host, how, link, note, error }
  code: "", // the code the user pastes for it
  ask: false, // the agent just asked for something only the user can do: the picker opens its helper
  place: "", // where the chat works: "host" on the connected computer, "here" inside Agent Zero
  begun: false, // the agent has answered here, so the chat stays in its place
  usage: {}, // the plan limits known for the agent: { limit, windows, lent }
  host: false,
  ready: null, // ids of the agents installed where they would run, once known; kept between chats
  loading: false, // asking the agent for its models
  slow: false, // and it takes long, as a first start does

  // whether direct chat is on, and the agents it can hand a chat to
  async load() {
    const data = await api.callJsonApi(endpoint, { action: "agents" }).catch(() => ({}));
    if (!data.enabled) Object.assign(this, { agent: "", options: [], config: {}, problem: null, usage: {}, sign_in: null, code: "", place: "", begun: false });
    Object.assign(this, { enabled: !!data.enabled, agents: data.agents || [] });
  },

  async refresh(contextId) {
    if (!this.enabled) return;
    if (contextId !== this.contextId) Object.assign(this, { agent: "", options: [], config: {}, problem: null, usage: {}, sign_in: null, code: "", place: "", begun: false });
    this.contextId = String(contextId || "");
    if (!this.contextId) return;
    await this.call({ action: "get" }).catch(() => (this.agent = ""));
    if (this.sign_in?.running) void this.followSignIn();
    if (this.agent && !this.options.length && !this.problem) void this.loadOptions();
  },

  // the agent ended its turn: when it stopped for want of a sign-in or a computer, show what to do
  async turnEnded(contextId) {
    await this.refresh(contextId);
    this.ask = ["signin", "away"].includes(this.problem?.kind);
  },

  async set(agent) {
    await this.call({ action: "set", agent, cwd: this.cwd }, true);
    if (this.agent) void this.prepare();
  },

  // learn the agent's models; when it can answer, a message held by the model setup gate can go out
  async prepare() {
    const contextId = this.contextId;
    await this.loadOptions();
    if (contextId !== this.contextId) return;
    this.ask = this.problem?.kind === "signin";
    if (this.agent && !this.ask) document.dispatchEvent(new CustomEvent("model-setup-changed"));
  },

  async signIn(how) {
    this.code = "";
    await this.call({ action: "sign_in", how }, true);
    void this.followSignIn();
  },

  async followSignIn() {
    if (this.following) return;
    this.following = true;
    const contextId = this.contextId;
    while (contextId === this.contextId && this.sign_in?.running) {
      await new Promise((resolve) => setTimeout(resolve, 1500));
      if (contextId === this.contextId) await this.call({ action: "get" }).catch(() => {});
    }
    this.following = false;
    if (contextId === this.contextId && this.sign_in?.signed) {
      await this.call({ action: "sign_in_stop" }).catch(() => {});
      void this.prepare();
    }
  },

  async sendCode() {
    const code = this.code.trim();
    this.code = "";
    if (code) await this.call({ action: "sign_in_code", code }, true);
  },

  stopSignIn() {
    return this.call({ action: "sign_in_stop" }, true);
  },

  // go on in the other place, with the session the agent has there
  async move(host) {
    await this.call({ action: "move", host }, true);
    void this.prepare();
  },

  // whether a coding agent answers that chat
  async answers(contextId) {
    if (!this.enabled) return false;
    const chat = contextId === this.contextId ? this : await api.callJsonApi(endpoint, { action: "get", context_id: contextId }).catch(() => ({}));
    return !!chat.agent && chat.problem?.kind !== "signin";
  },

  // the model or effort the user picks applies from the next message
  async choose(option, value) {
    await this.call({ action: "config", id: option.id, value }, true);
    if (option.category === "model") void this.loadOptions();
  },

  async loadOptions() {
    this.loading = true;
    const wait = setTimeout(() => (this.slow = true), 8000);
    await this.call({ action: "options" }).catch(() => {});
    clearTimeout(wait);
    this.loading = this.slow = false;
  },

  loadReady() {
    return this.call({ action: "ready" }).catch(() => {});
  },

  async call(input, report = false) {
    const contextId = this.contextId;
    try {
      const data = await api.callJsonApi(endpoint, { ...input, context_id: contextId });
      if (contextId === this.contextId) Object.assign(this, data);
    } catch (error) {
      if (!report) throw error;
      void toastFrontendError(error instanceof Error ? error.message : String(error), "Direct chat");
    }
  },

  title(id = this.agent) {
    return this.agents.find((agent) => agent.id === id)?.title || "Agent Zero";
  },

  // the picker lists the agents installed where they run, and the one answering this chat
  get listed() {
    return this.agents.filter((agent) => agent.id === this.agent || this.ready?.includes(agent.id));
  },

  // Usage as lines of { name, left, level, note }: what is left of each plan limit that is known.
  get usageLines() {
    const { windows = [], limit, lent } = this.usage || {};
    // an agent signed in where it runs may use another account than the one connected in Agent Zero
    const whose = lent ? "" : "account connected in Agent Zero";
    const lines = windows
      .filter((window) => Number.isFinite(Number(window.remaining_percent)))
      .map((window) => ({ name: window.title, left: Number(window.remaining_percent), note: [resets(window.reset_at), whose].filter(Boolean).join(" · ") }));
    if (limit?.status === "rejected") lines.push({ name: limits[limit.kind] || "Plan limit", left: 0, note: resets(limit.resets) });
    else if (Number.isFinite(limit?.used)) {
      // a share of the limit, as a fraction or in percent
      lines.push({ name: limits[limit.kind] || "Plan limit", left: 100 - (limit.used <= 1 ? limit.used * 100 : limit.used), note: resets(limit.resets) });
    }
    return lines.map((line) => {
      const left = Math.max(0, Math.min(100, Math.round(line.left)));
      // plenty left reads neutral, then yellow, orange and red as it runs out
      return { ...line, left, level: left > 40 ? "" : left > 20 ? "mid" : left > 10 ? "low" : "out" };
    });
  },

  // none for Agent Zero and for the user's own agents
  logo(id) {
    return id && !id.startsWith("custom-") ? `/plugins/_a0_acp/webui/assets/${id}.svg` : "";
  },

  mono(id) {
    return mono.has(id);
  },

  missing(id) {
    return !!this.ready && !this.ready.includes(id);
  },

  value(option) {
    return this.config[option.id] ?? option.value;
  },

  // agents often repeat the name at the start of a description
  describe(entry) {
    const text = String(entry.description || "");
    return text.startsWith(entry.name) ? text.slice(entry.name.length).replace(/^[\s•·:,-]+/, "") : text;
  },

  label(option) {
    const value = this.value(option);
    return option.values.find((entry) => entry.value === value)?.name || option.name;
  },
};

export const store = createStore("acpChat", model);

void store.load();
// saving the plugin's settings may turn direct chat on or off
window.addEventListener("plugin-config-saved", (event) => event.detail?.pluginName === "_a0_acp" && store.load());

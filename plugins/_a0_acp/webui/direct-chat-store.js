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
  problem: null, // why the agent cannot start here: { label, heading, text }
  usage: {}, // the plan limits known for the agent: { limit, windows, lent }
  host: false,
  ready: null, // ids of the agents installed where they would run, once known; kept between chats
  loading: false, // asking the agent for its models

  // whether direct chat is on, and the agents it can hand a chat to
  async load() {
    const data = await api.callJsonApi(endpoint, { action: "agents" }).catch(() => ({}));
    if (!data.enabled) Object.assign(this, { agent: "", options: [], config: {}, problem: null, usage: {} });
    Object.assign(this, { enabled: !!data.enabled, agents: data.agents || [] });
  },

  async refresh(contextId) {
    if (!this.enabled) return;
    if (contextId !== this.contextId) Object.assign(this, { agent: "", options: [], config: {}, problem: null, usage: {} });
    this.contextId = String(contextId || "");
    if (!this.contextId) return;
    await this.call({ action: "get" }).catch(() => (this.agent = ""));
    if (this.agent && !this.options.length && !this.problem) void this.loadOptions();
  },

  async set(agent) {
    await this.call({ action: "set", agent, cwd: this.cwd }, true);
    // a message held by the model setup gate can go out once an agent answers the chat
    if (this.agent) document.dispatchEvent(new CustomEvent("model-setup-changed"));
    if (this.agent) void this.loadOptions();
  },

  // whether a coding agent answers that chat
  async answers(contextId) {
    if (!this.enabled) return false;
    if (contextId === this.contextId) return !!this.agent;
    return !!(await api.callJsonApi(endpoint, { action: "get", context_id: contextId }).catch(() => ({}))).agent;
  },

  // the model or effort the user picks applies from the next message
  async choose(option, value) {
    await this.call({ action: "config", id: option.id, value }, true);
    if (option.category === "model") void this.loadOptions();
  },

  async loadOptions() {
    this.loading = true;
    await this.call({ action: "options" }).catch(() => {});
    this.loading = false;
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

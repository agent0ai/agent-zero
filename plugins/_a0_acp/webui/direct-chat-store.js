import { createStore } from "/js/AlpineStore.js";
import * as api from "/js/api.js";
import { toastFrontendError } from "/components/notifications/notification-store.js";

const endpoint = "plugins/_a0_acp/direct_chat";
// mono logos are drawn in black and inverted on dark themes
const mono = new Set(["opencode", "pi", "copilot", "grok"]);

const model = {
  enabled: false, // direct chat is chosen in the Agent Client Protocol settings; the picker exists only then
  contextId: "",
  agents: [],
  agent: "",
  cwd: "",
  options: [],
  config: {},
  problem: null, // why the agent cannot start here: { label, heading, text }
  host: false,
  ready: null, // ids of the agents installed where they would run, once known; kept between chats
  loading: false, // asking the agent for its models

  // whether direct chat is on, and the agents it can hand a chat to
  async load() {
    const data = await api.callJsonApi(endpoint, { action: "agents" }).catch(() => ({}));
    if (!data.enabled) Object.assign(this, { agent: "", options: [], config: {}, problem: null });
    Object.assign(this, { enabled: !!data.enabled, agents: data.agents || [] });
  },

  async refresh(contextId) {
    if (!this.enabled) return;
    if (contextId !== this.contextId) Object.assign(this, { agent: "", options: [], config: {}, problem: null });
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

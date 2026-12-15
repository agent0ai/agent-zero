import { createStore } from "/js/AlpineStore.js";
import * as api from "/js/api.js";
import { renderSafeMarkdown } from "/js/safe-markdown.js";
import { store as pluginSettingsStore } from "/components/plugins/plugin-settings-store.js";
import { store as pluginExecuteStore } from "/components/plugins/list/plugin-execute-store.js";
import { store as fileBrowserStore } from "/components/modals/file-browser/file-browser-store.js";
import { store as markdownModalStore } from "/components/modals/markdown/markdown-store.js";
import { callJsExtensions } from "/js/extensions.js";
import {
  store as notificationStore,
  defaultPriority,
} from "/components/notifications/notification-store.js";

const MODAL_PATH = "components/plugins/list/plugin-list.html";

// define the model object holding data and functions
const model = {
  loading: false,
  hasLoaded: false,
  refreshing: false,
  loadRequest: 0,
  loadCount: 0,
  refreshCount: 0,
  pendingToggles: 0,
  loadedTab: "",
  pendingTab: "",
  plugins: [],
  searchQuery: "",
  selectedPlugin: null,
  activeTab: "custom",
  readmeContent: "",
  readmeLoading: false,
  readmeError: "",

  open(tab = "custom") {
    this.selectTab(tab === "pluginHub" ? "pluginHub" : tab === "builtin" ? "builtin" : "custom");
    // The selected tab must not wait for a mount load, so load it here when the modal is already open.
    const loading = window.isModalOpen?.(MODAL_PATH) ? this.loadActiveTab() : null;
    window.openModal?.(MODAL_PATH);
    return loading;
  },

  async loadActiveTab() {
    // A load already in flight for this tab will render it, so do not start another.
    if (this.loadCount > 0 && this.pendingTab === this.activeTab) return;
    // If a tab is already selected (e.g. via open()), use it.
    // Otherwise default to custom -> builtin fallback.
    if (this.activeTab && this.activeTab !== "custom") {
      await this.setTab(this.activeTab);
    } else {
      const loaded = await this.setTab("custom");
      if (loaded && this.plugins.length === 0) {
        await this.setTab("builtin");
      }
    }
  },

  get busy() {
    return this.loading || this.refreshing;
  },

  // single source for the rendered list so the cards and the empty state cannot disagree
  get visiblePlugins() {
    const query = String(this.searchQuery || "").trim().toLowerCase();
    if (!query) return this.plugins || [];
    return (this.plugins || []).filter((plugin) => {
      const name = (plugin.display_name || plugin.name || "").toLowerCase();
      const description = (plugin.description || "").toLowerCase();
      return name.includes(query) || description.includes(query);
    });
  },

  get emptyStateTitle() {
    const query = String(this.searchQuery || "").trim();
    return query ? "No plugins match your search" : "No plugins available";
  },

  get emptyStateText() {
    const query = String(this.searchQuery || "").trim();
    return query
      ? "Try a different search term or clear the search field."
      : "Nothing to show in this view yet.";
  },

  // the shown list survives a custom/builtin switch until the new list lands or the load fails; the hub keeps none
  selectTab(tab) {
    this.activeTab = tab;
    if (this.loadedTab !== tab) {
      this.selectedPlugin = null;
      if (tab === "pluginHub") {
        this.plugins = [];
        this.hasLoaded = false;
        this.loadedTab = "";
      }
    }
    if (this.pendingTab !== tab) {
      // drop the pending response for another tab so the mount loads the selected tab
      this.loadRequest++;
      this.pendingTab = "";
    }
  },

  syncLoading() {
    this.loading = this.loadCount + this.pendingToggles > 0;
  },

  async loadPluginList(filter, tab) {
    const request = ++this.loadRequest;
    this.pendingTab = tab;
    this.loadCount++;
    this.loading = true;
    this.selectedPlugin = null;
    try {
      const response = await api.callJsonApi("plugins_list", { filter });
      // A slower earlier request must not replace the list for the active tab.
      if (request !== this.loadRequest) return false;
      this.plugins = Array.isArray(response.plugins) ? response.plugins : [];
      this.loadedTab = tab;
      this.hasLoaded = true;
      void callJsExtensions("plugins_list_after_load", {
        filter: filter ? { ...filter } : null,
        plugins: this.plugins,
        store: this,
      });
      return true;
    } catch (e) {
      if (request === this.loadRequest) {
        this.plugins = [];
        this.loadedTab = "";
        this.hasLoaded = false;
        showErrorNotification(e, "Failed to load plugins list");
      }
      return false;
    } finally {
      this.loadCount--;
      this.syncLoading();
    }
  },

  async setTab(tab) {
    if (tab === "pluginHub") {
      this.selectTab("pluginHub");
      return false;
    }

    const nextTab = tab === "builtin" ? "builtin" : "custom";
    this.selectTab(nextTab);
    const filter =
      this.activeTab === "builtin"
        ? { builtin: true, custom: false, search: "" }
        : { builtin: false, custom: true, search: "" };
    return await this.loadPluginList(filter, nextTab);
  },

  async refresh() {
    if (this.activeTab === "pluginHub") {
      return;
    }
    this.refreshCount++;
    this.refreshing = true;
    try {
      await this.setTab(this.activeTab);
    } finally {
      this.refreshCount--;
      this.refreshing = this.refreshCount > 0;
    }
  },

  openPlugin(plugin) {
    if (!plugin?.name || !plugin?.has_main_screen) return;
    window.openModal?.(`/plugins/${plugin.name}/webui/main.html`);
  },

  openPluginExecute(plugin) {
    if (!plugin?.name || !plugin?.has_execute_script) return;
    pluginExecuteStore.open(plugin);
  },

  canOpenPluginConfig(plugin) {
    return !!(
      plugin?.has_config_screen ||
      plugin?.per_project_config ||
      plugin?.per_agent_config
    );
  },

  async openPluginConfig(pluginOrName) {
    const pluginName =
      typeof pluginOrName === "string" ? pluginOrName : pluginOrName?.name;
    if (!pluginName) return;

    if (
      typeof pluginOrName === "object" &&
      !this.canOpenPluginConfig(pluginOrName)
    )
      return;

    try {
      if (!pluginSettingsStore?.openConfig) {
        throw new Error("Plugin settings store is unavailable.");
      }
      await pluginSettingsStore.openConfig(pluginName);
    } catch (e) {
      showErrorNotification(e, "Failed to open plugin config");
    }
  },

  isPluginEnabled(plugin) {
    if (plugin?.always_enabled) return true;
    return plugin?.toggle_state === "enabled";
  },

  toggleStatusLabel(plugin) {
    return this.isPluginEnabled(plugin) ? "ON" : "OFF";
  },

  async updateToggle(plugin, enabled) {
    if (!plugin?.name) return;
    if (plugin.always_enabled) return;

    const nextEnabled = !!enabled;
    const previousState = plugin.toggle_state;
    plugin.toggle_state = nextEnabled ? "enabled" : "disabled";

    this.pendingToggles++;
    this.loading = true;
    try {
        const response = await api.callJsonApi("plugins", {
            action: "toggle_plugin",
            plugin_name: plugin.name,
            enabled: nextEnabled,
            project_name: "",
            agent_profile: "",
            clear_overrides: false,
        });
        if (response?.error) throw new Error(response.error);
        await this.refresh();
    } catch (e) {
        plugin.toggle_state = previousState;
        showErrorNotification(e, "Failed to toggle plugin");
    } finally {
        this.pendingToggles--;
        this.syncLoading();
    }
  },

  async openPluginDoc(plugin, doc) {
    try {
      const response = await api.callJsonApi("plugins", {
        action: "get_doc",
        plugin_name: plugin.name,
        doc,
      });
      if (response?.error) throw new Error(response.error);
      if (!markdownModalStore?.open) throw new Error("Markdown modal store unavailable.");
      markdownModalStore.open(response.filename, response.content);
      window.openModal?.("components/modals/markdown/markdown-modal.html");
    } catch (e) {
      showErrorNotification(e, "Failed to open document");
    }
  },

  async loadPluginReadme(plugin) {
    this.readmeLoading = true;
    this.readmeContent = "";
    this.readmeError = "";
    try {
      const response = await api.callJsonApi("plugins", {
        action: "get_doc",
        plugin_name: plugin.name,
        doc: "readme",
      });
      if (response?.error) throw new Error(response.error);
      this.readmeContent = renderSafeMarkdown(response.content || "");
    } catch (e) {
      const error = e instanceof Error ? e : new Error(String(e));
      this.readmeError = error.message || "Failed to load README";
    } finally {
      this.readmeLoading = false;
    }
  },

  openPluginInfo(plugin) {
    if (!plugin) return;
    this.selectedPlugin = plugin;
    this.readmeContent = "";
    this.readmeLoading = false;
    this.readmeError = "";
    if (plugin.has_readme) {
      void this.loadPluginReadme(plugin);
    }
    window.openModal?.("components/plugins/plugin-info.html");
  },

  async openPluginFolder(plugin) {
    if (!plugin?.path) return;
    await fileBrowserStore.open(plugin.path);
  },

  async openPluginHub(plugin) {
    const pluginKey = (plugin?.pluginHub?.key || "").trim();
    if (!pluginKey) return;
    const { store: pluginInstallStore } = await import(
      "/plugins/_plugin_installer/webui/pluginInstallStore.js"
    );
    await pluginInstallStore.openPluginHubDetailByKey(pluginKey);
  },

  async deletePlugin(plugin) {
    if (!plugin?.name) return;

    if (!plugin.is_custom) {
      showErrorNotification(
        new Error("Only custom plugins can be deleted from this modal."),
        "Delete blocked",
      );
      return;
    }

    try {
      const response = await api.callJsonApi("plugins", {
        action: "delete_plugin",
        plugin_name: plugin.name,
      });
      if (response?.error) {
        throw new Error(response.error);
      }
      if (window.toastFrontendSuccess) {
        window.toastFrontendSuccess("Plugin deleted", "Plugins");
      }
      await this.refresh();
    } catch (e) {
      showErrorNotification(e, "Failed to delete plugin");
    }
  },
};

function showErrorNotification(error, heading) {
    const text = error.message || error.text || JSON.stringify(error);
  notificationStore.frontendError(
    text,
    heading,
    3,
    "pluginsList",
    defaultPriority,
    true,
  );
}

// convert it to alpine store
const store = createStore("pluginListStore", model);

// export for use in other files
export { store };

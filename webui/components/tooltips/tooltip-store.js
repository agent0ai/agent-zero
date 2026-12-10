import { createStore } from "/js/AlpineStore.js";

let bootstrapTooltipObserver = null;

function preventTouchTooltip(event) {
  if (window.matchMedia("(hover: none)").matches) event.preventDefault();
}

// Bootstrap's focus trigger also fires on mouse-click focus and keeps the tip open after the
// pointer leaves; only keyboard focus (:focus-visible) shows surface toolbar tips.
function toggleKeyboardTooltip(event) {
  const element = event.target;
  if (!(element instanceof Element) || !element.closest(".surface-toolbar")) return;
  const tooltip = globalThis.bootstrap?.Tooltip?.getInstance(element);
  if (event.type === "focusout") tooltip?.hide();
  else if (element.matches(":focus-visible")) tooltip?.show();
}

function ensureBootstrapTooltip(element) {
  if (!element || !(element instanceof Element)) return;
  
  const bs = globalThis.bootstrap;
  if (!bs?.Tooltip) return;

  const existing = bs.Tooltip.getInstance(element);
  const boundTitle = element.getAttribute("title");
  if (element.hasAttribute("title") && !boundTitle) {
    disposeBootstrapTooltip(element);
    element.removeAttribute("data-bs-original-title");
    element.removeAttribute("data-bs-toggle");
    element.removeAttribute("data-bs-trigger");
    element.removeAttribute("data-bs-tooltip-initialized");
    return;
  }
  const title = boundTitle || element.getAttribute("data-bs-original-title");

  if (!title) return;

  if (existing) {
    if (element.getAttribute("title")) {
      element.setAttribute("data-bs-original-title", title);
      element.removeAttribute("title");
    }
    const visibleLabel = existing.tip?.querySelector(".tooltip-inner");
    if (visibleLabel && visibleLabel.textContent !== title) visibleLabel.textContent = title;
    return;
  }

  if (element.getAttribute("title")) {
    element.setAttribute("data-bs-original-title", title);
    element.removeAttribute("title");
  }

  element.setAttribute("data-bs-toggle", "tooltip");
  element.setAttribute("data-bs-trigger", "hover");
  element.setAttribute("data-bs-tooltip-initialized", "true");
  new bs.Tooltip(element, {
    delay: { show: 0, hide: 0 },
    trigger: "hover",
    container: element.closest("dialog, [popover]") || document.body,
  });
}

function initBootstrapTooltips(root = document) {
  if (!globalThis.bootstrap?.Tooltip) return;
  const selector = "[title], [data-bs-original-title]";
  const rootIsElement = root instanceof Element;
  const tooltipTargets = [
    ...(rootIsElement && root.matches(selector) ? [root] : []),
    ...Array.from(root.querySelectorAll(selector)),
  ];
  tooltipTargets.forEach((element) => ensureBootstrapTooltip(element));
}

export function disposeBootstrapTooltip(element) {
  const instance = globalThis.bootstrap?.Tooltip?.getInstance(element);
  if (!instance) return;
  try {
    // Finish pending fade callbacks before Bootstrap clears the instance state.
    instance.tip?.dispatchEvent(new Event("transitionend"));
    instance.dispose();
  } catch {
    // Bootstrap 5 can throw while disposing an already-torn-down tooltip node.
  }
}

function observeBootstrapTooltips() {
  if (!globalThis.bootstrap?.Tooltip) return;
  
  // Prevent multiple observers
  if (bootstrapTooltipObserver) return;
  
  bootstrapTooltipObserver = new MutationObserver((mutations) => {
    mutations.forEach((mutation) => {
      if (
        mutation.type === "attributes" &&
        (mutation.attributeName === "title" ||
          mutation.attributeName === "data-bs-original-title")
      ) {
        ensureBootstrapTooltip(mutation.target);
        return;
      }

      if (mutation.type === "childList") {
        // Check removed nodes for tooltip cleanup
        mutation.removedNodes.forEach((node) => {
          if (!(node instanceof Element)) return;
          const tooltipElements = node.matches?.("[data-bs-tooltip-initialized]")
            ? [node]
            : Array.from(
                node.querySelectorAll?.("[data-bs-tooltip-initialized]") || []
              );
          tooltipElements.forEach((el) => {
            if (el.isConnected) return;
            disposeBootstrapTooltip(el);
          });
        });
        
        mutation.addedNodes.forEach((node) => {
          if (!(node instanceof Element)) return;
          if (
            node.matches("[title], [data-bs-original-title]") ||
            node.querySelector("[title], [data-bs-original-title]")
          ) {
            initBootstrapTooltips(node);
          }
        });
      }
    });
  });

  bootstrapTooltipObserver.observe(document.body, {
    childList: true,
    subtree: true,
    attributes: true,
    attributeFilter: ["title", "data-bs-original-title"],
  });
}

function startTooltipObserver() {
  initBootstrapTooltips();
  observeBootstrapTooltips();
}

function cleanupTooltipObserver() {
  document.removeEventListener("DOMContentLoaded", startTooltipObserver);
  document.removeEventListener("show.bs.tooltip", preventTouchTooltip);
  document.removeEventListener("focusin", toggleKeyboardTooltip);
  document.removeEventListener("focusout", toggleKeyboardTooltip);
  if (bootstrapTooltipObserver) {
    bootstrapTooltipObserver.disconnect();
    bootstrapTooltipObserver = null;
  }
}

export const store = createStore("tooltips", {
  init() {
    document.addEventListener("show.bs.tooltip", preventTouchTooltip);
    document.addEventListener("focusin", toggleKeyboardTooltip);
    document.addEventListener("focusout", toggleKeyboardTooltip);
    if (globalThis.bootstrap?.Tooltip) startTooltipObserver();
    else document.addEventListener("DOMContentLoaded", startTooltipObserver, { once: true });
  },
  
  cleanup: cleanupTooltipObserver,
});

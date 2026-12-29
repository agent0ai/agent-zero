import { createStore } from "/js/AlpineStore.js";

// Sidebar sections that fold and share the limited height of a short landscape viewport
const FOLDABLE_SECTIONS = ["chats", "tasks", "preferences"];

// fold animation length and curve; applied only to direct fold flips, never to the first render
const FOLD_ANIMATION_MS = 250;
const FOLD_ANIMATION_EASING = "cubic-bezier(0.4, 0, 0.2, 1)";
// running fold animations by collapse element; a plain Map keeps them iterable for resize snaps
const foldRecords = new Map();
// collapse elements whose first sync already rendered; that first sync alone skips the animation
const syncedFolds = new WeakSet();
// sections folded through a resize snap; their next sync lands instantly instead of sliding
const snappedSections = new Set();
// collapse elements by section name, so a shared measure can settle the flush's other folds
const foldElements = new Map();

// the animating box: chats and tasks release their fold space through the section wrapper, preferences through the list itself
function foldBox(name, element) {
  return name === "preferences" ? element : element.closest?.(".config-section") || element;
}

function foldHeight(box) {
  return box.getBoundingClientRect?.()?.height || 0;
}

// the store owns the wrapper's folded class so its timing follows the slide settle instead of the Alpine flush order
function applyFoldClass(element, box, folded) {
  if (element !== box) box.classList.toggle("section-folded", folded);
}

// height the box resolves at under a fold state; show and the folded class flip only inside this read window
function measureFoldState(element, box, state) {
  const shown = element.classList.contains("show");
  const folded = element !== box && box.classList.contains("section-folded");
  element.classList.toggle("show", state);
  if (element !== box) box.classList.toggle("section-folded", !state);
  const measure = { height: foldHeight(box), pins: [] };
  if (state) {
    // only the sliding box's own lists and items are pinned, so sibling sections follow the freed space instead of leaving a gap
    const nodes = element === box ? box.children : box.querySelectorAll(".collapse.show");
    for (const node of nodes) measure.pins.push([node, node.getBoundingClientRect().height]);
  }
  element.classList.toggle("show", shown);
  if (element !== box) box.classList.toggle("section-folded", folded);
  return measure;
}

// pin the box at its start height and the lists at their displayed heights, so the slide only clips content
function freezeFoldAt(box, from, pins) {
  const held = [];
  for (const [node, height] of pins) {
    node.style.setProperty("flex", "0 0 auto");
    node.style.setProperty("height", `${height}px`);
    held.push([node, "flex"], [node, "height"]);
  }
  box.style.setProperty("flex", "0 0 auto");
  box.style.setProperty("min-height", "0");
  box.style.setProperty("overflow", "hidden");
  box.style.setProperty("height", `${from}px`);
  held.push([box, "flex"], [box, "min-height"], [box, "overflow"], [box, "height"]);
  return held;
}

// an open measure must read the settle layout: a fold sharing the flush releases its box only at its own settle
function withSettleLayout(section, read) {
  const undo = [];
  const settle = (name, other) => {
    if (name === section) return;
    const box = foldBox(name, other);
    const open = model.isSectionOpen(name);
    if (box === other) {
      const shown = other.classList.contains("show");
      if (shown !== open) {
        undo.push(() => other.classList.toggle("show", shown));
        other.classList.toggle("show", open);
      }
    } else {
      const folded = box.classList.contains("section-folded");
      if (folded !== !open) {
        undo.push(() => applyFoldClass(other, box, folded));
        applyFoldClass(other, box, !open);
      }
      const shown = other.classList.contains("show");
      if (shown !== open) {
        undo.push(() => other.classList.toggle("show", shown));
        other.classList.toggle("show", open);
      }
    }
    const record = foldRecords.get(other);
    if (record && record.animation.playState !== "finished") {
      const time = record.animation.currentTime ?? 0;
      undo.push(() => {
        record.animation.currentTime = time;
        record.animation.play();
      });
      record.animation.pause();
      record.animation.currentTime = FOLD_ANIMATION_MS;
    }
  };
  for (const [name, other] of foldElements) settle(name, other);
  try {
    return read();
  } finally {
    while (undo.length) undo.pop()();
  }
}

function startFold(element, box, open, from, to, held) {
  const animation = box.animate(
    [{ height: `${from}px` }, { height: `${to}px` }],
    { duration: FOLD_ANIMATION_MS, easing: FOLD_ANIMATION_EASING, fill: "forwards" },
  );
  const record = { open, held, animation, box, foldedHeight: open ? from : to, openHeight: open ? to : from };
  foldRecords.set(element, record);
  // a fold releases its space from the first frame; an unfold clears the wrapper only at settle
  if (!open) applyFoldClass(element, box, true);
  animation.onfinish = () => {
    // the forwards fill holds the endpoint until the same-task release lands
    if (foldRecords.get(element) === record) endFold(element, !open);
  };
  animation.oncancel = () => {
    if (foldRecords.get(element) === record) foldRecords.delete(element);
  };
}

function endFold(element, fold) {
  const record = foldRecords.get(element);
  if (!record) return;
  foldRecords.delete(element);
  record.animation.cancel();
  for (const [node, property] of record.held) node.style.removeProperty(property);
  if (fold) element.classList.remove("show");
  applyFoldClass(element, record.box, fold);
}

// a state change landing mid-animation reverses the slide from the height on screen and reuses its pins
function redirectFold(element, record, open, box) {
  // read before cancel: the forwards fill holds the mid-flight height only while the animation runs
  const from = foldHeight(box);
  const to = open ? record.openHeight : record.foldedHeight;
  record.open = open;
  record.animation.cancel();
  if (from === to) {
    for (const [node, property] of record.held) node.style.removeProperty(property);
    element.classList.toggle("show", open);
    applyFoldClass(element, box, !open);
    return;
  }
  startFold(element, box, open, from, to, record.held);
  // redirects keep the true stylesheet endpoints, so a later reversal never settles short
  const resumed = foldRecords.get(element);
  resumed.foldedHeight = record.foldedHeight;
  resumed.openHeight = record.openHeight;
}

// size snaps on load or rotation land instantly: settle running slides before the state flips apply
function snapFolds() {
  for (const [element, record] of [...foldRecords]) endFold(element, !record.open);
}

// the compact media query pins an open chats section to the full panel height
function compactViewport() {
  return window.matchMedia?.("(max-height: 600px) and (orientation: landscape)")?.matches || false;
}

// This store manages the visibility and state of the main sidebar panel.
const model = {
  isOpen: true,
  menuOpen: false,
  rowMenuOpenId: "",
  rowMenuKind: "chat",
  rowMenuStyle: {},
  rowListExtensions: { chat: {}, task: {} },
  _initialized: false,
  _wasMobile: false,
  _wasCompact: false,

  // Centralized collapse state for all sidebar sections (persisted in localStorage)
  sectionStates: {
    chats: true,        // default: expanded
    tasks: false,       // default: collapsed
    chatActions: false, // default: collapsed
    preferences: false  // default: collapsed
  },

  // Initialize the store by setting up a resize listener
  // Guard ensures this runs only once, even if called from multiple components
  init() {
    if (this._initialized) return;
    this._initialized = true;

    this.loadSectionStates();
    this.handleResize();
    this.resizeHandler = () => this.handleResize();
    window.addEventListener("resize", this.resizeHandler);
  },

  // Load section collapse states from localStorage
  loadSectionStates() {
    try {
      const stored = localStorage.getItem('sidebarSections');
      if (stored) {
        this.sectionStates = { ...this.sectionStates, ...JSON.parse(stored) };
      }
    } catch (e) {
      console.error('Failed to load sidebar section states', e);
    }
  },

  // Persist section states to localStorage
  persistSectionStates() {
    try {
      localStorage.setItem('sidebarSections', JSON.stringify(this.sectionStates));
    } catch (e) {
      console.error('Failed to persist sidebar section states', e);
    }
  },

  // Check if a section should be open (read by the templates' x-effect bindings)
  isSectionOpen(name) {
    return this.sectionStates[name] === true;
  },

  // Toggle and persist a section's open state (components follow through syncSection)
  toggleSection(name) {
    if (!(name in this.sectionStates)) return;
    this.sectionStates[name] = !this.sectionStates[name];
    if (this.sectionStates[name] && FOLDABLE_SECTIONS.includes(name)) this.keepSingleSection(name);
    this.persistSectionStates();
  },

  // direct fold flips animate unless the user prefers reduced motion
  motionEnabled() {
    return !window.matchMedia?.("(prefers-reduced-motion: reduce)")?.matches;
  },

  // apply the stored state in one class change; direct toggles slide the space-owning box through a measured animation
  syncSection(name, element) {
    const open = this.isSectionOpen(name);
    const first = !syncedFolds.has(element);
    syncedFolds.add(element);
    const snapped = snappedSections.delete(name);
    const box = foldBox(name, element);
    foldElements.set(name, element);
    const record = foldRecords.get(element);
    if (record && record.open !== open) {
      redirectFold(element, record, open, box);
      return;
    }
    if (record) return;
    if (first || snapped || !this.motionEnabled() || element.classList.contains("show") === open) {
      // first render, resize snaps, disabled motion, and settled syncs land instantly
      element.classList.toggle("show", open);
      applyFoldClass(element, box, !open);
      return;
    }
    const from = withSettleLayout(name, () => measureFoldState(element, box, !open));
    const to = open ? withSettleLayout(name, () => measureFoldState(element, box, open)) : measureFoldState(element, box, open);
    if (from.height === to.height) {
      element.classList.toggle("show", open);
      applyFoldClass(element, box, !open);
      return;
    }
    const held = freezeFoldAt(box, from.height, open ? to.pins : from.pins);
    if (open) element.classList.add("show");
    startFold(element, box, open, from.height, to.height, held);
  },

  // Check if the viewport is a short landscape screen where only one section fits
  isCompactLandscape() {
    return compactViewport();
  },

  // Collapse every section except the given one when the viewport only fits one
  keepSingleSection(name, snap = false) {
    if (!this.isCompactLandscape()) return false;
    let changed = false;
    for (const other of FOLDABLE_SECTIONS) {
      if (other !== name && this.sectionStates[other]) {
        this.sectionStates[other] = false;
        if (snap) snappedSections.add(other);
        changed = true;
      }
    }
    return changed;
  },

  // Keep at most one section open when the viewport only fits one, e.g. after loading or rotating;
  // the fold belongs to this viewport, so the stored layout stays for taller screens
  enforceSingleSection() {
    const open = FOLDABLE_SECTIONS.find((name) => this.sectionStates[name]);
    if (open) this.keepSingleSection(open, true);
  },

  // Cleanup method for lifecycle management
  destroy() {
    if (this.resizeHandler) {
      window.removeEventListener("resize", this.resizeHandler);
      this.resizeHandler = null;
    }
    snapFolds();
    snappedSections.clear();
    this._initialized = false;
  },

  // Toggle the sidebar's visibility
  toggle() {
    this.isOpen = !this.isOpen;
  },

  // Close the sidebar, e.g., on overlay click on mobile
  close() {
    if (this.isMobile()) {
      this.isOpen = false;
    }
  },

  // Close the sidebar when the layout turns mobile. Mobile keyboards resize the
  // viewport too, so resizes within the mobile layout keep it as the user left it.
  handleResize() {
    snapFolds();
    const mobile = this.isMobile();
    if (mobile && !this._wasMobile) {
      this.isOpen = false;
    }
    this._wasMobile = mobile;
    const compact = this.isCompactLandscape();
    if (this._wasCompact && !compact) {
      // leaving a short screen brings back the stored sections its single-section rule folded
      const folded = { ...this.sectionStates };
      this.loadSectionStates();
      for (const name of FOLDABLE_SECTIONS) {
        if (folded[name] !== this.sectionStates[name]) snappedSections.add(name);
      }
    }
    this._wasCompact = compact;
    this.enforceSingleSection();
    this.menuClose();
    this.rowMenuClose();
  },

  // Check if the current viewport is mobile
  isMobile() {
    return window.innerWidth <= 768;
  },

  // Dropdown positioning for quick-actions (fixed position to escape overflow:hidden)
  dropdownStyle: {},

  headOpen() {
    return this.isOpen || this.menuOpen;
  },

  menuToggle(triggerElement) {
    this.menuOpen = !this.menuOpen;
    if (this.menuOpen) {
      this.menuPos(triggerElement);
    }
  },

  menuClose() {
    this.menuOpen = false;
  },

  menuClick(event, panelElement) {
    if (!this.menuOpen || !panelElement) return;
    if (!panelElement.contains(event.target)) {
      this.menuClose();
    }
  },

  menuPos(triggerElement) {
    if (!triggerElement) return;
    const rect = triggerElement.getBoundingClientRect();
    const menuWidth = Math.max(rect.width, 180);
    const viewportPadding = 8;
    const maxLeft = Math.max(
      viewportPadding,
      window.innerWidth - menuWidth - viewportPadding,
    );
    this.dropdownStyle = {
      top: `${rect.bottom + 8}px`,
      left: `${Math.min(Math.max(rect.left, viewportPadding), maxLeft)}px`,
      width: `${menuWidth}px`
    };
  },

  registerRowListExtension(kind, name, extension) {
    if (!this.rowListExtensions[kind] || !name) return;
    this.rowListExtensions = {
      ...this.rowListExtensions,
      [kind]: { ...this.rowListExtensions[kind], [name]: extension },
    };
  },

  unregisterRowListExtension(kind, name) {
    if (!this.rowListExtensions[kind]?.[name]) return;
    const extensions = { ...this.rowListExtensions[kind] };
    delete extensions[name];
    this.rowListExtensions = { ...this.rowListExtensions, [kind]: extensions };
  },

  hasListView(kind) {
    return Object.values(this.rowListExtensions[kind] || {}).some(
      (extension) => extension.hasView?.(),
    );
  },

  sortRows(kind, rows) {
    return Object.values(this.rowListExtensions[kind] || {}).reduce(
      (result, extension) => extension.sort?.(result) || result,
      [...rows],
    );
  },

  hasRowDividerBefore(kind, item, index, rows) {
    return Object.values(this.rowListExtensions[kind] || {}).some((extension) =>
      extension.dividerBefore?.(item, index, rows),
    );
  },

  rowMenuToggle(id, kind, triggerElement) {
    if (this.rowMenuOpenId === id) {
      this.rowMenuClose();
      return;
    }

    this.rowMenuOpenId = id;
    this.rowMenuKind = kind;
    this.rowMenuStyle = this.rowMenuPos(triggerElement);
  },

  rowMenuClose() {
    this.rowMenuOpenId = "";
    this.rowMenuStyle = {};
  },

  rowMenuClick(event, menuElement) {
    if (!this.rowMenuOpenId || menuElement?.contains(event.target)) return;
    this.rowMenuClose();
  },

  rowMenuPos(triggerElement) {
    if (!triggerElement) return {};

    const rect = triggerElement.getBoundingClientRect();
    const gap = 6;
    const padding = 8;
    const menuWidth = 180;
    const spaceBelow = window.innerHeight - rect.bottom - gap - padding;
    const spaceAbove = rect.top - gap - padding;
    const openUp = spaceAbove > spaceBelow;
    const maxLeft = Math.max(padding, window.innerWidth - menuWidth - padding);
    const left = Math.min(Math.max(rect.right - menuWidth, padding), maxLeft);

    return {
      left: `${Math.round(left)}px`,
      right: "auto",
      top: openUp ? "auto" : `${Math.round(rect.bottom + gap)}px`,
      bottom: openUp ? `${Math.round(window.innerHeight - rect.top + gap)}px` : "auto",
      minWidth: `${menuWidth}px`,
      maxHeight: `${Math.max(0, openUp ? spaceAbove : spaceBelow)}px`,
    };
  },
};

export const store = createStore("sidebar", model);

import { createStore } from "/js/AlpineStore.js";
import { fetchApi } from "/js/api.js";
import { fetchWorkDirFileLimits } from "/js/workdir-file-limits.js";
import { toastFrontendError } from "/components/notifications/notification-store.js";
import { store as imageViewerStore } from "../../modals/image-viewer/image-viewer-store.js";

const previewUrls = new Set();
const attachmentsByContext = new Map();

// a batch must never land in a list the composer has already dropped; read through the owner so reactive lists match
function isDraftList(list, owner) {
  return list === owner.attachments || list === owner._carried || [...attachmentsByContext.values()].includes(list);
}

function releasePreview(attachment) {
  if (previewUrls.delete(attachment.url)) URL.revokeObjectURL(attachment.url);
}

const model = {
  // State properties
  attachments: [],
  pendingFiles: null,
  hasAttachments: false,
  dragDropOverlayVisible: false,
  _draftCtxid: null,
  _carried: null,

  async init() {
    await this.initialize();
  },

  // Initialize the store
  async initialize() {
    // Setup event listeners for drag and drop
    this.setupDragDropHandlers();
    // Setup paste event listener for clipboard images
    this.setupPasteHandler();
  },

  // Basic attachment management methods
  addAttachment(attachment, target = this.attachments) {
    // Validate for duplicates
    if (this.validateDuplicates(attachment, target)) {
      if (attachment.type === "image" && !attachment.url) {
        attachment.url = URL.createObjectURL(attachment.file);
        previewUrls.add(attachment.url);
      }
      target.push(attachment);
      this.updateAttachmentState();
    }
  },

  removeAttachment(index) {
    if (index >= 0 && index < this.attachments.length) {
      const [removed] = this.attachments.splice(index, 1);
      releasePreview(removed);
      this.updateAttachmentState();
    }
  },

  cancelPendingFiles() {
    this.pendingFiles?.finish(false);
    this.pendingFiles = null;
  },

  setDraftContext(ctxid) {
    const nextCtxid = String(ctxid || "");
    if (nextCtxid === this._draftCtxid) return;
    // the first mount keeps whatever is already attached
    if (this._draftCtxid === null) {
      this._draftCtxid = nextCtxid;
      return;
    }
    // a Welcome send holds its files aside for the chat it creates, pending batch included
    const held = !this._draftCtxid && this._carried;
    if (!held) {
      // Welcome has no chat to store files under, so leaving it releases them and their pending batch
      if (!this._draftCtxid) this.attachments.forEach(releasePreview);
      else if (this.attachments.length) attachmentsByContext.set(this._draftCtxid, this.attachments);
      else attachmentsByContext.delete(this._draftCtxid);
      this.cancelPendingFiles();
    }
    this._draftCtxid = nextCtxid;
    const stored = attachmentsByContext.get(nextCtxid);
    attachmentsByContext.delete(nextCtxid);
    this.attachments = stored || [];
    this.updateAttachmentState();
  },

  // a Welcome send holds its files aside until the chat it creates exists
  carryDraftAttachments() {
    this._carried = this.attachments;
  },

  // a Welcome send hands its held files to the chat it created, keeping files added there meanwhile
  adoptCarriedAttachments(ctxid) {
    const carried = this._carried;
    const target = String(ctxid || "");
    if (!carried || !target) return;
    this._carried = null;
    const current = target === this._draftCtxid ? this.attachments : attachmentsByContext.get(target) || [];
    // keep the held list itself while nothing else was added, so a batch still in flight lands in the chat
    const merged = current.length ? carried.concat(current.filter((attachment) => this.validateDuplicates(attachment, carried))) : carried;
    if (target === this._draftCtxid) this.attachments = merged;
    else attachmentsByContext.set(target, merged);
    this.updateAttachmentState();
  },

  // held files no send claimed are released, without touching another chat's pending batch
  stopCarryingDraftAttachments() {
    const carried = this._carried;
    this._carried = null;
    if (!carried || isDraftList(carried, this)) return;
    carried.forEach(releasePreview);
  },

  // a deleted chat must not keep its unsent files and preview URLs alive
  forgetDraftContext(ctxid) {
    const target = String(ctxid || "");
    if (!target) return;
    const stored = target === this._draftCtxid ? this.attachments : attachmentsByContext.get(target) || [];
    stored.forEach(releasePreview);
    attachmentsByContext.delete(target);
    if (target !== this._draftCtxid) return;
    this.cancelPendingFiles();
    this.attachments = [];
    this.updateAttachmentState();
  },

  clearAttachments() {
    this.cancelPendingFiles();
    this.attachments.forEach(releasePreview);
    this.attachments = [];
    this.updateAttachmentState();
  },

  validateDuplicates(newAttachment, target = this.attachments) {
    // Check if attachment already exists based on name and size
    const isDuplicate = target.some(
      (existing) =>
        existing.name === newAttachment.name &&
        existing.file &&
        newAttachment.file &&
        existing.file.size === newAttachment.file.size
    );
    return !isDuplicate;
  },

  updateAttachmentState() {
    this.hasAttachments = this.attachments.length > 0;
  },

  // Drag drop overlay control methods
  showDragDropOverlay() {
    this.dragDropOverlayVisible = true;
  },

  hideDragDropOverlay() {
    this.dragDropOverlayVisible = false;
  },

  isExternalFileDrag(event) {
    return Array.from(event?.dataTransfer?.types || []).includes("Files");
  },

  isInternalDropTarget(event) {
    return !!event?.target?.closest?.("[data-internal-dropzone]");
  },

  isModalOpen() {
    if (document.querySelector(".modal.show")) return true;
    return Array.from(document.querySelectorAll(".modal-overlay")).some(
      (overlay) => getComputedStyle(overlay).display !== "none"
    );
  },

  // Setup drag and drop event handlers
  setupDragDropHandlers() {
    console.log("Setting up drag and drop handlers...");
    let dragCounter = 0;

    // Prevent default drag behaviors
    ["dragenter", "dragover", "dragleave", "drop"].forEach((eventName) => {
      document.addEventListener(
        eventName,
        (e) => {
          if (!this.isExternalFileDrag(e)) return;
          e.preventDefault();
          e.stopPropagation();
        },
        false
      );
    });

    // Handle drag enter
    document.addEventListener(
      "dragenter",
      (e) => {
        if (!this.isExternalFileDrag(e)) return;
        console.log("Drag enter detected");
        dragCounter++;
        if (dragCounter === 1 && !this.isModalOpen() && !this.isInternalDropTarget(e)) {
          console.log("Showing drag drop overlay");
          this.showDragDropOverlay();
        }
      },
      true
    );

    // Handle drag leave
    document.addEventListener(
      "dragleave",
      (e) => {
        if (!this.isExternalFileDrag(e) && dragCounter === 0) return;
        dragCounter--;
        if (dragCounter === 0) {
          this.hideDragDropOverlay();
        }
      },
      true
    );

    // capture phase so internal stopPropagation cannot starve the overlay state
    document.addEventListener(
      "dragover",
      (e) => {
        if (!this.isExternalFileDrag(e)) return;
        if (this.isModalOpen() || this.isInternalDropTarget(e)) this.hideDragDropOverlay();
        else this.showDragDropOverlay();
      },
      true
    );

    // Handle drop
    document.addEventListener(
      "drop",
      async (e) => {
        if (!this.isExternalFileDrag(e)) return;
        dragCounter = 0;
        this.hideDragDropOverlay();
        if (this.isModalOpen()) return;
        if (this.isInternalDropTarget(e)) return;
        const dataTransfer = e.dataTransfer;
        console.log("Drop detected with files:", dataTransfer?.files?.length || 0);

        await this.handleFiles(this.getDroppedFiles(dataTransfer));
      },
      false
    );
  },

  // Setup paste event handler for clipboard images
  setupPasteHandler() {
    console.log("Setting up paste handler...");
    document.addEventListener("paste", (e) => {
      // console.log("Paste event detected, target:", e.target.id);
      if (
        e.target.id !== "chat-input" &&
        e.target.id !== "full-screen-input"
      ) return;

      const items = e.clipboardData.items;
      let imageFound = false;
      console.log("Checking clipboard items:", items.length);

      // First, check if there are any images in the clipboard
      for (let i = 0; i < items.length; i++) {
        const item = items[i];
        if (item.type.indexOf("image") !== -1) {
          imageFound = true;
          const blob = item.getAsFile();
          if (blob) {
            e.preventDefault(); // Prevent default paste behavior for images
            this.handleClipboardImage(blob);
            console.log("Image detected in clipboard, processing...");
          }
          break; // Only handle the first image found
        }
      }

      // If no images found and we're in an input field, let normal text paste happen
      if (
        !imageFound &&
        (e.target.tagName === "INPUT" || e.target.tagName === "TEXTAREA")
      ) {
        console.log(
          "No images in clipboard, allowing normal text paste in input field"
        );
        return;
      }

      // If no images found and not in input field, do nothing
      if (!imageFound) {
        console.log("No images in clipboard");
      }
    });
  },

  // Handle clipboard image pasting
  handleClipboardImage(blob) {
    const name = `clipboard-${this.generateGUID()}.png`;
    return this.handleFiles([new File([blob], name, { type: "image/png" })]);
  },

  // Update handleFileUpload to use the attachments store
  handleFileUpload(event) {
    const files = event.target.files;
    this.handleFiles(files);
    event.target.value = ""; // clear uploader selection to fix issue where same file is ignored the second time
  },

  async getDroppedFiles(dataTransfer) {
    const files = Array.from(dataTransfer?.files || []);
    try {
      const entries = Array.from(dataTransfer?.items || [], item => item.webkitGetAsEntry?.()).filter(Boolean);
      if (!entries.length) return files;
      const nested = await Promise.all(entries.map(entry => this.readEntryFiles(entry)));
      const dropped = nested.flat();
      if (dropped.length) return dropped;
    } catch (error) {
      console.error("Failed to read dropped files:", error);
    }
    return files;
  },

  async readEntryFiles(entry) {
    if (entry.isFile) {
      return await new Promise((resolve, reject) => {
        entry.file(
          (file) => resolve([file]),
          (error) => reject(error)
        );
      });
    }

    if (!entry.isDirectory) return [];

    const reader = entry.createReader();
    const childEntries = await this.readAllDirectoryEntries(reader);
    const nested = await Promise.all(
      childEntries.map((child) => this.readEntryFiles(child))
    );
    return nested.flat();
  },

  async readAllDirectoryEntries(reader) {
    const entries = [];

    return await new Promise((resolve, reject) => {
      const readBatch = () => {
        reader.readEntries(
          (batch) => {
            if (!batch.length) {
              resolve(entries);
              return;
            }
            entries.push(...batch);
            readBatch();
          },
          (error) => reject(error)
        );
      };

      readBatch();
    });
  },

  // File handling logic (moved from index.js)
  async handleFiles(files) {
    if (!this.pendingFiles) {
      let finish;
      const ready = new Promise(resolve => { finish = resolve; });
      this.pendingFiles = { count: 0, ready, finish };
    }
    const pending = this.pendingFiles;
    // a late batch lands in the list it started for
    const target = this.attachments;
    pending.count++;
    try {
      const acceptedFiles = await this.filterOversizedFiles(files);
      if (this.pendingFiles !== pending || !isDraftList(target, this)) return;
      for (const file of acceptedFiles) {
        if (!file?.name) continue;

        this.addAttachment({
          file,
          type: this.isImageFile(file.name) ? "image" : "file",
          name: file.name,
          extension: file.name.split(".").pop().toLowerCase(),
          displayInfo: this.getAttachmentDisplayInfo(file),
        }, target);
      }
    } catch (error) {
      pending.finish(false);
      if (this.pendingFiles === pending) toastFrontendError(String(error), "Attachment failed");
    } finally {
      pending.count--;
      if (!pending.count && this.pendingFiles === pending) {
        this.pendingFiles = null;
        pending.finish(true);
      }
    }
  },

  async filterOversizedFiles(files) {
    const pending = this.pendingFiles;
    if (typeof files?.then === "function") files = await files;
    files = Array.from(files || []);
    let limitBytes;
    try {
      limitBytes = await this.getAttachmentLimitBytes();
    } catch (error) {
      console.error("Attachment size limits are unavailable, skipping the size check:", error);
      return files;
    }
    if (this.pendingFiles !== pending) return [];
    return files.filter((file) => {
      if (!file?.name || file.size <= limitBytes) return true;
      toastFrontendError(
        `File ${file.name} exceeds the ${limitBytes / (1024 * 1024)} MiB attachment size limit.`,
        "Attachment rejected"
      );
      return false;
    });
  },

  async getAttachmentLimitBytes() {
    const limits = await fetchWorkDirFileLimits();
    if (!limits.max_file_bytes) {
      throw new Error("Attachment size limits are unavailable.");
    }
    return limits.max_file_bytes;
  },

  // Get attachments for sending message
  getAttachmentsForSending() {
    return this.attachments.map((attachment) => {
      if (attachment.type === "image") {
        return {
          ...attachment,
          url: URL.createObjectURL(attachment.file),
        };
      } else {
        return {
          ...attachment,
        };
      }
    });
  },

  // Generate server-side API URL for file (for device sync)
  getServerImgUrl(filename) {
    return `/api/image_get?path=/a0/usr/uploads/${encodeURIComponent(filename)}`;
  },

  getServerFileUrl(filename) {
    return `/a0/usr/uploads/${encodeURIComponent(filename)}`;
  },

  // Check if file is an image based on extension
  isImageFile(filename) {
    const imageExtensions = ["jpg", "jpeg", "png", "gif", "bmp", "webp", "svg"];
    const extension = filename.split(".").pop().toLowerCase();
    return imageExtensions.includes(extension);
  },

  // Get attachment preview URL (server URL for persistence, blob URL for current session)
  getAttachmentPreviewUrl(attachment) {
    // If attachment has a name and we're dealing with a server-stored file
    if (typeof attachment === "string") {
      // attachment is just a filename (from loaded chat)
      return this.getServerImgUrl(attachment);
    } else if (attachment.name && attachment.file) {
      // attachment is an object from current session
      if (attachment.type === "image") {
        // For images, use blob URL for current session preview
        return attachment.url || URL.createObjectURL(attachment.file);
      } else {
        // For non-image files, use server URL to get appropriate icon
        return this.getServerImgUrl(attachment.name);
      }
    }
    return null;
  },

  getFilePreviewUrl(filename) {
    const extension = filename.split(".").pop().toLowerCase();
    const types = {
      // Archive files
      zip: "archive",
      rar: "archive",
      "7z": "archive",
      tar: "archive",
      gz: "archive",
      // Document files
      pdf: "document",
      doc: "document",
      docx: "document",
      txt: "document",
      rtf: "document",
      odt: "document",
      // Code files
      py: "code",
      js: "code",
      html: "code",
      css: "code",
      json: "code",
      xml: "code",
      md: "code",
      yml: "code",
      yaml: "code",
      sql: "code",
      sh: "code",
      bat: "code",
      // Spreadsheet files
      xls: "document",
      xlsx: "document",
      csv: "document",
      // Presentation files
      ppt: "document",
      pptx: "document",
      odp: "document",
    };
    const type = types[extension] || "file";
    return `/public/${type}.svg`;
  },

  // Enhanced method to get attachment display info for UI
  getAttachmentDisplayInfo(attachment) {
    if (typeof attachment === "string") {
      // attachment is filename only (from persistent storage)
      const filename = attachment;
      const extension = filename.split(".").pop();
      const isImage = this.isImageFile(filename);
      const previewUrl = isImage
        ? this.getServerImgUrl(filename)
        : this.getFilePreviewUrl(filename);

      return {
        filename: filename,
        extension: extension.toUpperCase(),
        isImage: isImage,
        previewUrl: previewUrl,
        clickHandler: () => {
          if (this.isImageFile(filename)) {
            imageViewerStore.open(this.getServerImgUrl(filename), { name: filename });
          } else {
            this.downloadAttachment(filename);
          }
        },
      };
    } else {
      // attachment is object (from current session)
      const isImage = this.isImageFile(attachment.name);
      const filename = attachment.name;
      const extension = filename.split(".").pop() || "";
      const previewUrl = isImage
        ? this.getServerImgUrl(attachment.name)
        : this.getFilePreviewUrl(attachment.name);
      return {
        filename: filename,
        extension: extension.toUpperCase(),
        isImage: attachment.type === "image",
        previewUrl: previewUrl,
        clickHandler: () => {
          if (attachment.type === "image") {
            const imageUrl = this.getServerImgUrl(attachment.name);
            imageViewerStore.open(imageUrl, { name: attachment.name });
          } else {
            this.downloadAttachment(attachment.name);
          }
        },
      };
    }
  },

  async downloadAttachment(filename) {
    try {
      const path = this.getServerFileUrl(filename);
      const response = await fetchApi("/download_work_dir_file?path=" + path);

      if (!response.ok) {
        throw new Error("Network response was not ok");
      }

      const blob = await response.blob();

      const link = document.createElement("a");
      link.href = window.URL.createObjectURL(blob);
      link.download = filename;
      document.body.appendChild(link);
      link.click();
      document.body.removeChild(link);
      window.URL.revokeObjectURL(link.href);
    } catch (error) {
      window.toastFetchError("Error downloading file", error);
      alert("Error downloading file");
    }
  },

  // Generate GUID for unique filenames
  generateGUID() {
    return "xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx".replace(
      /[xy]/g,
      function (c) {
        const r = (Math.random() * 16) | 0;
        const v = c == "x" ? r : (r & 0x3) | 0x8;
        return v.toString(16);
      }
    );
  },

};

const store = createStore("chatAttachments", model);

export { store };

import { drawMessageToolSimple } from "/js/messages.js";

export default async function registerMemoryHandler(extData) {
  const memoryTools = ["memory", "memory_load", "memory_save", "memory_delete", "memory_forget"];
  if (extData?.type === "memory" || memoryTools.includes(extData?.tool_name)) {
    extData.handler = (log) => {
      let displayKvps;
      let content = log.content;
      const recall = extData.tool_name === "memory_load" ||
        log.heading?.startsWith("icon://saved_search ") ||
        ["load", "search"].includes(log.kvps?.action);
      if (recall && content) {
        const { limit, _tool_name, ...fields } = log.kvps || {};
        const matches = [...log.content.matchAll(/^Content:[ \t]*(.+)$/gm)];
        displayKvps = fields;
        content = log.content.split("\n", 1)[0];
        if (matches.length) {
          const first = matches[0][1];
          const sample = first.length > 240 ? first.slice(0, 239).trimEnd() + "…" : first;
          content = matches.length + (matches.length === 1 ? " memory found" : " memories found") + "\n" + sample;
        }
      }
      return drawMessageToolSimple({ ...log, code: "MEM", displayKvps }, content);
    };
  }
}

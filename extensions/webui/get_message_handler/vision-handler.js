import { drawMessageToolSimple } from "/js/messages.js";

export default async function registerVisionHandler(extData) {
  if (extData?.type === "vision_load" || extData?.tool_name === "vision_load") {
    extData.handler = (log) => {
      const displayKvps = { ...log.kvps };
      const summary = String(log.content ?? "").split("\n", 1)[0];
      if (/^Loaded images \(\d+\):/.test(summary)) delete displayKvps.paths;
      const content = /^Analyzed \d+ image\(s\); \d+ skipped\.\r?$/.test(summary) ? summary.trimEnd() : log.content;
      return drawMessageToolSimple({ ...log, code: "EYE", displayKvps }, content);
    };
  }
}

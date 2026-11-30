import { drawMessageToolSimple } from "/js/messages.js";

export default async function registerVisionHandler(extData) {
  if (extData?.type === "vision_load" || extData?.tool_name === "vision_load") {
    extData.handler = (log) => {
      const displayKvps = { ...log.kvps };
      if (/^Loaded images \(\d+\):/.test(log.content)) delete displayKvps.paths;
      return drawMessageToolSimple({ ...log, code: "EYE", displayKvps });
    };
  }
}

import { drawMessageToolSimple } from "/js/messages.js";

export default async function registerBehaviorHandler(extData) {
  if (extData?.type === "behavior_adjustment") {
    extData.handler = (log) => {
      const { ruleset, result, ...displayKvps } = log.kvps || {};
      if (typeof displayKvps.adjustments === "string" && displayKvps.adjustments.length > 180) {
        displayKvps.adjustments = displayKvps.adjustments.slice(0, 179).trimEnd() + "…";
      }
      return drawMessageToolSimple({ ...log, code: "BEH", displayKvps }, log.content || result);
    };
  }
}

import { drawMessageToolSimple } from "/js/messages.js";
import { store as preferencesStore } from "/components/sidebar/bottom/preferences/preferences-store.js";

export default async function registerParallelHandler(extData) {
  if (extData?.type === "parallel") {
    extData.handler = (log) => {
      const result = drawMessageToolSimple({ ...log, code: "PRL", classes: ["message-util"] });
      result.dontScroll = !preferencesStore.showUtils;
      return result;
    };
  }
}

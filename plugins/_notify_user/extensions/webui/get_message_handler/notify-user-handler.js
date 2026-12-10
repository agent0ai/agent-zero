import { drawMessageToolSimple } from "/js/messages.js";

export default async function registerNotifyUserHandler(extData) {
  if (extData?.type === "notify_user" || extData?.tool_name === "notify_user") {
    extData.handler = (log) => {
      const { action, message, priority = "high" } = log.kvps || {};
      const displayKvps = {
        ...(action != null && { action }),
        ...(message != null && { message }),
        priority,
      };
      return drawMessageToolSimple({ ...log, code: "NTF", displayKvps });
    };
  }
}

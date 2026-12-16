import { drawMessageAgent, drawMessageToolSimple } from "/js/messages.js";

// A coding agent answering a direct chat: its thoughts as GEN and its actions as ACP, in a group titled after the agent and what it is doing.
const draw = {
  acp_chat_thought: (log) => drawMessageAgent(log),
  acp_chat_action: (log) => drawMessageToolSimple({ ...log, kvps: {}, code: "ACP" }),
};

export default async function registerAcpDirectChatHandler(extData) {
  const step = draw[extData?.type];
  if (!step) return;
  extData.handler = (log) => {
    const result = step(log);
    const title = result?.element?.closest(".process-group")?.querySelector(".group-title");
    if (title) title.textContent = `${log.kvps?.agent}: ${log.heading}`.slice(0, 60);
    return result;
  };
}

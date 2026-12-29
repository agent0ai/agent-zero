import { drawMessageToolSimple } from "/js/messages.js";

// what a delegated coding agent did (ACP) and said (MSG)
const CODES = { acp_action: "ACP", acp_message: "MSG" };

export default async function registerAcpAgentHandler(extData) {
  const code = CODES[extData?.type];
  if (code) extData.handler = (log) => drawMessageToolSimple({ ...log, code });
}

export default function (context) {
  // a delegated agent's steps, then the steps of an agent answering a direct chat
  context.processStepTypes.add("acp_action").add("acp_message").add("acp_chat_action").add("acp_chat_thought");
}

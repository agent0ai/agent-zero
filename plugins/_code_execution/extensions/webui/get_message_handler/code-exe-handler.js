import {
  createActionButton,
  copyToClipboard,
} from "/components/messages/action-buttons/simple-action-buttons.js";
import { store as stepDetailStore } from "/components/modals/process-step-detail/step-detail-store.js";
import {
  buildDetailPayload,
  cleanStepTitle,
  drawProcessStep,
} from "/js/messages.js";

export default async function registerCodeExeHandler(extData) {
  if (extData?.type === "code_exe") {
    extData.handler = drawMessageCodeExe;
  }
}

function drawMessageCodeExe({
  id,
  type,
  heading,
  test,
  content,
  kvps,
  timestamp,
  agentno = 0,
  ...additional
}) {
  const commandText = String(kvps?.code ?? "");
  let title = "Code Execution";
  if (kvps?.title) {
    // a backend extension named what this code does
    title = cleanStepTitle(kvps.title);
  } else if (commandText && /done_all|code_execution_tool/.test(heading || "")) {
    // show command at the start and end
    const destination = kvps.destination || "default";
    title = `[${destination}/${kvps.session ?? 0}] ${kvps.runtime || "bash"}> ${commandText.trim()}`;
  } else {
    // during execution show the original heading (current step)
    title = cleanStepTitle(heading);
  }

  const displayKvps = {};

  const headerLabels = [
    kvps?.runtime && { label: kvps.runtime, class: "tool-name-badge" },
    kvps?.execution_destination && {
      label: kvps.execution_destination,
      class: "header-label",
    },
    kvps?.session != null && {
      label: `Session ${kvps.session}`,
      class: "header-label",
    },
  ].filter(Boolean);

  let outputText = String(content ?? "");
  // Expand only the command preview for copying; keep the rendered log compact.
  const commandLine = outputText.match(/^(bash>|PS>|python> |node> )([^\n]+)\n\n/);
  if (
    commandText && commandLine &&
    commandText.replace(/\s+/g, " ").trim().startsWith(commandLine[2].replace(/\.\.\.$/, ""))
  ) {
    outputText = `${commandLine[1]}${commandText}\n\n${outputText.slice(commandLine[0].length)}`;
  }

  const actionButtons = [];
  actionButtons.push(
    createActionButton("detail", "", () =>
      stepDetailStore.showStepDetail(
        buildDetailPayload(arguments[0], { headerLabels, content: outputText }),
      ),
    ),
  );
  if (commandText.trim()) {
    actionButtons.push(
      createActionButton("copy", "Command", () => copyToClipboard(commandText)),
    );
  }
  if (outputText.trim()) {
    actionButtons.push(
      createActionButton("copy", "Output", () => copyToClipboard(outputText)),
    );
  }
  const stepData = drawProcessStep({
    id,
    title,
    code: "EXE",
    classes: undefined,
    kvps: displayKvps,
    content,
    contentClasses: ["terminal-output"],
    actionButtons,
    log: arguments[0],
  });

  return stepData;
}

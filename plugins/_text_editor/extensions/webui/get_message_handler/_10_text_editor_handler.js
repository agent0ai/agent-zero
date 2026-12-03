/**
 * Custom handler for text_editor tool messages
 * Uses drawProcessStep with code='TXT' (cyan)
 * Hides _tool_name from display to keep the step clean.
 */
import {
  buildDetailPayload,
  cleanStepTitle,
  drawProcessStep,
} from "/js/messages.js";
import { store as stepDetailStore } from "/components/modals/process-step-detail/step-detail-store.js";
import { ttsService } from "/js/tts-service.js";
import {
  copyToClipboard,
  createActionButton,
} from "/components/messages/action-buttons/simple-action-buttons.js";

export default function (extData) {
  if (extData.type !== "text_editor" &&
      !["text_editor", "text_editor_remote"].includes(extData.tool_name)) return;

  extData.handler = function ({ id, content, kvps, heading, timestamp, agentno = 0, ...rest }) {
    const title = cleanStepTitle(heading);
    const displayKvps = { ...kvps };
    for (const key of ["_tool_name", "content", "old_text", "new_text", "edits", "patch_text"]) {
      delete displayKvps[key];
    }

    const contentText = String(content ?? "");
    const actionButtons = contentText.trim()
      ? [
          createActionButton("detail", "", () =>
            stepDetailStore.showStepDetail(
              buildDetailPayload(arguments[0], { headerLabels: [] })
            )
          ),
          createActionButton("copy", "", () => copyToClipboard(contentText)),
          createActionButton("speak", "", () => ttsService.speak(contentText)),
        ]
      : [
          createActionButton("detail", "", () =>
            stepDetailStore.showStepDetail(
              buildDetailPayload(arguments[0], { headerLabels: [] })
            )
          ),
        ];

    return drawProcessStep({
      id,
      title,
      code: "TXT",
      classes: ["TXT"],
      kvps: displayKvps,
      content: editorResult(contentText, kvps || {}),
      actionButtons,
      log: arguments[0],
    });
  };
}

function editorResult(content, { action, path, old_text, new_text, content: writtenText }) {
  if (typeof path !== "string" || !path || !content) return content;
  const header = content.split("\n", 1)[0];
  // Local replies can use an absolute path even if the argument was relative.
  const result = header.startsWith(path + " ") ? header.slice(path.length + 1)
    : header.match(/^(?:[A-Za-z]:)?[/\\].*? (\d+ lines\b.*|(?:written|patched) \d+ .*)$/)?.[1];
  if (!result) return content;

  if (action === "read") {
    const total = result.match(/^(\d+) lines\b/)?.[1];
    if (total === undefined) return content;
    const excerpt = content.match(/\n>>>\n([\s\S]*?)\n<<</)?.[1] || "";
    const rows = [...excerpt.matchAll(/^(\d+) /gm)];
    const first = rows[0]?.[1];
    const last = rows.at(-1)?.[1];
    if (first && (first !== "1" || last !== total)) {
      return first === last ? "Line " + first + " of " + total
        : "Lines " + first + "–" + last + " of " + total;
    }
    return total + (total === "1" ? " line" : " lines");
  }
  if (action === "write" && result.startsWith("written")) {
    let lines = result.match(/^written (\d+) lines\b/)?.[1];
    if (lines === undefined && result.startsWith("written in ") && typeof writtenText === "string" &&
        !/<< \d+ Characters hidden >>/.test(writtenText)) {
      lines = String(writtenText.match(/[^\n]*\n|[^\n]+$/g)?.length ?? 0);
    }
    if (lines !== undefined) return lines + (lines === "1" ? " line written" : " lines written");
  }
  if (action === "patch" && result.startsWith("patched")) {
    if (typeof old_text === "string" && typeof new_text === "string" &&
        old_text && new_text && old_text !== new_text &&
        !/[\r\n]|<< \d+ Characters hidden >>/.test(old_text + new_text)) {
      return "−1 / +1 line";
    }
    const edits = result.match(/^patched (\d+) edits? applied\b/)?.[1];
    if (edits !== undefined) return edits + (edits === "1" ? " edit applied" : " edits applied");
  }
  return header;
}

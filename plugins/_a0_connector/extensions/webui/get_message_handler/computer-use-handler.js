import { drawMessageToolSimple } from "/js/messages.js";

const SCREEN_NOTE = /\s*(?:Current|Latest) screen attached:[\s\S]*$/;
const SESSION = /^Computer-use session started: session_id=\S+ size=(\S+?)(?:, backend=([^,.\n]+))?(?:[,.][^\n]*)?$/m;
const WINDOWS = /^Computer-use native window list: (\d+) window/;
const LINE_LIMIT = 160;

export default async function registerComputerUseHandler(extData) {
  if (extData?.type === "computer_use_remote") {
    extData.handler = (log) => {
      const { screenshot, session_id, ...displayKvps } = log.kvps || {};
      if (screenshot) displayKvps.Screenshot = screenshot;
      return drawMessageToolSimple({ ...log, code: "DSK", displayKvps }, summarize(log.content));
    };
  }
}

// The agent reads the full result; the card keeps one line per outcome and View details keeps the rest.
function summarize(content) {
  const lines = String(content ?? "")
    .replace(SCREEN_NOTE, "")
    .replace(SESSION, (_, size, backend) => `Session started, ${size}${backend ? `, ${backend}` : ""}`)
    .trim()
    .split("\n");
  const session = lines[0].startsWith("Session started") ? [lines.shift()] : [];
  const first = lines[0] ?? "";
  const windows = first.match(WINDOWS)?.[1];
  const result = windows ? `${windows} ${windows === "1" ? "window" : "windows"}` : first;
  return [...session, result]
    .filter(Boolean)
    .map(line => (line.length > LINE_LIMIT ? `${line.slice(0, LINE_LIMIT).trimEnd()}…` : line))
    .join("\n");
}

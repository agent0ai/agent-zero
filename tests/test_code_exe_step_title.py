import json
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HANDLER = ROOT / "plugins/_code_execution/extensions/webui/get_message_handler/code-exe-handler.js"


def _shipped_title_expression():
    source = HANDLER.read_text(encoding="utf-8")
    match = re.search(r"^\s*title = (`\[\$\{destination\}.*?`);$", source, re.MULTILINE)
    assert match, "shared title expression not found in the code execution handler"
    return match.group(1)


def test_code_execution_title_uses_the_destination_session_prefix():
    expression = _shipped_title_expression()
    cases = [
        ({"runtime": "terminal", "destination": "local", "session": 1042}, "echo hi"),
        ({"runtime": "terminal"}, "pwd"),
        ({"runtime": "python", "destination": "default", "session": 0}, "print(1)"),
    ]
    script = (
        f"const render = (kvps, commandText) => {{ const destination = kvps.destination || 'default'; return {expression}; }};"
        f"const cases = {json.dumps(cases)};"
        "process.stdout.write(JSON.stringify(cases.map(([kvps, command]) => render(kvps, command))));"
    )

    result = subprocess.run(
        ["node", "-e", script], capture_output=True, text=True, check=True,
    )

    assert json.loads(result.stdout) == [
        "[local/1042] terminal> echo hi",
        "[default/0] terminal> pwd",
        "[default/0] python> print(1)",
    ]

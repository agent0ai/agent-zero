import json
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "webui" / "js" / "messages.js"


def _shipped_helper():
    source = SOURCE.read_text(encoding="utf-8")
    match = re.search(r"^export function missingToolTitle\(.*?^}\n", source, re.MULTILINE | re.DOTALL)
    assert match, "missingToolTitle helper not found in messages.js"
    return match.group(0).replace("export ", "", 1)


def test_missing_tool_title_uses_the_short_and_legacy_notices():
    helper = _shipped_helper()
    cases = [
        ("missing_tool", "Tool missing_tool not found or could not be initialized"),
        ("docs_read_page", "Tool docs_read_page not found. Available tools: catalog"),
        ("docs.read_page", "Tool docs_read_page not found or could not be initialized"),
        ("tool_name", "Using tool 'tool_name'"),
        ("tool_name", "Tool is not found here"),
        ("", "Tool missing_tool not found or could not be initialized"),
    ]
    script = (
        f"{helper}"
        f"const cases = {json.dumps(cases)};"
        "process.stdout.write(JSON.stringify(cases.map(([name, content]) => missingToolTitle(name, content))));"
    )

    result = subprocess.run(
        ["node", "-e", script], capture_output=True, text=True, check=True,
    )

    assert json.loads(result.stdout) == [
        "Tool not found - 'missing_tool'",
        "Tool not found - 'docs_read_page'",
        "Tool not found - 'docs.read_page'",
        "",
        "",
        "",
    ]


def test_both_renderers_share_the_missing_tool_title():
    source = SOURCE.read_text(encoding="utf-8")

    assert "const title = missingToolTitle(kvps?._tool_name, content) || cleanStepTitle(heading);" in source
    assert "const title = missingTitle || cleanStepTitle(heading);" in source

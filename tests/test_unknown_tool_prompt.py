import asyncio
from pathlib import Path

from tools.unknown import Unknown

ROOT = Path(__file__).resolve().parents[1]


class _Agent:
    def read_prompt(self, file, **kwargs):
        text = (ROOT / "prompts" / file).read_text(encoding="utf-8")
        for key, value in kwargs.items():
            text = text.replace("{{" + key + "}}", str(value))
        return text


def test_unknown_tool_reports_only_the_tool_name():
    tool = Unknown(agent=_Agent(), name="missing_tool", method=None, args={}, message="", loop_data=None)

    response = asyncio.run(tool.execute())

    assert response.message == "Tool missing_tool not found or could not be initialized"
    assert response.break_loop is False


def test_unknown_tool_never_builds_the_tool_catalog():
    source = (ROOT / "tools" / "unknown.py").read_text(encoding="utf-8")

    assert "build_tools_prompt" not in source
    assert "tools_prompt" not in source

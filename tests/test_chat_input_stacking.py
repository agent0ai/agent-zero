import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _rule(path: str, selector: str) -> str:
    css = (ROOT / path).read_text(encoding="utf-8")
    return re.search(re.escape(selector) + r"\s*\{([^}]*)\}", css).group(1)


def test_progress_box_confines_strip_menus_below_right_canvas():
    rule = _rule("webui/components/chat/input/progress.html", "#progress-bar-box")
    canvas = _rule("webui/components/canvas/right-canvas.css", ".right-canvas")
    z = int(re.search(r"z-index:\s*(\d+)", rule).group(1))
    assert "position: relative" in rule
    assert z < int(re.search(r"z-index:\s*(\d+)", canvas).group(1))

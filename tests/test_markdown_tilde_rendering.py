import json
from pathlib import Path
import subprocess


PROJECT_ROOT = Path(__file__).resolve().parents[1]


def read(*parts: str) -> str:
    return PROJECT_ROOT.joinpath(*parts).read_text(encoding="utf-8")


def extract_js_function(source: str, name: str) -> str:
    start = source.find(f"function {name}(")
    if start < 0:
        raise AssertionError(f"Could not find JavaScript function: {name}")
    brace = source.find("{", start)
    depth = 0
    index = brace
    while index < len(source):
        if source[index] == "{":
            depth += 1
        elif source[index] == "}":
            depth -= 1
            if depth == 0:
                return source[start : index + 1]
        index += 1
    raise AssertionError(f"Could not find complete JavaScript function: {name}")


def run_node(script: str) -> str:
    return subprocess.run(
        ["node", "--input-type=module", "--eval", script],
        capture_output=True,
        text=True,
        timeout=60,
        check=True,
    ).stdout


def test_safe_markdown_pins_double_tilde_strikethrough() -> None:
    safe = read("webui", "js", "safe-markdown.js")

    assert "function forceDoubleTildeStrikethrough(markedInstance)" in safe
    assert "forceDoubleTildeStrikethrough(marked);" in safe
    assert "/^~~(?=" in safe


def test_single_tildes_render_literally_and_double_tildes_strike() -> None:
    safe = read("webui", "js", "safe-markdown.js")
    override = extract_js_function(safe, "forceDoubleTildeStrikethrough")
    vendor = PROJECT_ROOT / "webui" / "vendor" / "marked" / "marked.esm.js"

    script = f"""
import {{ marked }} from {str(vendor)!r};
{override}
forceDoubleTildeStrikethrough(marked);
const sentence = marked.parse(
  "Plugin saves ~66 ms per warm turn. On a 3-10 s turn that's **~1-2% end-to-end**.",
  {{ breaks: true }},
);
const strike = marked.parse("~~removed~~", {{ breaks: true }});
console.log(JSON.stringify({{ sentence, strike }}));
"""

    result = __import__("json").loads(run_node(script))

    assert "~66 ms" in result["sentence"]
    assert "~1-2%" in result["sentence"]
    assert "<strong>~1-2% end-to-end</strong>" in result["sentence"]
    assert "<del>" not in result["sentence"]
    assert "<del>removed</del>" in result["strike"]


def test_path_rewrites_skip_fenced_and_inline_code() -> None:
    source = read("webui", "js", "messages.js")
    functions = "\n".join(
        extract_js_function(source, name)
        for name in ("replaceOutsideCode", "convertImgFilePaths", "convertFilePaths")
    )
    vendor = PROJECT_ROOT / "webui" / "vendor" / "marked" / "marked.esm.js"
    markdown = (
        "See [notes](file:///tmp/notes.txt) and ![chart](img:///tmp/chart.png).\n\n"
        "```text\nfile:///tmp/example.txt\nimg:///tmp/example.png\n```\n\n"
        "~~~\nfile:///tmp/tilde.txt\n~~~\n\n"
        "Inline `img:///tmp/inline.png` stays literal."
    )
    script = f"""
import {{ marked }} from {str(vendor)!r};
{functions}
const html = marked.parse(convertFilePaths(convertImgFilePaths({markdown!r})), {{ breaks: true }});
console.log(JSON.stringify(html));
"""
    html = json.loads(run_node(script))

    assert 'href="/api/download_work_dir_file?path=/tmp/notes.txt"' in html
    assert 'src="/api/image_get?path=/tmp/chart.png"' in html
    assert "file:///tmp/example.txt\nimg:///tmp/example.png" in html
    assert "file:///tmp/tilde.txt" in html
    assert "<code>img:///tmp/inline.png</code>" in html
    assert html.count("/api/") == 2


def test_absolute_path_links_use_download_api() -> None:
    source = read("webui", "js", "messages.js")
    functions = "\n".join(
        extract_js_function(source, name)
        for name in ("replaceOutsideCode", "convertImgFilePaths", "convertFilePaths")
    )
    vendor = PROJECT_ROOT / "webui" / "vendor" / "marked" / "marked.esm.js"
    markdown = (
        "[report](/a0/usr/workdir/My%20report.md) "
        "[`/a0/usr/notes.md`](/a0/usr/notes.md) "
        "[api](/api/image_get?path=/tmp/a.png) ![chart](img:///tmp/chart.png) "
        "[cdn](//example.com/x) [web](https://example.com/a) "
        "`[literal](/tmp/literal.md)`"
    )
    script = f"""
import {{ marked }} from {str(vendor)!r};
{functions}
const html = marked.parse(convertFilePaths(convertImgFilePaths({markdown!r})), {{ breaks: true }});
console.log(JSON.stringify(html));
"""
    html = json.loads(run_node(script))

    assert 'href="/api/download_work_dir_file?path=/a0/usr/workdir/My%20report.md"' in html
    assert 'href="/api/download_work_dir_file?path=/a0/usr/notes.md"><code>/a0/usr/notes.md</code>' in html
    assert 'href="/api/image_get?path=/tmp/a.png"' in html
    assert 'src="/api/image_get?path=/tmp/chart.png"' in html
    assert 'href="//example.com/x"' in html
    assert 'href="https://example.com/a"' in html
    assert "<code>[literal](/tmp/literal.md)</code>" in html
    assert html.count("download_work_dir_file") == 2

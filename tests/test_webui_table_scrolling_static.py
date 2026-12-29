from pathlib import Path
import re


PROJECT_ROOT = Path(__file__).resolve().parents[1]
MESSAGES_CSS = (PROJECT_ROOT / "webui" / "css" / "messages.css").read_text(encoding="utf-8")
MESSAGES_JS = (PROJECT_ROOT / "webui" / "js" / "messages.js").read_text(encoding="utf-8")
WRAP = ".message-body .message-markdown-table-wrap"


def css_rule(selector: str) -> str:
    match = re.search(rf"(?m)^{re.escape(selector)} \{{\n(.*?)^\}}", MESSAGES_CSS, re.S)
    assert match, f"missing rule: {selector}"
    return match.group(1)


def test_message_table_wrapper_is_a_bounded_two_axis_scroll_box():
    wrapper = css_rule(WRAP)

    assert "overflow: auto;" in wrapper
    assert "max-height: 70vh;" in wrapper
    assert "width: fit-content;" in wrapper
    assert "overscroll-behavior-x: contain;" in wrapper


def test_message_table_header_sticks_inside_the_wrapper():
    table = css_rule(f"{WRAP} table")
    header = css_rule(f"{WRAP} thead th")

    # overflow: hidden on the table would capture the sticky header.
    assert "overflow: clip;" in table
    assert "border-collapse: separate;" in table
    assert "position: sticky;" in header
    assert "var(--color-chat-background)" in header


def test_markdown_rerender_restores_scroll_box_offsets():
    start = MESSAGES_JS.index("function renderStandaloneMessageContent(")
    body = MESSAGES_JS[start:MESSAGES_JS.index("\nfunction estimateKvpTextSize", start)]

    capture = body.index("scrollOffsets = [...contentDiv.querySelectorAll(scrollBoxes)]")
    replace = body.index("contentDiv.innerHTML = processedContent")
    rewrap = body.index("adjustMarkdownRender(contentDiv)")
    restore = body.index("el.scrollTo(left, top)")

    assert capture < replace < rewrap < restore
    assert '".message-markdown-table-wrap, .code-block-wrapper"' in body

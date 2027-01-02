from __future__ import annotations

import json
import sys
import threading
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from helpers.dirty_json import DirtyJson
from helpers.extract_tools import extract_tool_request, json_parse_dirty


@pytest.mark.parametrize(
    ("payload", "expected"),
    [
        (
            '{"tool_name":"x","tool_args":{}}',
            {"tool_name": "x", "tool_args": {}},
        ),
        ("[1, 2, 3]", [1, 2, 3]),
    ],
)
def test_completed_true_when_root_is_explicitly_closed(payload, expected) -> None:
    parser = DirtyJson()

    assert parser.parse(payload) == expected
    assert parser.completed is True


def test_completed_false_when_root_hits_eof_before_closing() -> None:
    parser = DirtyJson()

    assert parser.parse('{"tool_name":"x","tool_args":{}') == {
        "tool_name": "x",
        "tool_args": {},
    }
    assert parser.completed is False


def test_completed_remains_true_after_trailing_content() -> None:
    parser = DirtyJson()

    assert parser.feed('{"tool_name":"x","tool_args":{}}') == {
        "tool_name": "x",
        "tool_args": {},
    }
    assert parser.completed is True

    assert parser.feed(" trailing noise") == {
        "tool_name": "x",
        "tool_args": {},
    }

    assert parser.completed is True


def test_value_keeps_unescaped_markdown_quotes_until_structural_delimiter() -> None:
    payload = (
        "{\n"
        '    "tool_name": "response",\n'
        '    "tool_args": {\n'
        '        "text": "The rule:\\n\\n> *"'
        'Create a child AGENTS.md when a folder becomes a boundary."'
        '*\\n\\nAdding `css/AGENTS.md` that says *"'
        'this folder contains CSS"'
        '* is duplication."\n'
        "    }\n"
        "}"
    )

    parsed = DirtyJson.parse_string(payload)

    assert parsed["tool_args"] == {
        "text": (
            "The rule:\n\n"
            '> *"Create a child AGENTS.md when a folder becomes a boundary."*\n\n'
            'Adding `css/AGENTS.md` that says *"this folder contains CSS"* is duplication.'
        )
    }


def test_value_keeps_unescaped_quotes_on_single_line() -> None:
    parsed = DirtyJson.parse_string(
        '{"text":"He said "hello" before closing","ok":true}'
    )

    assert parsed == {"text": 'He said "hello" before closing', "ok": True}


def test_value_can_still_end_before_quoted_key_when_comma_is_missing() -> None:
    parsed = DirtyJson.parse_string('{"first":"one" "second":"two"}')

    assert parsed == {"first": "one", "second": "two"}


@pytest.mark.parametrize(
    "pair",
    [
        pytest.param("\\ud83c\\udf78", id="lower"),
        pytest.param("\\uD83C\\uDF78", id="upper"),
        pytest.param("\\ud800\\udc00", id="first-supplementary"),
        pytest.param("\\udbff\\udfff", id="last-supplementary"),
    ],
)
@pytest.mark.parametrize(
    "template",
    ["{} cheers", "cheers {} cheers", "cheers {}"],
    ids=["start", "middle", "end"],
)
def test_escaped_surrogate_pair_decodes_like_json_loads(pair, template) -> None:
    payload = '{"text": "' + template.format(pair) + '"}'

    parsed = DirtyJson.parse_string(payload)

    assert parsed == json.loads(payload)
    parsed["text"].encode("utf-8")  # must not raise "surrogates not allowed"


@pytest.mark.parametrize(
    ("payload", "expected"),
    [
        pytest.param('{"text": "a\\ud83cb"}', "a\ufffdb", id="lone-high"),
        pytest.param('{"text": "a\\udf78b"}', "a\ufffdb", id="lone-low"),
        pytest.param(
            '{"text": "a\\ud83c\\u0041b"}', "a\ufffdAb", id="high-then-bmp-escape"
        ),
        pytest.param(
            '{"text": "a\\ud83c\\ud83c\\udf78"}',
            "a\ufffd\U0001f378",
            id="high-then-pair",
        ),
        pytest.param(
            '{"text": "\\ud83c\\udf\uff17\uff18"}',
            "\ufffd\ufffd",
            id="high-then-fullwidth-digits",
        ),
        pytest.param('{"text": "a\\ud83c', "a\ufffd", id="unterminated-high"),
    ],
)
def test_unpaired_escaped_surrogate_becomes_replacement_character(
    payload, expected
) -> None:
    # json.loads keeps lone surrogates, but they cannot be encoded as UTF-8.
    assert DirtyJson.parse_string(payload) == {"text": expected}


@pytest.mark.parametrize(
    ("payload", "expected"),
    [
        pytest.param('{"text": "caf\\u00e9 \\u2713"}', "caf\u00e9 \u2713", id="bmp"),
        pytest.param('{"text": "a\\uZZZZb"}', "a\\uZZZZb", id="invalid-hex"),
    ],
)
def test_bmp_and_invalid_unicode_escapes_are_unchanged(payload, expected) -> None:
    assert DirtyJson.parse_string(payload) == {"text": expected}


@pytest.mark.parametrize(
    "parse",
    [extract_tool_request, json_parse_dirty],
    ids=["extract_tool_request", "json_parse_dirty"],
)
def test_tool_envelope_with_escaped_emoji_parses_like_json_loads(parse) -> None:
    envelope = json.dumps(
        {
            "thoughts": ["Print a cocktail emoji."],
            "headline": "Printing an emoji",
            "tool_name": "code_execution_tool",
            "tool_args": {
                "runtime": "python",
                "session": 0,
                "reset": False,
                "code": "print('\U0001f378')",
            },
        }
    )
    # json.dumps escapes the emoji as a UTF-16 surrogate pair.
    assert "\\ud83c\\udf78" in envelope

    parsed = parse(envelope)

    assert parsed == json.loads(envelope)
    parsed["tool_args"]["code"].encode("utf-8")  # must not raise


@pytest.mark.parametrize(
    ("payload", "expected"),
    [
        ("[foo, bar, baz]", ["foo", "bar", "baz"]),
        ('[foo, "bar"]', ["foo", "bar"]),
        ('["foo", bar]', ["foo", "bar"]),
        ("[foo]", ["foo"]),
    ],
)
def test_unquoted_array_elements_are_all_kept(payload, expected) -> None:
    # A bareword element must not consume its own trailing delimiter, which
    # previously truncated the array after the first unquoted value.
    assert DirtyJson.parse_string(payload) == expected


@pytest.mark.parametrize(
    ("payload", "expected"),
    [
        ('{"version": 1.2.3}', {"version": "1.2.3"}),
        (
            '{"tool_name":"x","tool_args":{"date": 2024-01-01, "n": 2}}',
            {"tool_name": "x", "tool_args": {"date": "2024-01-01", "n": 2}},
        ),
        ('{"phone": +1-555-0100}', {"phone": "+1-555-0100"}),
        ('{"sign": -, "ok": true}', {"sign": "-", "ok": True}),
        ("[1.2.3, 4]", ["1.2.3", 4]),
        (
            '{"date": 2024-01-01 /* note */, "n": 2}',
            {"date": "2024-01-01", "n": 2},
        ),
        ('{"v": 1.2.3 // note\n}', {"v": "1.2.3"}),
    ],
)
def test_number_like_bare_value_is_kept_as_text(payload, expected) -> None:
    parser = DirtyJson()

    assert parser.parse(payload) == expected
    assert parser.completed is True


def test_numbers_still_parse_as_numbers() -> None:
    parsed = DirtyJson.parse_string('{"i": -12, "f": 1.5e3, "p": +7}')

    assert parsed == {"i": -12, "f": 1500.0, "p": 7}


@pytest.mark.parametrize(
    ("payload", "expected"),
    [
        (
            '{"thoughts":"First thought.","Second thought."]',
            {"thoughts": "First thought.", "Second thought.": ""},
        ),
        (
            '{"thoughts":"one","two"],"tool_name":"response","tool_args":{"text":"hi"}}',
            {
                "thoughts": "one",
                "two": "",
                "tool_name": "response",
                "tool_args": {"text": "hi"},
            },
        ),
        ('{"a": [1, 2]]}', {"a": [1, 2]}),
        ('{"a": 1 ] ], "b": 2}', {"a": 1, "b": 2}),
        ("{]", {"": ""}),
    ],
)
def test_stray_closing_bracket_in_object_is_skipped(payload, expected) -> None:
    parsed = []
    worker = threading.Thread(
        target=lambda: parsed.append(DirtyJson.parse_string(payload)), daemon=True
    )
    worker.start()
    worker.join(timeout=2)

    assert not worker.is_alive(), "DirtyJson stopped advancing"
    assert parsed == [expected]


@pytest.mark.parametrize(
    ("payload", "expected"),
    [
        pytest.param(r'{"code": "re.findall(r\"\d+\", s)"}', r're.findall(r"\d+", s)', id="regex"),
        pytest.param(r'{"path": "C:\Users\me\docs"}', r"C:\Users\me\docs", id="windows-path"),
        pytest.param(r'{"regex": "^\w+\.txt$"}', r"^\w+\.txt$", id="escaped-dot"),
        pytest.param(r'{"t": "50\% off"}', r"50\% off", id="percent"),
    ],
)
def test_unknown_escape_keeps_backslash_and_character(payload, expected) -> None:
    # json.loads rejects these, so the text comes only from DirtyJson.
    parsed = DirtyJson.parse_string(payload)

    assert list(parsed.values()) == [expected]


@pytest.mark.parametrize(
    "parse",
    [extract_tool_request, json_parse_dirty],
    ids=["extract_tool_request", "json_parse_dirty"],
)
def test_tool_code_with_unescaped_regex_reaches_the_tool_unchanged(parse) -> None:
    envelope = (
        '{"headline": "Counting digits", "tool_name": "code_execution_tool", '
        r'"tool_args": {"runtime": "python", "code": "import re\nprint(re.findall(r\"\d+\", s))"}}'
    )

    parsed = parse(envelope)

    assert parsed["tool_args"]["code"] == 'import re\nprint(re.findall(r"\\d+", s))'


@pytest.mark.parametrize(
    ("payload", "expected"),
    [
        pytest.param(r'{"t": "a\u-b", "n": 1}', {"t": r"a\u-b", "n": 1}, id="no-digits"),
        pytest.param(r'{"t": "x\u12 y", "n": 2}', {"t": r"x\u12 y", "n": 2}, id="two-digits"),
        pytest.param(r'{"t": "a\u12"}', {"t": r"a\u12"}, id="before-closing-quote"),
    ],
)
def test_short_unicode_escape_keeps_rest_of_string(payload, expected) -> None:
    assert DirtyJson.parse_string(payload) == expected

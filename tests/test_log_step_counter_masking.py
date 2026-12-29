import helpers.log as log_module
from helpers.log import Log

ALIAS = "§§secret(PIN)"


class _MaskingSecrets:
    def mask_values(self, text):
        return text.replace("42", ALIAS)


def test_step_counter_survives_masking_while_the_rest_stays_masked(monkeypatch):
    monkeypatch.setattr(log_module, "get_secrets_manager", lambda context=None: _MaskingSecrets())
    log = Log()

    item = log.log(type="agent", step="Reasoning... (42)")

    assert item.kvps["step"] == "Reasoning... (42)"

    item.update(step="Using tool 42... (42)", reasoning="code 42")

    assert item.kvps["step"] == f"Using tool {ALIAS}... (42)"
    assert item.kvps["reasoning"] == f"code {ALIAS}"

    item.update(kvps={"step": "Using 42...", "tool_args": {"code": "42"}})

    assert item.kvps["step"] == f"Using {ALIAS}..."
    assert item.kvps["tool_args"] == {"code": ALIAS}


SPAN_ALIAS = "§§secret" + "(KEY)"


class _SpanningSecrets:
    def mask_values(self, text):
        return text.replace("hunter2 (121)", SPAN_ALIAS)


def test_counter_is_not_kept_when_a_secret_spans_it(monkeypatch):
    monkeypatch.setattr(log_module, "get_secrets_manager", lambda context=None: _SpanningSecrets())
    log = Log()

    item = log.log(type="agent", step="Using tool... hunter2 (121)")

    assert item.kvps["step"] == f"Using tool... {SPAN_ALIAS}"
    assert "hunter2" not in item.kvps["step"]

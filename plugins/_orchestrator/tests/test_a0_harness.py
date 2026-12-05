"""Contract checks for the a0-harness helper, run against a fake harness binary."""
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

PLUGIN_ROOT = Path(__file__).resolve().parents[1]
HELPER = PLUGIN_ROOT / "skills" / "orchestrator" / "scripts" / "a0_harness.py"

FAKE_CLAUDE = r'''#!/usr/bin/env python3
import json, os, sys, time
from pathlib import Path
box = Path(os.environ["FAKE_BOX"])
args = sys.argv[1:]
if args == ["--version"]:
    print("2.1.337 (Claude Code)")
elif args[:2] == ["auth", "status"]:
    print((box / "status.json").read_text())
else:
    with open(box / "runs.log", "a") as log:
        log.write(json.dumps({"argv": args, "task": sys.stdin.read(), "env": sorted(os.environ)}) + "\n")
    for line in (box / "stream.jsonl").read_text().splitlines():
        if line == "SLEEP":
            time.sleep(3)
        else:
            print(line, flush=True)
'''

SUBSCRIPTION = {"loggedIn": True, "authMethod": "claude.ai"}
RESULT = {"type": "result", "subtype": "success", "is_error": False, "result": "done", "session_id": "s-1", "permission_denials": []}
ALLOWED = {"type": "rate_limit_event", "rate_limit_info": {"status": "allowed", "rateLimitType": "five_hour", "resetsAt": 4102444800, "utilization": 0.25}}
REJECTED = {"type": "rate_limit_event", "rate_limit_info": {"status": "rejected", "rateLimitType": "five_hour", "resetsAt": 4102444800}}


class Box:
    """A temp home with a fake `claude` first on PATH."""

    def __init__(self, status=SUBSCRIPTION, stream=(RESULT,)):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.home = self.root / "harness"
        fake = self.root / "bin" / "claude"
        fake.parent.mkdir()
        fake.write_text(FAKE_CLAUDE.replace("#!/usr/bin/env python3", "#!" + sys.executable))
        fake.chmod(0o755)
        (self.root / "status.json").write_text(json.dumps(status))
        self.set_stream(stream)
        self.task = self.root / "task.md"
        self.task.write_text("Refactor the parser.")
        self.env = {
            **os.environ,
            "PATH": f"{fake.parent}{os.pathsep}{os.environ['PATH']}",
            "FAKE_BOX": str(self.root),
            "A0_HARNESS_HOME": str(self.home),
            "CLAUDE_CONFIG_DIR": str(self.root / "claude"),
            "ANTHROPIC_API_KEY": "sk-test",
            "OPENAI_API_KEY": "sk-test",
            "API_KEY_OPENROUTER": "sk-test",
        }

    def set_stream(self, stream):
        lines = [item if isinstance(item, str) else json.dumps(item) for item in stream]
        (self.root / "stream.jsonl").write_text("\n".join(lines) + "\n")

    def helper(self, *args, stdin=None):
        proc = subprocess.run(
            [sys.executable, str(HELPER), *args], env=self.env, input=stdin, capture_output=True, text=True
        )
        json_lines = args[0] != "statusline"  # the status line prints text for Claude Code, not events
        events = [json.loads(line) for line in proc.stdout.splitlines()] if json_lines else []
        return proc.returncode, events, proc.stdout

    def run(self, *extra):
        return self.helper("run", "--workdir", str(self.root), "--task-file", str(self.task), *extra)

    def runs(self):
        log = self.root / "runs.log"
        return [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []

    def snapshot(self):
        path = self.home / "usage" / "claude-code.json"
        return json.loads(path.read_text()) if path.exists() else None

    def close(self):
        self._tmp.cleanup()


def boxed(test):
    def wrapper():
        box = Box()
        try:
            test(box)
        finally:
            box.close()

    wrapper.__name__ = test.__name__
    return wrapper


@boxed
def test_subscription_child_has_no_provider_keys(box):
    code, events, _ = box.run()
    assert code == 0 and events[-1]["ok"] and events[-1]["final_message"] == "done"
    assert events[-1]["session_id"] == "s-1"
    env = box.runs()[0]["env"]
    assert not [name for name in env if name.endswith("_API_KEY") or name.startswith("API_KEY_")]
    assert box.runs()[0]["task"] == "Refactor the parser."


@boxed
def test_api_key_mode_passes_only_the_harness_key(box):
    (box.root / "status.json").write_text(json.dumps({"loggedIn": True, "authMethod": "api_key"}))
    code, _, _ = box.run("--auth-mode", "api_key")
    assert code == 0
    env = box.runs()[0]["env"]
    assert "ANTHROPIC_API_KEY" in env and "OPENAI_API_KEY" not in env and "API_KEY_OPENROUTER" not in env


@boxed
def test_billing_mode_is_never_switched_silently(box):
    (box.root / "status.json").write_text(json.dumps({"loggedIn": True, "authMethod": "api_key"}))
    code, events, _ = box.run()
    assert code == 2 and events[-1]["error"] == "auth_mode_mismatch"
    assert box.runs() == []


@boxed
def test_logged_out_returns_instructions_only(box):
    (box.root / "status.json").write_text(json.dumps({"loggedIn": False, "authMethod": "none"}))
    code, events, _ = box.run()
    assert code == 2
    assert events[-1]["error"] == "not_logged_in" and events[-1]["user_command"] == "claude auth login"
    assert box.runs() == []


@boxed
def test_command_is_printed_and_harness_owns_the_loop(box):
    _, events, _ = box.run("--session", "s-0", "--permission-mode", "acceptEdits")
    command = next(event for event in events if event.get("event") == "command")
    assert command["argv"][1:] == box.runs()[0]["argv"]
    assert command["argv"][1:] == ["-p", "--output-format", "stream-json", "--verbose", "--resume", "s-0", "--permission-mode", "acceptEdits"]
    assert not [arg for arg in command["argv"] if "system-prompt" in arg or "skip-permissions" in arg]
    _, events, _ = box.run()
    assert "--permission-mode" not in next(e for e in events if e.get("event") == "command")["argv"]


@boxed
def test_rejected_limit_stops_without_retry(box):
    box.set_stream([REJECTED, "SLEEP", RESULT])
    started = time.time()
    code, events, _ = box.run()
    assert code == 3 and time.time() - started < 2.5
    result = events[-1]
    assert result["error"] == "rate_limited" and result["resets_at"] == 4102444800 and not result["ok"]
    assert "do not switch accounts" in result["message"]
    assert len(box.runs()) == 1


@boxed
def test_stdout_is_json_lines_and_rate_limit_events_are_optional(box):
    box.set_stream([{"type": "system", "subtype": "init", "session_id": "s-1"}, ALLOWED, RESULT])
    _, with_events, raw = box.run()
    assert all(json.loads(line) for line in raw.splitlines())
    assert box.snapshot()["windows"]["five_hour"]["used_percentage"] == 25.0
    assert box.snapshot()["windows"]["five_hour"]["source"] == "rate_limit_event"

    (box.home / "usage" / "claude-code.json").unlink()
    box.set_stream([{"type": "system", "subtype": "init", "session_id": "s-1"}, RESULT])
    _, without_events, _ = box.run()
    assert box.snapshot() is None
    assert {**with_events[-1], "rate_limit": None} == without_events[-1]

    without_utilization = {"type": "rate_limit_event", "rate_limit_info": {"status": "allowed", "rateLimitType": "five_hour", "resetsAt": 4102444800}}
    box.set_stream([without_utilization, RESULT])
    box.run()
    assert box.snapshot() is None


@boxed
def test_concurrency_cap_and_cancel(box):
    box.set_stream(["SLEEP", RESULT])
    first = subprocess.Popen(
        [sys.executable, str(HELPER), "run", "--quiet", "--workdir", str(box.root), "--task-file", str(box.task)],
        env=box.env, stdout=subprocess.PIPE, text=True,
    )
    try:
        deadline = time.time() + 5
        while not box.runs() and time.time() < deadline:
            time.sleep(0.05)
        code, events, _ = box.run()
        assert code == 4 and events[-1]["error"] == "busy"
        _, status, _ = box.helper("status")
        assert len(status[0]["running"]) == 1
        _, cancelled, _ = box.helper("cancel")
        assert len(cancelled[0]["stopped"]) == 1
        assert first.wait(timeout=5) == 1
    finally:
        first.kill()
    assert box.helper("status")[1][0]["running"] == []


STATUSLINE_INPUT = {
    "version": "2.1.337",
    "session_id": "must-not-be-stored",
    "cost": {"total_cost_usd": 1.5},
    "rate_limits": {"five_hour": {"used_percentage": 23.5, "resets_at": 1796480000}},
}


@boxed
def test_statusline_snapshot_stores_only_documented_fields(box):
    code, _, raw = box.helper("statusline", stdin=json.dumps(STATUSLINE_INPUT))
    assert code == 0 and raw.strip() == "5h 76% left"
    snapshot = box.snapshot()
    assert snapshot.pop("captured_at") > 0
    assert snapshot == {
        "schema_version": 1,
        "harness": "claude-code",
        "source": "statusline",
        "harness_version": "2.1.337",
        "windows": {"five_hour": {"used_percentage": 23.5, "resets_at": 1796480000}},
    }
    box.snapshot_path = box.home / "usage" / "claude-code.json"
    box.snapshot_path.unlink()
    assert box.helper("statusline", stdin=json.dumps({"version": "2.1.337"}))[0] == 0
    assert box.snapshot() is None
    assert box.helper("statusline", stdin="not json")[0] == 0


def _install_roundtrip(box, original):
    settings = box.root / "claude" / "settings.json"
    if original is not None:
        settings.parent.mkdir()
        settings.write_bytes(original)
    _, preview, _ = box.helper("statusline-install")
    assert preview[0]["applied"] is False and preview[0]["after"]["command"].endswith("statusline")
    assert (settings.read_bytes() if settings.exists() else None) == original
    assert box.helper("statusline-install", "--yes")[1][0]["applied"] is True
    assert json.loads(settings.read_text())["statusLine"] == preview[0]["after"]
    return settings


@boxed
def test_statusline_install_is_reversible_without_existing_settings(box):
    settings = _install_roundtrip(box, None)
    assert box.helper("statusline-uninstall")[1][0]["restored"] == "exact"
    assert not settings.exists()


@boxed
def test_statusline_install_chains_and_restores_existing_command(box):
    original = b'{\n    "model": "opus",\n    "statusLine": {"type": "command", "command": "tr a-z A-Z"}\n}'
    settings = _install_roundtrip(box, original)
    _, _, raw = box.helper("statusline", stdin=json.dumps(STATUSLINE_INPUT))
    assert raw == json.dumps(STATUSLINE_INPUT).upper()
    assert box.snapshot()["windows"]["five_hour"]["used_percentage"] == 23.5
    assert box.helper("statusline-uninstall")[1][0]["restored"] == "exact"
    assert settings.read_bytes() == original


@boxed
def test_statusline_uninstall_keeps_later_user_edits(box):
    settings = _install_roundtrip(box, b'{"statusLine": {"type": "command", "command": "true"}}')
    edited = json.loads(settings.read_text())
    edited["model"] = "sonnet"
    settings.write_text(json.dumps(edited))
    assert box.helper("statusline-uninstall")[1][0]["restored"] == "status_line_only"
    assert json.loads(settings.read_text()) == {"statusLine": {"type": "command", "command": "true"}, "model": "sonnet"}


FORBIDDEN = (
    ".credentials.json",
    "Claude Code-credentials",
    "CLAUDE_CODE_OAUTH_TOKEN",
    "claudeAiOauth",
    "api.anthropic.com",
    "anthropic-beta",
    "User-Agent",
)


def test_claude_path_has_no_credential_access_or_vendor_http():
    code = [HELPER, PLUGIN_ROOT / "helpers" / "adapters" / "claude.py", PLUGIN_ROOT / "helpers" / "usage.py"]
    for path in code:
        text = path.read_text()
        assert not [token for token in FORBIDDEN if token in text], path
        assert "urllib" not in text and "requests" not in text and "http.client" not in text, path
    for path in (PLUGIN_ROOT / "skills" / "orchestrator" / "SKILL.md", PLUGIN_ROOT / "skills" / "orchestrator" / "references" / "claude.md"):
        for line in path.read_text().splitlines():
            if any(token in line for token in FORBIDDEN):
                assert "never" in line.lower() or "do not" in line.lower(), line


if __name__ == "__main__":
    for name, test in sorted(globals().items()):
        if name.startswith("test_") and callable(test):
            test()
            print("ok", name)

import importlib.util
import sys
from pathlib import Path

_SCRIPT = Path(__file__).parents[1] / "skills" / "acp-agents" / "scripts" / "acp_agent.py"
_spec = importlib.util.spec_from_file_location("acp_agent", _SCRIPT)
acp_agent = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(acp_agent)

_FAKE_AGENT = r'''
import json, os, sys

def send(**msg):
    print(json.dumps({"jsonrpc": "2.0", **msg}), flush=True)

def ask(id, kind, path):
    call = {"toolCallId": id, "title": "Working", "kind": kind, "locations": [{"path": path}]}
    send(method="session/update", params={"sessionId": "s1", "update": {"sessionUpdate": "tool_call", **call}})
    send(id=id, method="session/request_permission", params={"sessionId": "s1", "toolCall": {"toolCallId": id},
        "options": [{"optionId": "yes", "name": "Allow", "kind": "allow_once"}, {"optionId": "no", "name": "Reject", "kind": "reject_once"}]})
    outcome = json.loads(sys.stdin.readline())["result"]["outcome"].get("optionId", "cancelled")
    done = {"toolCallId": id, "title": f"{kind}\n {path}", "status": "completed"}
    send(method="session/update", params={"sessionId": "s1", "update": {"sessionUpdate": "tool_call_update", **done}})
    return outcome

for line in sys.stdin:
    msg = json.loads(line)
    method, params = msg["method"], msg.get("params") or {}
    if method == "initialize":
        send(id=msg["id"], result={"protocolVersion": 1, "agentCapabilities": {"loadSession": True}})
    elif method == "session/new":
        send(id=msg["id"], result={"sessionId": "s1"})
    elif method == "session/load":
        send(method="session/update", params={"sessionId": "s1", "update": {"sessionUpdate": "agent_message_chunk", "content": {"type": "text", "text": "old reply"}}})
        send(id=msg["id"], result={})
    elif method == "session/prompt":
        if os.environ.get("FAKE_AUTH"):
            send(id=msg["id"], error={"code": -32000, "message": "Authentication required"})
            continue
        decisions = [ask("p1", "edit", "a.py"), ask("p2", "edit", "/etc/passwd"), ask("p3", "execute", "a.py")]
        text = params["prompt"][0]["text"]
        send(method="session/update", params={"sessionId": "s1", "update": {"sessionUpdate": "agent_message_chunk", "content": {"type": "text", "text": f"{text} -> {decisions}"}}})
        send(id=msg["id"], result={"stopReason": "end_turn"})
'''


def _run(tmp_path, capsys, **kwargs):
    script = tmp_path / "fake_agent.py"
    script.write_text(_FAKE_AGENT)
    acp_agent.run("fake", "fix it", cwd=str(tmp_path), command=[sys.executable, str(script)], **kwargs)
    return capsys.readouterr().out


def test_delegation_applies_the_policy_and_continues_sessions(tmp_path, capsys):
    first = _run(tmp_path, capsys, permissions="edits")
    again = _run(tmp_path, capsys, session="s1")

    assert "· edit a.py\n" in first and "Working" not in first and "\n\nfix it -> ['yes', 'no', 'no']" in first
    assert first.rstrip().endswith("[fake session s1, stop reason: end_turn]")
    assert "fix it -> ['yes', 'yes', 'yes']" in again and "old reply" not in again


def test_sign_in_and_missing_agents_are_reported(tmp_path, capsys):
    assert "needs a sign-in" in _run(tmp_path, capsys, env={"FAKE_AUTH": "1"})

    acp_agent.run("ghost", "hi")
    acp_agent.run("x", "hi", command=["definitely-not-installed-acp"])
    out = capsys.readouterr().out
    assert "Unknown agent 'ghost'" in out and "definitely-not-installed-acp is not installed" in out


def test_login_shell_path_survives_rc_banners(tmp_path, monkeypatch):
    shell = tmp_path / "shell"
    shell.write_text('#!/bin/sh\necho "welcome banner"\nPATH=/from/rc/bin\neval "$2"\n')
    shell.chmod(0o755)
    monkeypatch.setenv("SHELL", str(shell))

    assert acp_agent._login_path() == "/from/rc/bin"

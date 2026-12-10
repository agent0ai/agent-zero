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

    assert first == (
        f"fake · {tmp_path}\n\n· edit a.py\n· edit /etc/passwd\n· execute a.py\n\n"
        "fix it -> ['yes', 'no', 'no']\n\n[fake session s1, stop reason: end_turn]\n"
    )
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


def test_delegation_steps_are_titled_after_the_agent_and_its_task():
    from plugins._a0_acp.helpers.agent_steps import delegation_title

    include = "§§include(/a0/plugins/_a0_acp/skills/acp-agents/scripts/acp_agent.py)\n\n"
    assert delegation_title(include + 'run("claude", """Fix the\n parser.""", cwd="/p")') == "Claude Code: Fix the parser."
    assert delegation_title(include + "with open(f) as w:\n    run('goose', message=brief, command=['goose', 'acp'])") == "goose"
    assert delegation_title(include + "print(1)") == "" == delegation_title(include + "run(")


def test_a_running_delegation_logs_its_actions_and_messages_as_steps():
    from types import SimpleNamespace

    from helpers.log import Log
    from plugins._a0_acp.helpers import agent_steps

    log = Log()
    context = SimpleNamespace(data={}, log=log)

    def call(**args):
        tool = SimpleNamespace(args=args, agent=SimpleNamespace(context=context))
        tool.log = log.log(type="code_exe", kvps=args)
        return tool

    def steps():
        return [(item.type, item.heading, item.content) for item in log.logs if item.type.startswith("acp_")]

    run = call(runtime="python", destination="host", session=4, code='§§include(/a0/x/acp_agent.py)\nrun("codex", "Fix it")')
    agent_steps.follow(run, "Codex · /stale")
    assert steps() == []

    agent_steps.begin(run)
    assert run.log.kvps["title"] == "Codex: Fix it"
    agent_steps.follow(run, "Codex · /repo\n\nReading the par")
    agent_steps.follow(run, "Codex · /repo\n\nReading the parser.\n\n· Read parser.py\n· Edit parser.py")
    assert steps() == [("acp_message", "Reading the parser.", "Reading the parser."), ("acp_action", "Read parser.py", ""), ("acp_action", "Edit parser.py", "")]

    poll = call(runtime="output", destination="host", session=4)
    agent_steps.begin(poll)
    done = "Session 4 completed.\n\nCodex · /repo\n\nReading the parser.\n\n· Read parser.py\n· Edit parser.py\n\nDone.\n\n- one\n\n[Codex session s1, stop reason: end_turn]\nVERIFIED"
    agent_steps.follow(run, done)
    assert len(steps()) == 3
    agent_steps.follow(poll, done)
    assert steps()[3:] == [("acp_message", "Done. - one", "Done.\n\n- one")]

    other = call(runtime="terminal", destination="host", session=4, code="echo 'a · b'")
    agent_steps.begin(other)
    agent_steps.follow(other, "a · b\n\n· not an action")
    assert len(steps()) == 4

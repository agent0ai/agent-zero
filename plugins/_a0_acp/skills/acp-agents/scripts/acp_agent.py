"""Delegate one task to an ACP coding agent and print its answer.

Standard library only, so it runs unchanged on the A0 CLI host or in the
container. The agent runs with its own installation, sign-in and tools.
"""
import json
import os
import shutil
import subprocess
import tempfile

# id: (title, command, extra environment, programs the adapter launches)
AGENTS = {
    "claude": ("Claude Code", ["npx", "-y", "@agentclientprotocol/claude-agent-acp@0.115.0"], {"CLAUDE_CODE_EXECUTABLE": "claude"}, ["claude"]),
    "codex": ("Codex", ["npx", "-y", "@agentclientprotocol/codex-acp@2.13.0"], {}, []),
    "pi": ("Pi", ["npx", "-y", "pi-acp@0.0.35"], {}, ["pi"]),
    "opencode": ("OpenCode", ["opencode", "acp"], {}, []),
    "copilot": ("GitHub Copilot", ["copilot", "--acp"], {}, []),
    "cursor": ("Cursor CLI", ["agent", "acp"], {}, []),
    "antigravity": ("Antigravity", ["agy", "acp"], {}, []),
    "grok": ("Grok Build", ["npx", "-y", "@xai-official/grok@1.0.104", "agent", "stdio"], {}, []),
    "a0": ("Agent Zero", ["a0", "acp"], {}, []),
}
_EDIT_KINDS = {"read", "edit", "search", "think"}
_AUTH_REQUIRED = -32000


class AcpError(Exception):
    def __init__(self, error):
        super().__init__(error.get("message") or "ACP error")
        self.code = error.get("code")


def run(agent, message, cwd=None, session=None, permissions="all", command=None, env=None):
    """Send ``message`` to ``agent``; pass a printed ``session`` id to continue that session."""
    title, argv, extra_env, needs = AGENTS.get(agent, (agent, None, {}, []))
    argv, cwd = list(command or argv or []), os.path.realpath(os.path.expanduser(cwd or os.getcwd()))
    if not argv:
        return print(f"Unknown agent {agent!r}. Known: {', '.join(AGENTS)}; pass command=[...] for others.")
    env = {**os.environ, **extra_env, **(env or {})}
    names = [argv[0], *([] if command else needs)]
    if os.name != "nt" and not all(shutil.which(name, path=env.get("PATH")) for name in names):
        env["PATH"] = os.pathsep.join(filter(None, [_login_path(), env.get("PATH")]))
    for name in names:
        if not shutil.which(name, path=env.get("PATH")):
            return print(f"{title} is not available here: {name} is not installed. Ask the user to install it.")
    argv[0] = shutil.which(argv[0], path=env.get("PATH"))
    print(f"{title} · {cwd}\n", flush=True)
    with tempfile.TemporaryFile("w+", encoding="utf-8", errors="replace") as log, subprocess.Popen(
        argv, cwd=cwd, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=log, text=True, encoding="utf-8"
    ) as proc:
        client = _Client(proc, permissions, cwd)
        try:
            info = client.call("initialize", protocolVersion=1, clientCapabilities={}, clientInfo={"name": "agent-zero", "version": "1"})
            session_id = client.open(info.get("agentCapabilities") or {}, session)
            stop = client.call("session/prompt", sessionId=session_id, prompt=[{"type": "text", "text": message}])
        except (AcpError, OSError) as error:
            if getattr(error, "code", None) == _AUTH_REQUIRED:
                return client.say(f"{title} needs a sign-in. Ask the user to sign in with {title}'s own login on this computer, then retry.\n", "end")
            log.seek(0)
            return client.say("\n".join([f"{title} failed: {error}", *log.read().splitlines()[-20:]]) + "\n", "end")
        except KeyboardInterrupt:
            if client.session_id:
                client.send(method="session/cancel", params={"sessionId": client.session_id})
            raise
        if client.said != "text":
            client.say("(no answer)", "text")
        client.say(f"[{title} session {session_id}, stop reason: {stop.get('stopReason')}]\n", "end")


class _Client:
    def __init__(self, proc, policy, cwd):
        self.proc, self.policy, self.cwd = proc, policy, cwd
        self.next_id, self.session_id, self.replaying = 0, "", False
        self.calls, self.seen, self.said, self.tail = {}, set(), "", "\n\n"

    def say(self, text, kind):
        """Print the transcript as it happens, with a blank line where prose and tool lines meet."""
        if kind != self.said:
            text = text.lstrip("\n")
            if not text:
                return
            text = "\n" * (2 - len(self.tail) + len(self.tail.rstrip("\n"))) + text
        print(text, end="", flush=True)
        self.said, self.tail = kind, (self.tail + text)[-2:]

    def open(self, capabilities, session):
        if session:
            if (capabilities.get("sessionCapabilities") or {}).get("resume") is not None:
                return self._attach("session/resume", session)
            if capabilities.get("loadSession"):
                self.replaying = True
                try:
                    return self._attach("session/load", session)
                finally:
                    self.replaying = False
            print(f"(cannot continue session {session}; starting a new one)", flush=True)
        self.session_id = self.call("session/new", cwd=self.cwd, mcpServers=[])["sessionId"]
        return self.session_id

    def _attach(self, method, session):
        self.call(method, sessionId=session, cwd=self.cwd, mcpServers=[])
        self.session_id = session
        return session

    def call(self, method, **params):
        self.next_id += 1
        request_id = self.next_id
        self.send(id=request_id, method=method, params=params)
        for line in self.proc.stdout:
            try:
                msg = json.loads(line)
            except ValueError:
                continue
            if msg.get("id") == request_id and "method" not in msg:
                if "error" in msg:
                    raise AcpError(msg["error"])
                return msg.get("result") or {}
            if "method" in msg:
                self._handle(msg)
        raise AcpError({"message": f"agent exited with code {self.proc.wait()} during {method}"})

    def send(self, **msg):
        self.proc.stdin.write(json.dumps({"jsonrpc": "2.0", **msg}) + "\n")
        self.proc.stdin.flush()

    def _handle(self, msg):
        method, params = msg["method"], msg.get("params") or {}
        if method == "session/update":
            self._update(params.get("update") or {})
        elif method == "session/request_permission":
            self.send(id=msg["id"], result={"outcome": self.decide(params)})
        elif "id" in msg:
            self.send(id=msg["id"], error={"code": -32601, "message": f"{method} is not supported"})

    def _update(self, update):
        kind = update.get("sessionUpdate")
        if kind in ("tool_call", "tool_call_update"):
            call_id = update.get("toolCallId")
            call = self.calls[call_id] = {**self.calls.get(call_id, {}), **{k: v for k, v in update.items() if v is not None}}
            # Titles sharpen while a call runs ("Terminal" becomes the command), so print them when it ends.
            if call.get("status") in ("completed", "failed") and call.get("title") and call_id not in self.seen and not self.replaying:
                self.seen.add(call_id)
                title = " ".join(call["title"].split())
                self.say(f"· {title[:100]}{'…' * (len(title) > 100)}\n", "tool")
        elif kind == "agent_message_chunk" and not self.replaying:
            content = update.get("content") or {}
            if content.get("type") == "text":
                self.say(content.get("text") or "", "text")

    def decide(self, params):
        call = params.get("toolCall") or {}
        call = {**self.calls.get(call.get("toolCallId"), {}), **{k: v for k, v in call.items() if v is not None}}
        paths = [os.path.realpath(os.path.join(self.cwd, loc.get("path") or "")) for loc in call.get("locations") or []]
        allow = self.policy != "edits" or (call.get("kind") in _EDIT_KINDS and all(_inside(self.cwd, path) for path in paths))
        wanted = ("allow_once", "allow_always") if allow else ("reject_once", "reject_always")
        for option_kind in wanted:
            for option in params.get("options") or []:
                if option.get("kind") == option_kind:
                    return {"outcome": "selected", "optionId": option["optionId"]}
        return {"outcome": "cancelled"}


def _login_path():
    """PATH from the user's login shell: hosts started from a GUI miss what shell rc files add."""
    try:
        out = subprocess.run(
            [os.environ.get("SHELL") or "/bin/sh", "-ilc", 'printf "\\n__A0_PATH__%s" "$PATH"'],
            stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=10,
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return ""
    return out.rpartition("__A0_PATH__")[2].strip() if "__A0_PATH__" in out else ""


def _inside(root, path):
    try:
        return os.path.commonpath([root, path]) == root
    except ValueError:
        return False

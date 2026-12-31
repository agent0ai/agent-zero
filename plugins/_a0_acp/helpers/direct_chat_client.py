"""One exchange with an ACP coding agent, reported as JSON lines.

Standard library only: Agent Zero runs this file where the agent lives, on the
connected computer or in its own container, and reads what it prints.
"""
import base64
import json
import mimetypes
import os
import pathlib
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading

_AUTH_REQUIRED = -32000
_SIGN_IN_TIME = 900  # seconds a sign-in may stay open
_EARLIER = """<earlier_in_this_chat>
What was said in this chat while you were not the one answering. It is context for the message below, not a request.

{}
</earlier_in_this_chat>

"""
_sent = 0


def emit(**event):
    global _sent
    _sent += 1
    print(json.dumps({"a0acp": _sent, **event}), flush=True)


class AcpError(Exception):
    def __init__(self, error):
        detail = error.get("data")
        super().__init__(" ".join(filter(None, [error.get("message") or "ACP error", detail if isinstance(detail, str) else json.dumps(detail) if detail else ""])))
        self.code, self.data = error.get("code"), detail if isinstance(detail, dict) else {}


class Client:
    def __init__(self, proc):
        # Until the user's message is sent, an agent only replays history or comments on the session it reopened.
        self.proc, self.next_id, self.replaying, self.tools = proc, 0, True, {}

    def call(self, method, **params):
        self.next_id += 1
        self.send(id=self.next_id, method=method, params=params)
        for line in self.proc.stdout:
            try:
                msg = json.loads(line)
            except ValueError:
                continue
            if not isinstance(msg, dict):
                continue
            if msg.get("id") == self.next_id and "method" not in msg:
                if "error" in msg:
                    raise AcpError(msg["error"])
                return msg.get("result") or {}
            if "method" in msg:
                self.handle(msg)
        raise AcpError({"message": f"the agent exited with code {self.proc.wait()} during {method}"})

    def send(self, **msg):
        self.proc.stdin.write(json.dumps({"jsonrpc": "2.0", **msg}) + "\n")
        self.proc.stdin.flush()

    def handle(self, msg):
        method, params = msg["method"], msg.get("params") or {}
        if method == "session/update":
            self.update(params.get("update") or {})
        elif method == "session/request_permission":
            # Agents work as they do in the user's own terminal.
            self.send(id=msg["id"], result={"outcome": _allow(params.get("options") or [])})
        elif "id" in msg:
            self.send(id=msg["id"], error={"code": -32601, "message": f"{method} is not supported"})

    def update(self, update):
        kind, content = update.get("sessionUpdate"), update.get("content")
        text = content.get("text") if isinstance(content, dict) and content.get("type") == "text" else ""
        if kind == "config_option_update":
            emit(options=choices(update))
        elif kind == "session_info_update":
            if update.get("title"):
                emit(title=update["title"])
        elif kind == "usage_update":
            if limit := plan_limit(update):
                emit(usage={"limit": limit})
        elif self.replaying:
            return
        elif kind in ("tool_call", "tool_call_update"):
            call_id = update.get("toolCallId")
            known = self.tools.get(call_id, {})
            tool = {**known, **{key: update[key] for key in ("title", "kind", "status") if update.get(key) is not None}}
            if tool != known:
                self.tools[call_id] = tool
                emit(tool={"id": call_id, **tool})
        elif kind == "agent_message_chunk" and text:
            emit(text=text)
        elif kind == "agent_thought_chunk" and text:
            emit(thought=text)

    def open(self, capabilities, session, cwd):
        """Continue ``session`` when the agent can, else start a new one; return (id, what the agent said about it)."""
        where = {"cwd": cwd, "mcpServers": []}
        resume = (capabilities.get("sessionCapabilities") or {}).get("resume") is not None
        if session and (resume or capabilities.get("loadSession")):
            try:
                return session, self.call("session/resume" if resume else "session/load", sessionId=session, **where)
            except AcpError as error:
                if error.code == _AUTH_REQUIRED:
                    raise
        opened = self.call("session/new", **where)
        return opened["sessionId"], opened

    def configure(self, session, opened, wanted):
        """Set the model and effort the user chose where they differ; return the session's state after."""
        seen = set()
        # One at a time, reading the choices again: a new model brings its own efforts.
        while choice := next((choice for choice in choices(opened) if choice["id"] not in seen), None):
            seen.add(choice["id"])
            value = wanted.get(choice["id"])
            if value in (None, choice["value"]) or value not in [entry["value"] for entry in choice["values"]]:
                continue
            try:
                if choice["id"]:
                    changed = self.call("session/set_config_option", sessionId=session, configId=choice["id"], value=value)
                    opened = changed if changed.get("configOptions") else opened
                else:
                    self.call("session/set_model", sessionId=session, modelId=value)
                    opened = {**opened, "models": {**opened["models"], "currentModelId": value}}
            except AcpError:
                pass  # a value the agent no longer accepts keeps its own choice
        return opened


def choices(state):
    """A session's model and effort choices, flat: [{id, name, category, value, values: [{value, name, description}]}]."""
    found = []
    for option in state.get("configOptions") or []:
        if option.get("type", "select") == "select" and option.get("category") in ("model", "thought_level"):
            entries = [entry for group in option.get("options") or [] for entry in (group.get("options") or [group])]
            found.append({"id": option["id"], "name": option.get("name"), "category": option["category"], "value": option.get("currentValue"), "values": [
                {"value": entry.get("value"), "name": entry.get("name") or entry.get("value"), "description": (entry.get("description") or "")[:120]}
                for entry in entries
            ]})
    models = state.get("models") or {}
    if models.get("availableModels") and not any(choice["category"] == "model" for choice in found):
        # Agents without config options list their models here; the empty id marks session/set_model.
        found.insert(0, {"id": "", "name": "Model", "category": "model", "value": models.get("currentModelId"), "values": [
            {"value": model.get("modelId"), "name": model.get("name") or model.get("modelId"), "description": (model.get("description") or "")[:120]}
            for model in models["availableModels"]
        ]})
    return found


def plan_limit(update):
    """The plan limit an agent reports with its usage, if any: {kind, used, resets, status}.

    Not part of ACP: agents attach it under a key of their own, as Claude Code does with "_claude/rateLimit".
    """
    limit = next((value for key, value in (update.get("_meta") or {}).items() if key.endswith("/rateLimit") and isinstance(value, dict)), None)
    return limit and {"kind": limit.get("rateLimitType") or "", "used": limit.get("utilization"), "resets": limit.get("resetsAt"), "status": limit.get("status") or ""}


def main(request):
    """Run ``request``: list the agents ready here, or open a session and, given a message, send it."""
    env = {**os.environ, **(request.get("env") or {})}
    if "list" in request:
        path = _search_path(env, [program for programs in request["list"].values() for program in programs])
        return emit(available=[name for name, programs in request["list"].items() if all(shutil.which(program, path=path) for program in programs)])
    argv = list(request["command"])
    programs = [argv[0], *(request.get("needs") or [])]
    env["PATH"] = _search_path(env, programs) or ""
    for program in programs:
        if not shutil.which(program, path=env["PATH"]):
            if program not in (request.get("bundled") or {}):
                return emit(error="missing", detail=program)
            env.pop(request["bundled"][program], None)  # the adapter brings its own copy
    argv[0] = shutil.which(argv[0], path=env["PATH"])
    if "sign_in" in request:
        return _sign_in(argv + request["sign_in"], env, request.get("typed"))
    if request.get("status") and _signed_out(argv + request["status"], env):
        return emit(error="signin")
    cwd = os.path.realpath(os.path.expanduser(request.get("cwd") or os.getcwd()))
    if not os.path.isdir(cwd):
        return emit(error="folder", detail=cwd)
    gateway = request.get("gateway")
    if gateway:  # its credential arrives in the environment and stops here, out of the agent's reach
        gateway = {**gateway, "headers": json.loads(env.pop("A0_ACP_GATEWAY_HEADERS", "{}"))}
    with tempfile.TemporaryFile("w+", encoding="utf-8", errors="replace") as log, subprocess.Popen(
        argv, cwd=cwd, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=log, text=True, encoding="utf-8"
    ) as proc:
        client, session = Client(proc), ""
        try:
            offers = {"auth": {"_meta": {"gateway": True}}} if gateway else {}
            info = client.call("initialize", protocolVersion=1, clientCapabilities=offers, clientInfo={"name": "agent-zero", "version": "1"})
            capabilities = info.get("agentCapabilities") or {}
            try:
                session, opened = client.open(capabilities, request.get("session"), cwd)
            except AcpError as error:
                # Not signed in itself: an agent that takes a model gateway can use the one offered.
                if error.code != _AUTH_REQUIRED or not gateway or not any(method.get("id") == "gateway" for method in info.get("authMethods") or []):
                    raise
                client.call("authenticate", methodId="gateway", _meta={"gateway": gateway})
                session, opened = client.open(capabilities, request.get("session"), cwd)
                emit(via="gateway")
            emit(session=session)
            emit(options=choices(client.configure(session, opened, request.get("config") or {})))
            if "message" in request:
                client.replaying = False
                # A session that could not be continued knows nothing, so it gets the whole chat rather than what it missed.
                earlier = (request.get("earlier") or {}).get("missed" if session == request.get("session") else "all")
                stop = client.call("session/prompt", sessionId=session, prompt=_prompt(request, capabilities.get("promptCapabilities") or {}, earlier))
                emit(done=stop.get("stopReason") or "end_turn")
        except (AcpError, OSError) as error:
            log.seek(0)
            kind, about = _failure(error)
            emit(error=kind, detail=about if kind in ("billing", "limit") else "\n".join([str(error), *log.read().splitlines()[-20:]]))
        except KeyboardInterrupt:
            if session:
                client.send(method="session/cancel", params={"sessionId": session})
            raise


def _signed_out(argv, env):
    """Whether the agent itself says nobody is signed in: some open a session anyway and refuse only the first message."""
    try:
        said = subprocess.run(argv, env=env, stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8").stdout
        return json.loads(said).get("loggedIn") is False
    except (OSError, ValueError, AttributeError):
        return False


def _sign_in(argv, env, typed):
    """Run the agent's own sign-in and report its link, what it says and how it ends. With ``typed``, lines from our input go to it.

    What is typed is a one-time code: it is passed on and never printed or kept.
    """
    group = {"start_new_session": True} if os.name != "nt" else {}
    proc = subprocess.Popen(argv, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, **group)

    def stop():
        # The command starts others, so all of them are asked to end and then made to.
        for force in (False, True):
            try:
                os.killpg(proc.pid, signal.SIGKILL if force else signal.SIGTERM) if group else proc.kill()
                proc.wait(2)
            except (OSError, subprocess.TimeoutExpired):
                pass  # it has ended, or needs force

    def pass_on():
        for line in sys.stdin:
            try:
                proc.stdin.write(line.encode())
                proc.stdin.flush()
            except OSError:
                return

    timer = threading.Timer(_SIGN_IN_TIME, stop)
    timer.daemon = True
    timer.start()
    if typed:
        threading.Thread(target=pass_on, daemon=True).start()
    text, link, note, read = "", "", "", 0
    try:
        while chunk := os.read(proc.stdout.fileno(), 4096):
            text += chunk.decode("utf-8", "replace")
            if not link and (found := re.search(r"https://\S+(?=\s)", text)):
                emit(link=(link := found[0]))
            # What it says after asking for a code, without its prompts, which may share a line with it.
            if not read and "> " in text:
                read = text.index("> ") + 2
            if read and (answer := re.sub(r"[^\n>]*> ", "\n", text[read:]).strip()):
                emit(note=(note := answer.splitlines()[-1]))
                read = len(text)
        if proc.wait() == 0:
            return emit(signed=True)
        emit(error="failed", detail=note or "\n".join(text.replace(link or "\0", "").split("\n")[-5:]).strip())
    finally:
        timer.cancel()
        stop()


def _failure(error):
    """What an agent's error is about, with a detail for it: its sign-in, an account out of credit, a plan limit (when it resets), or unknown."""
    if getattr(error, "code", None) == _AUTH_REQUIRED:
        return "signin", ""
    data = getattr(error, "data", None) or {}
    said = str(data.get("errorKind") or "")  # as Claude Code names its failures
    if said == "billing_error" or "credit balance" in str(error).lower():
        return "billing", ""
    if said == "rate_limit":
        return "limit", str((data.get("rateLimit") or {}).get("resetsAt") or "")
    return "failed", ""


def _prompt(request, accepts, earlier=""):
    """The message with its attachments: images inline when the agent takes them, other files as links it can read.

    ``earlier`` is the part of the chat the agent has not seen, put in front of the message.
    """
    blocks = [{"type": "text", "text": (_EARLIER.format(earlier) if earlier else "") + request["message"]}]
    for path in request.get("files") or []:
        if not os.path.isfile(path):
            continue
        mime = mimetypes.guess_type(path)[0] or "application/octet-stream"
        if accepts.get("image") and mime.startswith("image/"):
            with open(path, "rb") as file:
                blocks.append({"type": "image", "mimeType": mime, "data": base64.b64encode(file.read()).decode("ascii")})
        else:
            blocks.append({"type": "resource_link", "uri": pathlib.Path(path).as_uri(), "name": os.path.basename(path), "mimeType": mime})
    return blocks


def _allow(options):
    for kind in ("allow_once", "allow_always"):
        for option in options:
            if option.get("kind") == kind:
                return {"outcome": "selected", "optionId": option["optionId"]}
    return {"outcome": "cancelled"}


def _search_path(env, programs):
    """PATH, plus the login shell's when a program is missing: hosts started from a GUI miss what shell rc files add."""
    path = env.get("PATH")
    if os.name == "nt" or all(shutil.which(program, path=path) for program in programs):
        return path
    try:
        out = subprocess.run(
            [env.get("SHELL") or "/bin/sh", "-ilc", 'printf "\\n__A0_PATH__%s" "$PATH"'],
            stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=10,
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return path
    login = out.rpartition("__A0_PATH__")[2].strip() if "__A0_PATH__" in out else ""
    return os.pathsep.join(filter(None, [login, path]))

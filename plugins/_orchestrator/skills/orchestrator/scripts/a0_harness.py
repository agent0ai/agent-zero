#!/usr/bin/env python3
"""a0-harness: delegate a task to an official coding harness.

Runs the user's own installed, unmodified harness binary in its documented
headless mode. The harness owns the agent loop, its login and its billing;
this script only checks readiness, cleans the child environment, caps
concurrency, relays the event stream and stops on a rejected usage limit.

It never reads harness credential stores, never signs in, and never talks to
a model vendor itself.

stdout is JSON lines only; diagnostics go to stderr. Standard library only.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

VERSION = 1
HOME = Path(os.environ.get("A0_HARNESS_HOME") or Path(__file__).resolve().parent)
PROVIDER_KEY = re.compile(r"^API_KEY_|_API_KEY$|^ANTHROPIC_AUTH_TOKEN$")
USAGE_WINDOWS = ("five_hour", "seven_day")

EXIT_OK, EXIT_FAILED, EXIT_PREFLIGHT, EXIT_RATE_LIMITED, EXIT_BUSY = 0, 1, 2, 3, 4


# --- harness adapters ---------------------------------------------------------


class Claude:
    """Claude Code in its documented headless mode: `claude -p`."""

    id = "claude"
    aliases = ("claude-code",)
    title = "Claude Code"
    binary = "claude"
    tested_minimum = (2, 1, 337)
    api_key_env = "ANTHROPIC_API_KEY"
    a0_key_env = "API_KEY_ANTHROPIC"
    login_command = "claude auth login"
    install_url = "https://code.claude.com/docs/en/setup"
    snapshot_name = "claude-code"

    def status_cmd(self, binary: str) -> list[str]:
        return [binary, "auth", "status", "--json"]

    def run_cmd(self, binary: str, args: argparse.Namespace) -> list[str]:
        cmd = [binary, "-p", "--output-format", "stream-json", "--verbose"]
        for flag, value in (
            ("--resume", args.session),
            ("--permission-mode", args.permission_mode),
            ("--allowedTools", args.allowed_tools),
            ("--model", args.model),
        ):
            if value:
                cmd += [flag, value]
        return cmd

    def auth_problem(self, status: dict, mode: str) -> tuple[str, str] | None:
        method = str(status.get("authMethod") or "")
        if not status.get("loggedIn"):
            return ("not_logged_in", "Claude Code is not signed in on this machine.")
        if mode == "api_key":
            if method == "claude.ai":
                return (
                    "auth_mode_mismatch",
                    "API-key mode is selected but Claude Code reports a Claude "
                    "subscription login. Nothing was run. Select subscription "
                    "mode in the Orchestrator settings, or set the API key for delegation.",
                )
            return None
        if method.startswith("api_key"):
            return (
                "auth_mode_mismatch",
                "Subscription mode is selected but Claude Code reports API-key "
                "billing. Nothing was run. Sign in with your Claude plan, or "
                "select API-key mode in the Orchestrator settings.",
            )
        return None

    def on_event(self, event: dict, state: dict) -> None:
        kind = event.get("type")
        if event.get("session_id"):
            state["session_id"] = event["session_id"]
        if kind == "result":
            state["final_message"] = event.get("result")
            state["is_error"] = bool(event.get("is_error"))
            state["permission_denials"] = [
                denial.get("tool_name")
                for denial in event.get("permission_denials") or []
                if isinstance(denial, dict)
            ]
        elif kind == "rate_limit_event":
            info = event.get("rate_limit_info")
            info = info if isinstance(info, dict) else event
            state["rate_limit"] = {
                "status": info.get("status"),
                "window": info.get("rateLimitType") or info.get("rate_limit_type"),
                "resets_at": info.get("resetsAt") or info.get("resets_at"),
                "utilization": info.get("utilization"),
            }


HARNESSES = {name: adapter for adapter in (Claude(),) for name in (adapter.id, *adapter.aliases)}


# --- plumbing -----------------------------------------------------------------


def emit(event: str, **fields) -> None:
    print(json.dumps({"type": "a0_harness", "event": event, **fields}), flush=True)


def write_atomic(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=path.name + ".")
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def child_env(harness, mode: str) -> dict[str, str]:
    """The harness environment: no model-provider keys unless the user chose API-key billing."""
    env = {k: v for k, v in os.environ.items() if not PROVIDER_KEY.search(k)}
    key = os.environ.get(harness.api_key_env) or os.environ.get(harness.a0_key_env)
    if mode == "api_key" and key:
        env[harness.api_key_env] = key
    return env


def try_lock(handle) -> bool:
    try:
        if os.name == "nt":
            import msvcrt

            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except OSError:
        return False


def acquire_slot(harness_id: str, limit: int):
    """Hold one of `limit` lock files for the life of this process."""
    run_dir = HOME / "run"
    run_dir.mkdir(parents=True, exist_ok=True)
    for index in range(max(1, limit)):
        handle = open(run_dir / f"{harness_id}-{index}.lock", "a+")
        if try_lock(handle):
            return handle, run_dir / f"{harness_id}-{index}.json"
        handle.close()
    return None, None


def running(harness_id: str | None = None) -> list[dict]:
    found = []
    for lock in sorted((HOME / "run").glob("*.lock")):
        name = lock.stem.rsplit("-", 1)[0]
        if harness_id and name != harness_id:
            continue
        with open(lock, "a+") as handle:
            if try_lock(handle):
                continue
        try:
            info = json.loads(lock.with_suffix(".json").read_text())
        except (OSError, ValueError):
            info = {}
        found.append({"harness": name, **info})
    return found


def stop(pid: int) -> None:
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(pid)], capture_output=True)
        else:
            os.killpg(pid, signal.SIGTERM)
    except (OSError, ProcessLookupError):
        pass


def snapshot_path(harness) -> Path:
    return HOME / "usage" / f"{harness.snapshot_name}.json"


def enrich_snapshot(harness, limit: dict) -> None:
    """Optional: fold an undocumented utilization value into the usage snapshot."""
    window, value, resets_at = limit.get("window"), limit.get("utilization"), limit.get("resets_at")
    numeric = (int, float)
    if window not in USAGE_WINDOWS or isinstance(value, bool) or isinstance(resets_at, bool):
        return
    if not isinstance(value, numeric) or not isinstance(resets_at, numeric):
        return
    path = snapshot_path(harness)
    try:
        snapshot = json.loads(path.read_text())
    except (OSError, ValueError):
        snapshot = {"schema_version": 1, "harness": harness.snapshot_name, "windows": {}}
    snapshot.setdefault("windows", {})[window] = {
        # Undocumented field: read as a 0..1 fraction, tolerating a 0..100 percentage.
        "used_percentage": round(value * 100 if value <= 1 else value, 1),
        "resets_at": int(resets_at),
        "captured_at": int(time.time()),
        "source": "rate_limit_event",
    }
    write_atomic(path, json.dumps(snapshot, indent=2).encode())


# --- preflight / run / cancel / status ----------------------------------------


def preflight(harness, binary: str, mode: str) -> dict:
    base = {"harness": harness.id, "auth_mode": mode}

    def fail(error: str, message: str, **extra) -> dict:
        return {"ok": False, **base, "error": error, "message": message, **extra}

    resolved = shutil.which(binary)
    if not resolved:
        return fail(
            "not_installed",
            f"{harness.title} was not found on PATH. Install it yourself: {harness.install_url}",
        )
    env = child_env(harness, mode)

    version_text = subprocess.run(
        [resolved, "--version"], capture_output=True, text=True, env=env, timeout=30
    ).stdout
    match = re.search(r"(\d+)\.(\d+)\.(\d+)", version_text)
    version = tuple(int(part) for part in match.groups()) if match else None
    base["version"] = ".".join(map(str, version)) if version else None
    if not version or version < harness.tested_minimum:
        minimum = ".".join(map(str, harness.tested_minimum))
        return fail(
            "version_too_old",
            f"{harness.title} {base['version'] or 'unknown'} is older than the tested minimum {minimum}. Update it yourself.",
        )

    try:
        status = json.loads(
            subprocess.run(
                harness.status_cmd(resolved), capture_output=True, text=True, env=env, timeout=30
            ).stdout
        )
    except ValueError:
        return fail("status_unreadable", f"{harness.title} did not report its sign-in status.")
    base["auth_method"] = status.get("authMethod")
    problem = harness.auth_problem(status, mode)
    if problem:
        extra = {"user_command": harness.login_command} if problem[0] == "not_logged_in" else {}
        return fail(problem[0], problem[1], **extra)
    return {"ok": True, **base, "binary": resolved}


def cmd_preflight(args) -> int:
    result = preflight(args.adapter, args.binary or args.adapter.binary, args.auth_mode)
    emit("preflight", **result)
    return EXIT_OK if result["ok"] else EXIT_PREFLIGHT


def cmd_run(args) -> int:
    harness = args.adapter
    workdir, task_file = Path(args.workdir), Path(args.task_file)
    if not workdir.is_dir():
        emit("result", ok=False, harness=harness.id, error="bad_workdir", message=f"Not a directory: {workdir}")
        return EXIT_FAILED
    if not task_file.is_file() or not task_file.read_text(encoding="utf-8").strip():
        emit("result", ok=False, harness=harness.id, error="bad_task", message=f"Empty or missing task file: {task_file}")
        return EXIT_FAILED

    ready = preflight(harness, args.binary or harness.binary, args.auth_mode)
    emit("preflight", **ready)
    if not ready["ok"]:
        return EXIT_PREFLIGHT

    lock, info_path = acquire_slot(harness.id, args.max_concurrency)
    if not lock:
        emit(
            "result",
            ok=False,
            harness=harness.id,
            error="busy",
            message=f"{args.max_concurrency} delegation(s) to {harness.title} already running. Wait, or cancel.",
        )
        return EXIT_BUSY

    cmd = harness.run_cmd(ready["binary"], args)
    emit("command", argv=cmd, cwd=str(workdir), stdin=str(task_file), auth_mode=args.auth_mode)
    group = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == "nt" else {"start_new_session": True}
    with open(task_file, "rb") as task:
        proc = subprocess.Popen(
            cmd,
            cwd=workdir,
            env=child_env(harness, args.auth_mode),
            stdin=task,
            stdout=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            **group,
        )
    info_path.write_text(json.dumps({"pid": proc.pid, "started_at": int(time.time())}))
    signal.signal(signal.SIGTERM, lambda *_: (stop(proc.pid), sys.exit(EXIT_FAILED)))

    state: dict = {}
    rejected = False
    try:
        for line in proc.stdout:
            try:
                event = json.loads(line)
            except ValueError:
                sys.stderr.write(line)
                continue
            if not isinstance(event, dict):
                continue
            harness.on_event(event, state)
            if not args.quiet:
                sys.stdout.write(line if line.endswith("\n") else line + "\n")
                sys.stdout.flush()
            limit = state.get("rate_limit")
            if event.get("type") == "rate_limit_event" and limit:
                enrich_snapshot(harness, limit)
                if limit["status"] == "rejected":
                    rejected = True
                    break
    finally:
        if proc.poll() is None and (rejected or sys.exc_info()[0]):
            stop(proc.pid)
        code = proc.wait()
        info_path.unlink(missing_ok=True)
        lock.close()

    result = {
        "ok": code == 0 and not rejected and not state.get("is_error"),
        "harness": harness.id,
        "exit_code": code,
        "session_id": state.get("session_id"),
        "final_message": state.get("final_message"),
        "permission_denials": state.get("permission_denials") or [],
        "rate_limit": state.get("rate_limit"),
    }
    if rejected:
        resets_at = state["rate_limit"].get("resets_at")
        when = time.strftime("%Y-%m-%d %H:%M %Z", time.localtime(resets_at)) if isinstance(resets_at, (int, float)) else "an unknown time"
        result.update(
            error="rate_limited",
            resets_at=resets_at,
            message=f"{harness.title} usage limit reached; it resets at {when}. Stopped. Do not retry and do not switch accounts.",
        )
    emit("result", **result)
    return EXIT_RATE_LIMITED if rejected else EXIT_OK if result["ok"] else EXIT_FAILED


def cmd_cancel(args) -> int:
    stopped = running(args.adapter.id)
    for run in stopped:
        if run.get("pid"):
            stop(run["pid"])
    emit("cancel", harness=args.adapter.id, stopped=stopped)
    return EXIT_OK


def cmd_status(args) -> int:
    emit(
        "status",
        version=VERSION,
        home=str(HOME),
        running=running(),
        statusline_installed=backup_path().is_file(),
    )
    return EXIT_OK


# --- usage snapshot: Claude Code status line collector ------------------------


def backup_path() -> Path:
    return HOME / "statusline-backup.json"


def read_backup() -> dict:
    try:
        return json.loads(backup_path().read_text())
    except (OSError, ValueError):
        return {}


def settings_path(args) -> Path:
    if args.settings:
        return Path(args.settings).expanduser()
    root = os.environ.get("CLAUDE_CONFIG_DIR", "").strip()
    return (Path(root).expanduser() if root else Path.home() / ".claude") / "settings.json"


def collector_command() -> str:
    parts = [sys.executable, str(Path(__file__).resolve()), "statusline"]
    return subprocess.list2cmdline(parts) if os.name == "nt" else " ".join(map(shlex.quote, parts))


def cmd_statusline(args) -> int:
    """Claude Code status line command: snapshot `rate_limits`, then render."""
    raw = sys.stdin.read()
    windows: dict = {}
    try:
        data = json.loads(raw)
        limits = data.get("rate_limits")
        if isinstance(limits, dict):
            for name in USAGE_WINDOWS:
                window = limits.get(name)
                if isinstance(window, dict) and "used_percentage" in window and "resets_at" in window:
                    windows[name] = {
                        "used_percentage": window["used_percentage"],
                        "resets_at": window["resets_at"],
                    }
            snapshot = {
                "schema_version": 1,
                "harness": Claude.snapshot_name,
                "source": "statusline",
                "captured_at": int(time.time()),
                "harness_version": data.get("version"),
                "windows": windows,
            }
            write_atomic(snapshot_path(Claude), json.dumps(snapshot, indent=2).encode())
    except Exception as exc:  # a status line must never break the session it decorates
        print(f"a0-harness statusline: {exc}", file=sys.stderr)

    previous = read_backup().get("previous")
    if isinstance(previous, dict) and previous.get("type") == "command" and previous.get("command"):
        try:
            chained = subprocess.run(previous["command"], shell=True, input=raw, capture_output=True, text=True, timeout=10)
            sys.stdout.write(chained.stdout)
        except (OSError, subprocess.SubprocessError):
            pass
    else:
        labels = {"five_hour": "5h", "seven_day": "7d"}
        left = [f"{labels[name]} {round(100 - float(w['used_percentage']))}% left" for name, w in windows.items()]
        print(" · ".join(left) or "Claude Code")
    return EXIT_OK


def cmd_statusline_install(args) -> int:
    path = settings_path(args)
    original = path.read_bytes() if path.is_file() else None
    try:
        settings = json.loads(original) if original and original.strip() else {}
    except ValueError:
        settings = None
    if not isinstance(settings, dict):
        emit("statusline_install", applied=False, settings=str(path), error="settings_unreadable",
             message="The settings file is not a JSON object. Nothing written.")
        return EXIT_FAILED
    ours = {"type": "command", "command": collector_command()}
    change = {"settings": str(path), "before": settings.get("statusLine"), "after": ours}
    if settings.get("statusLine") == ours:
        emit("statusline_install", applied=False, already_installed=True, **change)
        return EXIT_OK
    if not args.yes:
        emit(
            "statusline_install",
            applied=False,
            **change,
            message="Nothing written. Show this exact change to the user; re-run with --yes only after they agree.",
        )
        return EXIT_OK

    had_key = "statusLine" in settings
    previous = settings.get("statusLine")
    settings["statusLine"] = ours
    updated = (json.dumps(settings, indent=2) + "\n").encode()
    backup = {
        "settings": str(path),
        "original_b64": base64.b64encode(original).decode() if original is not None else None,
        "had_key": had_key,
        "previous": previous,
        "ours": ours,
        "installed_sha256": hashlib.sha256(updated).hexdigest(),
    }
    write_atomic(backup_path(), json.dumps(backup, indent=2).encode())
    write_atomic(path, updated)
    emit("statusline_install", applied=True, **change)
    return EXIT_OK


def cmd_statusline_uninstall(args) -> int:
    backup = read_backup()
    if not backup:
        emit("statusline_uninstall", applied=False, message="The collector is not installed.")
        return EXIT_OK
    path = Path(backup["settings"])
    current = path.read_bytes() if path.is_file() else b""
    if hashlib.sha256(current).hexdigest() == backup["installed_sha256"]:
        # Untouched since install: put the original bytes back exactly.
        if backup["original_b64"] is None:
            path.unlink(missing_ok=True)
        else:
            write_atomic(path, base64.b64decode(backup["original_b64"]))
        restored = "exact"
    else:
        # Edited since install: restore only our key and leave the user's other changes alone.
        settings = json.loads(current) if current.strip() else {}
        if settings.get("statusLine") == backup["ours"]:
            if backup["had_key"]:
                settings["statusLine"] = backup["previous"]
            else:
                settings.pop("statusLine", None)
            write_atomic(path, (json.dumps(settings, indent=2) + "\n").encode())
        restored = "status_line_only"
    backup_path().unlink(missing_ok=True)
    emit("statusline_uninstall", applied=True, settings=str(path), restored=restored, statusLine=backup["previous"])
    return EXIT_OK


# --- cli ----------------------------------------------------------------------


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="a0-harness", description=__doc__.splitlines()[0])
    parser.add_argument("--version", action="version", version=str(VERSION))
    commands = parser.add_subparsers(dest="command", required=True)

    def harness_command(name: str, handler, help_text: str):
        sub = commands.add_parser(name, help=help_text)
        sub.add_argument("--harness", default="claude", choices=sorted(HARNESSES))
        sub.set_defaults(handler=handler)
        return sub

    def auth_options(sub):
        sub.add_argument("--auth-mode", default="subscription", choices=("subscription", "api_key"))
        sub.add_argument("--binary", default="")

    auth_options(harness_command("preflight", cmd_preflight, "check binary, version and sign-in state"))
    run = harness_command("run", cmd_run, "delegate one task and stream its events")
    auth_options(run)
    run.add_argument("--workdir", required=True)
    run.add_argument("--task-file", required=True)
    run.add_argument("--session", default="", help="resume this harness session id")
    run.add_argument("--max-concurrency", type=int, default=1)
    run.add_argument("--permission-mode", default="", help="a harness permission mode; empty keeps the harness default")
    run.add_argument("--allowed-tools", default="")
    run.add_argument("--model", default="")
    run.add_argument("--quiet", action="store_true", help="print only a0_harness lines, not harness events")
    harness_command("cancel", cmd_cancel, "stop running delegations")

    commands.add_parser("status", help="show running delegations").set_defaults(handler=cmd_status)
    commands.add_parser("statusline", help="Claude Code status line collector").set_defaults(handler=cmd_statusline)
    install = commands.add_parser("statusline-install", help="show, and with --yes apply, the settings change")
    install.add_argument("--settings", default="")
    install.add_argument("--yes", action="store_true")
    install.set_defaults(handler=cmd_statusline_install)
    commands.add_parser("statusline-uninstall", help="restore the previous status line").set_defaults(
        handler=cmd_statusline_uninstall
    )

    args = parser.parse_args(argv)
    if hasattr(args, "harness"):
        args.adapter = HARNESSES[args.harness]
    return args.handler(args)


if __name__ == "__main__":
    sys.exit(main())

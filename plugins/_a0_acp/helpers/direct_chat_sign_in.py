"""Sign in to a coding agent from its chat.

The agent's own sign-in command runs where the agent works, and the user signs in on the vendor's page. The agent keeps the
sign-in. A code pasted here goes to that command's input and is never stored, logged or returned.
"""
import asyncio
import time

from helpers.defer import DeferredTask
from plugins._a0_acp.helpers import direct_chat as chat

SHELL = 973  # on the connected computer, apart from direct chat's own
_KEPT = 900  # seconds an ended sign-in is still reported
_running: dict[str, "SignIn"] = {}  # chat id -> its sign-in


class SignIn:
    def __init__(self, context, how: str):
        self.agent, self.host, self.how = chat.state(context)["agent"], chat.place(context), how
        self.link = self.note = self.error = ""
        self.signed, self.ended, self.input, self.loop = False, 0.0, None, None
        self.task = DeferredTask("DirectChatSignIn").start_task(self.run, context)

    async def run(self, context) -> None:
        chosen = chat.state(context)
        launch = chat._launch(context, chosen, self.host)
        # Inside Agent Zero there is no browser of the user's to open.
        env = launch["env"] if self.host else {**launch["env"], "BROWSER": "true"}
        request = {**launch, "env": env, "sign_in": chat.SIGN_IN[self.agent][self.how], "typed": not self.host}
        try:
            other = await chat._exchange(context.agent0, chat._client(request), self.show, SHELL, self.host, None if self.host else self.listen)
            if not self.signed and not self.error:
                self.error = "\n".join(other[-5:]) or "The sign-in ended before it was finished."
        except Exception as error:
            self.error = str(error) or "The sign-in could not run."
        finally:
            self.ended, self.input = time.monotonic(), None

    def show(self, event: dict) -> None:
        if str(event.get("link") or "").startswith("https://"):
            self.link = event["link"]
        elif "note" in event:
            self.note = event["note"]
        elif event.get("signed"):
            self.signed = True
        elif "error" in event:
            self.error = _failure(self, event["error"], str(event.get("detail") or ""))

    def listen(self, stream) -> None:
        self.input, self.loop = stream, asyncio.get_running_loop()

    def type(self, code: str) -> None:
        if self.input and (code := "".join(code.split())[:4096]):
            self.note = ""
            self.loop.call_soon_threadsafe(self.input.write, f"{code}\n".encode())

    def report(self) -> dict:
        # On the user's computer the agent opens the browser and finishes by itself, so there is no link to follow or code to paste.
        return {
            "running": not self.ended, "signed": self.signed, "host": self.host, "how": self.how,
            "link": "" if self.host else self.link, "note": self.note, "error": self.error,
        }


def _failure(sign_in: SignIn, kind: str, detail: str) -> str:
    title = chat.agents().get(sign_in.agent, "The agent")
    return chat.explain(title, sign_in.host, kind, detail)[2] if kind == "missing" else detail or "The sign-in was not finished."


def start(context, how: str) -> None:
    stop(context)
    _running[context.id] = SignIn(context, how)


def stop(context) -> None:
    if held := _running.pop(context.id, None):
        held.task.kill()


def report(context) -> dict | None:
    """This chat's sign-in, or None. One that has ended is forgotten after a while."""
    held = _running.get(context.id)
    if held and held.ended and time.monotonic() - held.ended > _KEPT:
        held = _running.pop(context.id, None) and None
    return held.report() if held else None


def type(context, code: str) -> None:
    if held := _running.get(context.id):
        held.type(code)

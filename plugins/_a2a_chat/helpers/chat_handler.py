import hashlib
import uuid
from typing import Any

from helpers.tool import Tool, Response, coerce_bool
from helpers.print_style import PrintStyle
from helpers.strings import truncate_text
from plugins._a2a_chat.helpers.fasta2a_client import connect_to_agent, error_text, is_client_available


def _session_key(agent_url: str) -> str:
    """Keep root and explicit /a2a URLs in the same conversation. Hashed, as the URL may carry a token."""
    normalized = agent_url.rstrip("/")
    if normalized.endswith("/a2a"):
        normalized = normalized[:-4].rstrip("/")
    return hashlib.sha256(normalized.encode()).hexdigest()


def _text_from_part(part: Any) -> str:
    if not isinstance(part, dict):
        return ""
    for key in ("text", "content"):
        value = part.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


def _text_from_message(message: Any) -> str:
    if isinstance(message, str):
        return message.strip()
    if not isinstance(message, dict):
        return ""

    parts = message.get("parts")
    if isinstance(parts, list):
        texts = [_text_from_part(part) for part in parts]
        text = "\n".join(text for text in texts if text)
        if text:
            return text

    for key in ("text", "content", "message", "output"):
        value = message.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()

    return ""


def _extract_latest_assistant_text(task_response: Any) -> str:
    if not isinstance(task_response, dict):
        return ""

    result = task_response.get("result", task_response)
    if not isinstance(result, dict):
        return ""

    history = result.get("history")
    if isinstance(history, list):
        for message in reversed(history):
            if isinstance(message, dict) and message.get("role") == "user":
                continue
            text = _text_from_message(message)
            if text:
                return text

    status = result.get("status")
    if isinstance(status, dict):
        text = _text_from_message(status.get("message"))
        if text:
            return text

    artifacts = result.get("artifacts")
    if isinstance(artifacts, list):
        for artifact in reversed(artifacts):
            text = _text_from_message(artifact)
            if text:
                return text

    return _text_from_message(result)


class A2AChatTool(Tool):
    """Communicate with another FastA2A-compatible agent."""

    async def execute(self, **kwargs):
        if not is_client_available():
            return Response(
                message=self.agent.read_prompt("fw.a2a_chat.unavailable.md"),
                break_loop=False,
            )

        agent_url: str | None = kwargs.get("agent_url")  # required
        user_message: str | None = kwargs.get("message")  # required
        attachments = kwargs.get("attachments", None)  # optional list[str]
        reset = coerce_bool(kwargs.get("reset", False), False)
        if not agent_url or not isinstance(agent_url, str):
            return Response(
                message=self.agent.read_prompt("fw.a2a_chat.agent_url_missing.md"),
                break_loop=False,
            )
        if not user_message or not isinstance(user_message, str):
            return Response(
                message=self.agent.read_prompt("fw.a2a_chat.message_missing.md"),
                break_loop=False,
            )

        # Conversations are saved with the chat
        sessions: dict[str, str] = self.agent.get_data("a2a_sessions") or {}
        cache_key = _session_key(agent_url)

        # Handle reset flag: start fresh conversation
        if reset and cache_key in sessions:
            sessions.pop(cache_key, None)

        context_id = None if reset else sessions.get(cache_key)
        try:
            async with await connect_to_agent(agent_url) as conn:
                task_resp = await conn.send_message(user_message, attachments=attachments, context_id=context_id)
                task = task_resp.get("result", {}).get("task", {})  # type: ignore[union-attr]
                if isinstance(new_context_id := task.get("context_id"), str):
                    # Saved before the answer, so a follow-up to a failed or long job still finds it.
                    # Re-read to merge with concurrent calls instead of overwriting them.
                    current: dict[str, str] = self.agent.get_data("a2a_sessions") or sessions
                    current[cache_key] = new_context_id
                    self.agent.set_data("a2a_sessions", current)
                task_id = task.get("id")
                if not task_id:
                    return Response(
                        message=self.agent.read_prompt("fw.a2a_chat.task_failed.md"),
                        break_loop=False,
                    )
                final = await conn.wait_for_completion(task_id)
                assistant_text = _extract_latest_assistant_text(final)
                if not assistant_text:
                    return Response(
                        message=self.agent.read_prompt("fw.a2a_chat.empty_response.md"),
                        break_loop=False,
                    )
                return Response(message=assistant_text, break_loop=False)
        except Exception as e:
            PrintStyle.error(f"A2A chat error: {error_text(e)}")
            return Response(
                message=self.agent.read_prompt("fw.a2a_chat.error.md", error=error_text(e)),
                break_loop=False,
            )

    def get_log_object(self):
        return self.agent.context.log.log(
            type="a2a_chat",
            heading=self.get_heading(),
            content="",
            kvps=self.args,
            id=str(uuid.uuid4()),
        )

    def get_heading(self):
        url = str(self.args.get("agent_url") or "").strip()
        text = f"Chatting: {truncate_text(url, 60)}" if url else "Chatting"
        return f"icon://hub {text}"

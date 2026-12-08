from datetime import datetime, timezone

from plugins._a0_acp.api.session import _session_payload


class _Context:
    id = "ctx-acp"
    name = "ACP"
    created_at = datetime(2026, 8, 16, tzinfo=timezone.utc)
    last_message = datetime(2026, 8, 16, 12, 34, tzinfo=timezone.utc)

    def get_data(self, key: str):
        return {"acp_cwd": "/workspace", "acp_mode": "default"}.get(key)


def test_session_payload_serializes_datetime_metadata() -> None:
    payload = _session_payload(_Context())

    assert payload["updated_at"] == "2026-08-16T12:34:00+00:00"


def test_configure_keeps_the_saved_mode(monkeypatch) -> None:
    from helpers import persist_chat
    from plugins._a0_acp.api import session

    class _Saved:
        id = "ctx-acp"
        name = "ACP"
        created_at = last_message = None

        def __init__(self) -> None:
            self.data = {"acp_mode": "plan"}

        def get_data(self, key: str):
            return self.data.get(key)

        def set_data(self, key: str, value) -> None:
            self.data[key] = value

    context = _Saved()
    handler = session.Session.__new__(session.Session)
    monkeypatch.setattr(session, "_config", lambda: {"enabled": True})
    monkeypatch.setattr(session, "_mark_dirty", lambda *_: None)
    monkeypatch.setattr(persist_chat, "save_tmp_chat", lambda _: None)
    monkeypatch.setattr(handler, "_context", lambda _: (context, None))

    result = handler._configure({"context_id": "ctx-acp", "cwd": "/workspace"})

    assert result["session"]["mode"] == "plan"

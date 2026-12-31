import threading

from helpers import kvp
from helpers.api import ApiHandler, Input, Output, Request, Response

STORE_KEY = "plugin_sidebar_folders"
KINDS = ("project", "chat", "task")
_lock = threading.RLock()


class Layout(ApiHandler):
    async def process(self, input: Input, request: Request) -> Output:
        action = input.get("action", "get")
        if action not in ("get", "save", "prepend_chat", "insert_chat_after"):
            return Response("Invalid layout action", 400)
        if action == "save":
            kind, ids = input.get("kind"), input.get("ids")
            if kind not in KINDS or not isinstance(ids, list) or len(ids) > 10000:
                return Response("Invalid sidebar order", 400)
            if any(not isinstance(item, str) or len(item) > 512 for item in ids):
                return Response("Invalid sidebar item ID", 400)
            if len(ids) != len(set(ids)):
                return Response("Sidebar item IDs must be unique", 400)

        with _lock:
            saved = kvp.get_persistent(STORE_KEY, {})
            # Read and insert under the same lock so concurrent creations keep both IDs.
            order = {kind: saved.get(kind, []) for kind in KINDS}
            if action == "prepend_chat":
                chat_id = input.get("chat_id")
                if not isinstance(chat_id, str) or not chat_id.strip() or len(chat_id) > 512:
                    return Response("Invalid chat ID", 400)
                if chat_id not in order["chat"]:
                    if len(order["chat"]) >= 10000:
                        return Response("Sidebar chat order is full", 400)
                    order["chat"] = [chat_id, *order["chat"]]
                    kvp.set_persistent(STORE_KEY, order)
            if action == "insert_chat_after":
                chat_id, after_id, ids = input.get("chat_id"), input.get("after_id"), input.get("ids")
                if not isinstance(ids, list) or len(ids) > 10000:
                    return Response("Invalid sidebar order", 400)
                if any(not isinstance(item, str) or not item.strip() or len(item) > 512 for item in (chat_id, after_id, *ids)):
                    return Response("Invalid chat ID", 400)
                if chat_id not in order["chat"]:
                    chat_order = list(order["chat"])
                    if after_id not in chat_order:
                        # Unranked chats display after ranked ones; save that order to gain an anchor.
                        chat_order = [item for item in dict.fromkeys([*chat_order, *ids]) if item != chat_id]
                    if after_id not in chat_order:
                        return Response("Source chat not found", 400)
                    if len(chat_order) >= 10000:
                        return Response("Sidebar chat order is full", 400)
                    chat_order.insert(chat_order.index(after_id) + 1, chat_id)
                    order["chat"] = chat_order
                    kvp.set_persistent(STORE_KEY, order)
            if action == "save":
                order[input["kind"]] = input["ids"]
                kvp.set_persistent(STORE_KEY, order)
        return {"ok": True, "order": order}

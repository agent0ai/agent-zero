from helpers.api import ApiHandler, Input, Output, Request, Response
from plugins._sidebar_folders.helpers.archive import (
    ArchiveConflictError,
    ArchiveNotFoundError,
    ArchiveValidationError,
    archive_bulk,
    archive_chat,
    archive_idle,
    get_archived,
    unarchive_chat,
)


class Archive(ApiHandler):
    async def process(self, input: Input, request: Request) -> Output:
        if not isinstance(input, dict):
            return Response("Archive request must be an object", 400)
        action = input.get("action", "get")
        try:
            if action == "get":
                return {"ok": True, "archived": get_archived()}
            if action == "archive":
                return archive_chat(input.get("context_id"))
            if action == "unarchive":
                return unarchive_chat(input.get("context_id"))
            if action == "archive_bulk":
                return archive_bulk(input.get("context_ids"), input.get("project_name"))
            if action == "archive_idle":
                return archive_idle(input.get("project_name"), input.get("days"))
            return Response("Invalid archive action", 400)
        except ArchiveValidationError as exc:
            return Response(str(exc), 400)
        except ArchiveNotFoundError as exc:
            return Response(str(exc), 404)
        except ArchiveConflictError as exc:
            return Response(str(exc), 409)

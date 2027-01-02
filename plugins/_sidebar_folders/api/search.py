import asyncio

from agent import AgentContext, AgentContextType
from helpers.api import ApiHandler, Request, Response
from helpers.task_scheduler import TaskScheduler
from plugins._sidebar_folders.helpers.archive import get_archived
from plugins._sidebar_folders.helpers.search import search_contexts


class Search(ApiHandler):
    async def process(self, input: dict, request: Request):
        if not isinstance(input, dict):
            return Response("Search request must be an object.", status=400)
        query = input.get("query", "")
        if not isinstance(query, str) or len(query) > 200:
            return Response("Query must be text of at most 200 characters.", status=400)
        include_archived = input.get("include_archived", False)
        if not isinstance(include_archived, bool):
            return Response("include_archived must be a boolean.", status=400)
        query = query.strip()
        if not query:
            return {"matches": []}
        archived = {} if include_archived else get_archived(prune=False)
        contexts = [
            context
            for context in AgentContext.all()
            if context.type != AgentContextType.BACKGROUND
            and (context.type != AgentContextType.USER or context.id not in archived)
        ]
        titles = {task.uuid: task.name for task in TaskScheduler.get().get_tasks() if task.is_dedicated()}
        return {"matches": await asyncio.to_thread(search_contexts, contexts, query, titles)}

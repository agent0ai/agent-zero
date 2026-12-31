import asyncio
import json
import sys

from helpers.errors import handle_error
from helpers.files import get_base_dir
from helpers.strings import truncate_text
from helpers.tool import Tool, Response
from plugins._search_engine.hooks import validate_query

SEARCH_ENGINE_RESULTS = 10
CLI_MODULE = "plugins._search_engine.search"

class SearchEngine(Tool):

    async def execute(self, query="", **kwargs):
        result = await self.run_search(query)

        await self.agent.handle_intervention(result)  # wait for intervention and handle it, if paused

        return Response(message=result, break_loop=False)

    async def run_search(self, query):
        log = getattr(self, "log", None)

        def progress(message):
            if log:
                log.update(kvps={**self.args, "Search status": message})

        try:
            validate_query(query)
            results = await run_cli(str(query), progress)
        except Exception as e:
            results = e
        finally:
            if log:
                log.update(kvps=self.args)
        return self.format_result(results)

    def format_result(self, result):
        if isinstance(result, Exception):
            handle_error(result)
            return f"Search Engine search failed: {str(result)}"
        if isinstance(result, str):
            return result

        outputs = []
        for item in (result or {}).get("results", []):
            if not isinstance(item, dict):
                continue
            outputs.append(f"{item.get('title', '')}\n{item.get('url', '')}\n{item.get('content', '')}")

        if not outputs and isinstance(result, dict) and "results" in result:
            unavailable = result.get("unresponsive_engines") or []
            details = "; ".join(": ".join(map(str, item)) for item in unavailable if isinstance(item, (list, tuple)))
            return "No search results found." + (f" Unavailable engines: {truncate_text(details, 1000)}" if details else "")
        return "\n\n".join(outputs[:SEARCH_ENGINE_RESULTS]).strip()

    def get_log_object(self):
        return self.agent.context.log.log(
            type="search_engine",
            heading=self.get_heading(),
            content="",
            kvps=self.args,
        )

    def get_heading(self):
        query = str(self.args.get("query") or "").strip()
        text = f"Searching: {truncate_text(query, 60)}" if query else "Searching"
        return f"icon://search {text}"


async def run_cli(query, progress):
    # the CLI owns provider selection, dotenv keys and sandbox lifecycle; a subprocess keeps its stdout capture isolated
    process = await asyncio.create_subprocess_exec(
        sys.executable, "-m", CLI_MODULE, query,
        cwd=get_base_dir(),
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )

    async def read_errors():
        lines = []
        async for line in process.stderr:
            text = line.decode(errors="replace").strip()
            if text:
                lines.append(text)
                progress(text)
        return "\n".join(lines)

    try:
        stdout, stderr = await asyncio.gather(process.stdout.read(), read_errors())
        await process.wait()
    except BaseException:
        # reap the killed CLI so a cancelled search does not leave a zombie
        process.kill()
        await process.wait()
        raise
    return parse_result(stdout.decode(errors="replace"), stderr, process.returncode)


def parse_result(stdout, stderr, returncode):
    payload = None
    for line in reversed(stdout.strip().splitlines()):
        try:
            payload = json.loads(line)
            break
        except ValueError:
            continue
    if isinstance(payload, dict) and payload.get("error"):
        raise RuntimeError(str(payload["error"]))
    if returncode or not isinstance(payload, dict):
        error = stderr.strip().splitlines()[-1] if stderr.strip() else f"search CLI exited {returncode} without a result"
        raise RuntimeError(truncate_text(error, 600))
    return payload

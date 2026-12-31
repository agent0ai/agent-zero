import json
import uuid

from helpers.tool import Tool, Response, coerce_bool
from helpers import parallel_tools
from helpers.errors import InterventionException
from helpers.log import LogItem
from helpers.print_style import PrintStyle
from helpers.strings import sanitize_string

_ERROR_HEADING = "icon://error Parallel jobs failed"

_ACTION_LABELS = {
    "await": "Awaiting",
    "wait": "Awaiting",
    "collect": "Collecting",
    "cancel": "Cancelling",
    "start": "Starting",
    "background": "Starting",
}


def _action_label(action: str) -> str:
    return _ACTION_LABELS.get(action, "Awaiting")


def _action_kvps(action: str) -> dict:
    return {"action": action} if action else {}


class ParallelTool(Tool):
    async def before_execution(self, **kwargs):
        self.log = None

    async def after_execution(self, response: Response, **kwargs):
        text = sanitize_string(response.message.strip())
        try:
            # Stored as an object, so history escapes each job result once, not twice.
            result = json.loads(text)
        except ValueError:
            result = text
        self.agent.hist_add_tool_result(
            self.name,
            result,
            **(response.additional or {}),
        )
        await parallel_tools.collect_parallel_jobs(
            self.agent,
            getattr(self, "_collect_job_ids", []),
            promote_parent_history=True,
        )

    def _log_step(self, heading: str, content: str, kvps: dict) -> LogItem | None:
        # job actions, pending waits and errors get a visible process step; a successful start stays silent
        try:
            return self.agent.context.log.log(
                type="parallel",
                heading=heading,
                content=content,
                kvps=kvps,
                id=str(uuid.uuid4()),
                update_progress="none",
            )
        except Exception as exc:
            # best-effort logging must not break the tool, but a silent failure hides broken log plumbing
            PrintStyle.warning(f"Parallel process step could not be logged: {exc}")
            return None

    def _update_step(self, item: LogItem, heading: str, content: str, kvps: dict) -> None:
        try:
            item.update(heading=heading, content=content, kvps=kvps)
        except Exception as exc:
            # finishing an in-place step must not break the tool either
            PrintStyle.warning(f"Parallel process step could not be updated: {exc}")

    def _error_response(self, message: str, kvps: dict) -> Response:
        self._log_step(_ERROR_HEADING, message, kvps)
        return Response(message=message, break_loop=False)

    def _log_pending(self, action: str, job_ids: list[str]) -> LogItem | None:
        # a blocking wait shows an active step while jobs run, finished in place on resolution
        return self._log_step(
            f"icon://schedule {_action_label(action)} parallel jobs",
            "",
            {"action": action, "job_ids": [str(job_id) for job_id in job_ids]},
        )

    def _log_action(self, action: str, results: list[dict], item: LogItem | None = None) -> None:
        job_ids = [str(result.get("job_id")) for result in results]
        lines = [
            f"{result.get('job_id')}: {result.get('state')}" for result in results
        ]
        icon = "close" if action == "cancel" else "check_circle"
        heading = f"icon://{icon} {_action_label(action)} parallel jobs"
        kvps = {"action": action, "job_ids": job_ids}
        if item is None:
            self._log_step(heading, "\n".join(lines), kvps)
        else:
            self._update_step(item, heading, "\n".join(lines), kvps)

    async def execute(self, **kwargs) -> Response:
        self._collect_job_ids = []
        args = {**self.args, **kwargs}
        action = str(args.get("action") or "").strip().lower()

        pending_step = None
        try:
            timeout = parallel_tools.coerce_timeout(args.get("timeout"))
            job_ids = parallel_tools.normalize_job_ids(args.get("job_ids"))

            if action == "cancel":
                results = await parallel_tools.cancel_parallel_jobs(self.agent, job_ids)
                self._log_action("cancel", results)
                return Response(
                    message=parallel_tools.format_parallel_results(results),
                    break_loop=False,
                )

            raw_calls = parallel_tools.extract_tool_calls(args)
            started_jobs = []
            if raw_calls is not None:
                calls = parallel_tools.normalize_parallel_tool_calls(raw_calls)
                started_jobs = await parallel_tools.start_parallel_jobs(self.agent, calls)

            started_job_ids = [job.id for job in started_jobs]
            all_job_ids = [*job_ids, *started_job_ids]

            if not all_job_ids:
                return self._error_response(
                    "Error: provide `tool_calls` to start parallel jobs, "
                    "or `job_ids` to await/cancel existing jobs.",
                    _action_kvps(action),
                )

            wait_default = action not in {"start", "background", "collect"}
            wait = coerce_bool(args.get("wait"), wait_default)
            if action in {"await", "wait"}:
                wait = True

            if not wait and started_job_ids:
                # Quick jobs finish within the grace, so their results return with this call.
                await parallel_tools.await_parallel_jobs(
                    self.agent,
                    started_job_ids,
                    timeout=parallel_tools.QUICK_RESULT_GRACE_SECONDS,
                    collect=False,
                )

            if raw_calls is None:
                pending_step = self._log_pending(action or "await", all_job_ids)
            results = await parallel_tools.await_parallel_jobs(
                self.agent,
                all_job_ids,
                timeout=timeout,
                collect=False,
                wait=wait,
            )
            # Jobs can finish during intervention handling before after_execution.
            # Only consume results included in this response.
            self._collect_job_ids = [
                result["job_id"]
                for result in results
                if result["state"] in parallel_tools.TERMINAL_STATES
            ]
            if raw_calls is None:
                self._log_action(action or "await", results, pending_step)
            return Response(
                message=parallel_tools.format_parallel_results(results),
                break_loop=False,
            )
        except ValueError as exc:
            message = f"Error: {exc}"
            if pending_step is not None:
                # the waiting row becomes the error instead of lingering as active
                self._update_step(
                    pending_step, _ERROR_HEADING, message, _action_kvps(action)
                )
                return Response(message=message, break_loop=False)
            return self._error_response(message, _action_kvps(action))
        except InterventionException:
            # a user message ends the wait, not the jobs, which keep running and can be awaited again
            if pending_step is not None:
                label = _action_label(action or "await").lower()
                self._update_step(
                    pending_step,
                    f"icon://pause Stopped {label} parallel jobs",
                    "The jobs keep running.",
                    {"action": action or "await", "job_ids": all_job_ids},
                )
            raise
        except Exception as exc:
            # unexpected failures must not leave a pending row running forever
            if pending_step is not None:
                self._update_step(
                    pending_step,
                    _ERROR_HEADING,
                    f"Error: {exc}",
                    _action_kvps(action),
                )
            raise

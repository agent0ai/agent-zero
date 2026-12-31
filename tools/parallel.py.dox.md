# parallel.py DOX

## Purpose

- Own the `parallel.py` agent tool.
- This tool wraps independent tool calls so they can be started together, awaited by job ID, collected, or canceled.
- Keep this file-level DOX profile synchronized with `parallel.py` because this directory is intentionally flat.

## Ownership

- `parallel.py` owns the runtime implementation.
- `parallel.py.dox.md` owns durable notes about responsibilities, contracts, side effects, and verification for that implementation.
- Classes:
- `ParallelTool` (`Tool`)
  - `async execute(self, tool_calls=..., calls=..., items=..., job_ids=..., wait=..., action=..., timeout=..., **kwargs)`
  - `async before_execution(self, **kwargs)`
  - `async after_execution(self, response, **kwargs)`

## Runtime Contracts

- Tool modules must define `helpers.tool.Tool` subclasses and return `helpers.tool.Response` from `execute(...)`.
- Wrapped items use the same schema as normal tool calls: a tool name plus arguments.
- The tool is intended for independent calls only; dependent operations remain sequential.
- Independent calls should share one batch even when they use different tools; split only for dependencies, ordering, shared mutable state, or parent-context state/tool-availability changes.
- `document_query` is intentionally excluded from wrapped calls because it is too heavy for parallel workers and must be called sequentially.
- `response` is excluded because a wrapped response cannot end the parent message loop; final responses must be top-level calls.
- `skills_tool` load and callables from skills not yet loaded are excluded because a worker cannot change the parent chat's loaded skills.
- `action="start"` starts calls and optionally waits according to `wait`.
- `wait=false` gives newly started jobs `QUICK_RESULT_GRACE_SECONDS` to finish, then returns the same result payload as an await: finished jobs carry their results and are collected, the rest are listed as running without a wait-timeout flag.
- A terminal job's shell closes with its command. That ends everything it left in the background in a sandbox, even under `nohup` or `setsid`, so the prompt asks for foreground commands with `wait: false`, which keep running until they finish or are cancelled.
- `action="await"` waits for requested job IDs until completion or `timeout`; timeout returns running job handles without canceling them.
- `action="collect"` returns completed job results without waiting.
- `action="cancel"` requests cancellation for requested job IDs.
- Legacy action values `background` (start with `wait=false`) and `wait` (same as `await`) still resolve; prompts document only canonical `start`/`await`/`collect`/`cancel`.
- Recursive use of `parallel` from inside a direct background tool worker is blocked before execution; numbered subordinate child chats can use normal child-chat tools, including `parallel`, to create their next-level descendants.
- Wrapped `call_subordinate` uses the same lifecycle as a top-level call. `job_id` identifies one parallel invocation, while its returned `context_id` identifies the reusable child agent for later `reset=false` calls.
- The wrapper tool logs no process step when it starts jobs successfully; each wrapped child call owns the visible log row, and the wrapper result is recorded only in model history.
- Actions on existing jobs (`await`, `collect`, `cancel`) and every error log one `parallel` process step with the `PRL` badge and `message-util` class by `extensions/webui/get_message_handler/parallel-handler.js`, so it hides unless Show utility messages is enabled.
- A blocking `await`/`wait` on existing jobs first logs a pending process step whose heading leads with the action label (`Awaiting parallel jobs`, `Collecting parallel jobs`) and finishes the same log item in place with the matching heading when the wait resolves; a failed wait updates the same row into the error process step instead of leaving a lingering active row, while a user intervention finishes it as `Stopped awaiting parallel jobs` and re-raises, since the jobs keep running; pending and finished process steps carry the resolved action (`await` when the request named none), while error process steps leave `action` out of their kvps when the request named none.
- Step logging stays best-effort: a failed log or update call warns through `PrintStyle` instead of failing the tool or staying silent.
- A parent waiting on jobs polls `agent.handle_intervention()` between polls, so queued interventions and pauses reach the parent while jobs run.
- Collect only jobs reported as terminal in the wrapper response, after it enters model history. Jobs reported as pending or running stay available for the next call even if they finish before history is written. Append queued parent messages with their terminal result, preserving result-before-content ordering for native multimodal tools.

## Key Concepts

- `tool_calls`, `calls`, and `items` are accepted aliases for the wrapped call list; a valid JSON string encoding of the list is tolerated for provider/model recovery.
- Wrapped call items can use the same `tool_name`/`tool_args` shape as top-level agent replies; extra planning fields are ignored by normalization.
- `job_ids` can be supplied as a string or list when awaiting, collecting, or canceling existing jobs.
- The response is compact JSON intended for the model to read and continue with. History stores it as an object, not as JSON text, so job results are escaped once when history is rendered; plain error replies stay strings.
- Images a wrapped tool returned follow the wrapper result as their own messages, in job order.
- Visible child rows are emitted by `helpers/parallel_tools.py` before each background job starts.

## Work Guidance

- Keep output concise enough for message history while preserving job IDs, statuses, and results.
- Coordinate tool argument or output changes with `prompts/agent.system.tool.parallel.md`, prompt contract tests, and helper tests.
- Avoid adding tool-specific execution logic here; shared execution behavior belongs in `helpers/parallel_tools.py`.

## Verification

- Run targeted tool and prompt-contract tests after changing behavior.
- Run a live WebUI or CLI chat that invokes `parallel` with multiple subordinate jobs.

## Child DOX Index

No child DOX files.

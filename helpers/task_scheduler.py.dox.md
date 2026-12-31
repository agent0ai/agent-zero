# task_scheduler.py DOX

## Purpose

- Own the `task_scheduler.py` helper module.
- This module models, serializes, schedules, runs, and persists scheduled tasks.
- Keep this file-level DOX profile synchronized with `task_scheduler.py` because this directory is intentionally flat.

## Ownership

- `task_scheduler.py` owns the runtime implementation.
- `task_scheduler.py.dox.md` owns durable notes about responsibilities, contracts, side effects, and verification for that implementation.
- Classes:
- `TaskState` (`str`, `Enum`)
- `TaskType` (`str`, `Enum`)
- `TaskSchedule` (`BaseModel`)
  - `to_crontab(self) -> str`
  - `parse_cron(self) -> CronTab` raises `InvalidCronSchedule` for invalid fields.
- `TaskPlan` (`BaseModel`)
  - `create(cls, todo: list[datetime] | None=..., in_progress: datetime | None=..., done: list[datetime] | None=...)`
  - `add_todo(self, launch_time: datetime)`
  - `set_in_progress(self, launch_time: datetime)`
  - `set_done(self, launch_time: datetime)`
  - `get_next_launch_time(self) -> datetime | None`
  - `should_launch(self) -> datetime | None`
- `BaseTask` (`BaseModel`)
  - `update(self, name: str | None=..., state: TaskState | None=..., system_prompt: str | None=..., prompt: str | None=..., attachments: list[str] | None=..., last_run: datetime | None=..., last_result: str | None=..., context_id: str | None=..., **kwargs)`
  - `check_schedule(self, frequency_seconds: float=...) -> bool`
  - `get_next_run(self) -> datetime | None`
  - `is_dedicated(self) -> bool`
  - `get_next_run_minutes(self) -> int | None`
  - `async on_run(self)`
  - `async on_finish(self)`
  - `async on_error(self, error: str)`
- `AdHocTask` (`BaseTask`)
  - `create(cls, name: str, system_prompt: str, prompt: str, token: str, attachments: list[str] | None=..., context_id: str | None=..., project_name: str | None=..., project_color: str | None=..., agent_profile: str | None=...)`
  - `update(self, name: str | None=..., state: TaskState | None=..., system_prompt: str | None=..., prompt: str | None=..., attachments: list[str] | None=..., last_run: datetime | None=..., last_result: str | None=..., context_id: str | None=..., token: str | None=..., **kwargs)`
- `ScheduledTask` (`BaseTask`)
  - `create(cls, name: str, system_prompt: str, prompt: str, schedule: TaskSchedule, attachments: list[str] | None=..., context_id: str | None=..., timezone: str | None=..., project_name: str | None=..., project_color: str | None=..., agent_profile: str | None=...)`
  - `update(self, name: str | None=..., state: TaskState | None=..., system_prompt: str | None=..., prompt: str | None=..., attachments: list[str] | None=..., last_run: datetime | None=..., last_result: str | None=..., context_id: str | None=..., schedule: TaskSchedule | None=..., **kwargs)`
  - `check_schedule(self, frequency_seconds: float=...) -> bool`
  - `get_next_run(self) -> datetime | None`
- `PlannedTask` (`BaseTask`)
  - `create(cls, name: str, system_prompt: str, prompt: str, plan: TaskPlan, attachments: list[str] | None=..., context_id: str | None=..., project_name: str | None=..., project_color: str | None=..., agent_profile: str | None=...)`
  - `update(self, name: str | None=..., state: TaskState | None=..., system_prompt: str | None=..., prompt: str | None=..., attachments: list[str] | None=..., last_run: datetime | None=..., last_result: str | None=..., context_id: str | None=..., plan: TaskPlan | None=..., **kwargs)`
  - `check_schedule(self, frequency_seconds: float=...) -> bool`
  - `get_next_run(self) -> datetime | None`
  - `async on_run(self)`
  - `async on_finish(self)`
  - `async on_success(self, result: str)`
  - `async on_error(self, error: str)`
- `SchedulerTaskList` (`BaseModel`)
  - `get(cls) -> 'SchedulerTaskList'`
  - `async reload(self) -> 'SchedulerTaskList'`
  - `async add_task(self, task: Union[ScheduledTask, AdHocTask, PlannedTask]) -> 'SchedulerTaskList'`
  - `async save(self) -> 'SchedulerTaskList'`
  - `async update_task_by_uuid(self, task_uuid: str, updater_func: Callable[[Union[ScheduledTask, AdHocTask, PlannedTask]], None], verify_func: Callable[[Union[ScheduledTask, AdHocTask, PlannedTask]], bool]=...) -> Union[ScheduledTask, AdHocTask, PlannedTask] | None`
  - `get_tasks(self) -> list[Union[ScheduledTask, AdHocTask, PlannedTask]]`
  - `get_tasks_by_context_id(self, context_id: str, only_running: bool=...) -> list[Union[ScheduledTask, AdHocTask, PlannedTask]]`
  - `async get_due_tasks(self) -> list[Union[ScheduledTask, AdHocTask, PlannedTask]]`
- `TaskScheduler` (no explicit base class)
  - `get(cls) -> 'TaskScheduler'`
  - `cancel_running_task(self, task_uuid: str, terminate_thread: bool=...) -> bool`
  - `cancel_tasks_by_context(self, context_id: str, terminate_thread: bool=...) -> bool`
  - `async reload(self)`
  - `get_tasks(self) -> list[Union[ScheduledTask, AdHocTask, PlannedTask]]`
  - `get_tasks_by_context_id(self, context_id: str, only_running: bool=...) -> list[Union[ScheduledTask, AdHocTask, PlannedTask]]`
  - `async add_task(self, task: Union[ScheduledTask, AdHocTask, PlannedTask]) -> 'TaskScheduler'`
  - `async remove_task_by_uuid(self, task_uuid: str) -> 'TaskScheduler'`
- Top-level functions:
- `normalize_schedule_timezone(timezone_name: str | None) -> str`
- `_now() -> datetime`
- `_localize_task_datetime(dt: datetime) -> datetime`
- `_set_context_task(context: AgentContext, deferred_task: DeferredTask) -> None`: Use a scheduler run as its chat's `context.task` until the run ends.
- `serialize_datetime(dt: Optional[datetime]) -> Optional[str]`: Serialize a datetime object to ISO format string in the user's timezone.
- `parse_datetime(dt_str: Optional[str]) -> Optional[datetime]`: Parse ISO format datetime string with timezone awareness.
- `serialize_task_schedule(schedule: TaskSchedule) -> Dict[str, str]`: Convert TaskSchedule to a standardized dictionary format.
- `parse_task_schedule(schedule_data: Dict[str, str]) -> TaskSchedule`: Parse dictionary into TaskSchedule with validation.
- `serialize_task_plan(plan: TaskPlan) -> Dict[str, Any]`: Convert TaskPlan to a standardized dictionary format.
- `parse_task_plan(plan_data: Dict[str, Any]) -> TaskPlan`: Parse dictionary into TaskPlan with validation.
- `serialize_task(task: Union[ScheduledTask, AdHocTask, PlannedTask]) -> Dict[str, Any]`: Standardized serialization for task objects with proper handling of all complex types.
- `serialize_tasks(tasks: list[Union[ScheduledTask, AdHocTask, PlannedTask]]) -> list[Dict[str, Any]]`: Serialize a list of tasks to a list of dictionaries.
- `deserialize_task(task_data: Dict[str, Any], task_class: Optional[Type[T]]=...) -> T`: Deserialize dictionary into appropriate task object with validation.
- Notable constants/configuration names: `SCHEDULER_FOLDER`, `LOCAL_TIMEZONE_ALIASES`, `T`.

## Runtime Contracts

- Planned tasks run once per distinct launch instant, earliest first. Creation, JSON/YAML reload and `add_todo` exclude completed and in-progress times from `todo`. Equal instants with different UTC offsets share one slot. Both occurrences of a repeated local hour remain distinct. Explicit retries remain available.
- Recurring tasks persist `schedule_anchor`, the timestamp after which to find the next cron occurrence. Idle overdue tasks run once on the next tick, coalescing all missed occurrences. No startup-specific runner or one-minute lookback is used. The displayed `next_run` retains the overdue occurrence until it is claimed.
- Legacy tasks without an anchor use the latest of creation, update and last-run timestamps. JSON/YAML persistence and public serializers preserve the anchor. Cron arithmetic uses the task timezone and a UTC duration so crossing a daylight-saving offset does not shift the scheduled local hour.
- Creating a recurring task or saving schedule edits validates cron before persistence. A saved task with invalid cron stays editable, reports `schedule_error` and a null `next_run`, and is skipped by automatic dispatch. Reading it preserves its stored state and last result. Valid recurring tasks serialize `schedule_error` as null.
- A changed cron/timezone or task-state transition resets the anchor; unchanged editor fields and name/prompt edits preserve it. Claim, completion and cancellation consume intervening occurrences. Re-enabling a disabled task starts from re-enablement, and long-running tasks do not replay slots missed during execution. A failed recurring task keeps its error state and last result, and runs again at its next occurrence; the failed occurrence is never replayed. Failed ad-hoc and planned tasks, and tasks left running after interruption, require explicit recovery, not automatic replay of potentially completed effects.
- Automatic dispatch rechecks runnable/due status against saved state when claiming a task, so deletion, disablement, rescheduling or a completed manual run invalidate a stale selection. A task UUID has at most one registered worker in the scheduler process. Existing single-runtime ownership applies; this is not a distributed scheduler lock.
- `BaseTask.plugin_name` optionally routes a task to that enabled plugin's `run_scheduled_task(task, cancel_event)` hook, in a worker thread, instead of creating a chat or calling a model. The hook returns its result as a string and cooperatively checks `cancel_event`; cancellation waits for the worker before releasing task ownership and remains cancellation if the hook raises while stopping. Missing/disabled plugins and missing handlers fail closed, without agent fallback. Standard scheduling, state, results and persistence remain owned by this engine; serializers preserve the plugin owner and legacy tasks default to agent execution.
- Plugin tasks reject changes to model prompts and attachments; unchanged form values remain compatible with the standard editor. Plugin task creation skips chat initialization, while schedule/name/state editing and result inspection use the normal scheduler UI.
- `SchedulerTaskList` keeps `usr/scheduler/tasks.json` as its default and prefers it when both formats exist. An existing `tasks.yaml` is supported when no JSON file exists; saves use the same selection and format. Loading never migrates, renames, or creates a second file.
- JSON retains its existing Pydantic parser and `helpers.files` persistence path. Optional YAML uses `helpers.yaml` with the same task models. Invalid data raises before replacing the in-memory task list; YAML comments and formatting are regenerated on save.
- `agent_profile` records the profile of the agent that created the task. A missing task chat is created with that profile, so its tool policy still applies; tasks without one, such as those created in the WebUI or saved by older versions, use the default profile.
- Scheduler runs persist their owning task UUID in chat context data as `scheduler_task_uuid`. The `Agent.monologue/end` extension uses this association to atomically change an errored task to idle and persist its recovered result after a successful main-agent chat continuation. Legacy dedicated chats use their context ID as the task UUID; shared chats need the explicit association to avoid updating unrelated tasks. Failed continuations, subordinate results, and tasks no longer in error are ignored. Normal scheduler runs retain their existing callbacks and plan progression.
- A scheduler run is its chat's `context.task` until it ends, unless that chat already has a live task, which stays in place. Running state, Stop, nudges, message interventions and the `message_loop_end`/`monologue_end` hooks therefore cover scheduled runs; a message sent to the chat during a run becomes an intervention instead of a second monologue. When the run ends, a done callback restores the previous task if `context.task` is still the run, so later chat turns do not reuse the scheduler's task and event loop. The same callback calls `mark_dirty_all`, like the `AgentContext.run_task` end hook does for chat turns: unless the run is cancelled, its own last dirty mark (from `on_finish()`) comes while it is still alive, so without this the WebUI's last push could still show the chat as running. On success the run's task resolves to the monologue result; after a handled failure it resolves to `None`; Stop and nudges cancel it.
- Scheduler runs call `agent.monologue()` directly, so `process_chain_end` hooks, including queued-message auto-send, do not run after them.
- Helper modules own reusable framework APIs and must preserve public callers unless all callers, tests, and docs are updated together.
- Update this file whenever public functions, classes, persistence behavior, path/security assumptions, side effects, or cross-module contracts change.
- Observed side-effect areas: filesystem reads, filesystem writes, filesystem deletion, network calls, settings/state persistence, secret handling, scheduler state.
- Imported dependency areas include: `agent`, `asyncio`, `crontab`, `datetime`, `enum`, `helpers`, `helpers.defer`, `helpers.files`, `helpers.localization`, `helpers.persist_chat`, `helpers.print_style`, `initialize`, `nest_asyncio`, `os`, `os.path`, `pydantic`.

## Key Concepts

- Important called helpers/classes observed in the source: `nest_asyncio.apply`, `TypeVar`, `str.strip`, `callable`, `datetime.now`, `tzinfo.localize`, `Field`, `PrivateAttr`, `Localization.get.serialize_datetime`, `normalize_schedule_timezone`, `Localization.get.get_timezone`, `pytz.timezone`, `now`, `localize`, `cls`, `_localize_task_datetime`, `self.todo.pop`, `self.get_next_launch_time`, `super.__init__`, `threading.RLock`.
- Keep request/response, tool, or helper semantics documented here at the same time as source changes.

## Work Guidance

- Preserve public helper APIs used by core code and plugins unless every caller is updated.
- Keep path, auth, secret, persistence, network, and subprocess behavior explicit and bounded.
- Prefer adding cohesive helper functions here only when behavior is reused across modules.

## Verification

- Run targeted tests for changed helper behavior; run security regressions for auth, filesystem, WebSocket, tunnel, upload, or secret-handling helpers.
- Related tests observed by source search:
  - `tests/test_task_scheduler_timezone.py`
  - `tests/test_task_scheduler_catchup.py`
  - `tests/test_task_scheduler_planned.py`
  - `tests/test_task_scheduler_recovery.py`
  - `tests/test_task_scheduler_context_task.py`
  - `tests/test_scheduler_editor.py`
  - `tests/test_timezone_regressions.py`
  - `tests/test_tool_action_contracts.py`

## Child DOX Index

No child DOX files.

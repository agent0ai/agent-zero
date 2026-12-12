from abc import abstractmethod
from typing import Any, Awaitable, Callable, Type, TypedDict, TYPE_CHECKING, cast
from helpers import modules, files
from helpers import cache
from functools import partial, wraps
from dataclasses import dataclass, field
import asyncio
import inspect
import os

from helpers.print_style import PrintStyle

if TYPE_CHECKING:
    from agent import Agent


DEFAULT_EXTENSIONS_FOLDER = "python/extensions"
USER_EXTENSIONS_FOLDER = "usr/extensions"

_EXTENSIONS_CACHE_AREA = "extension_folder_classes(extensions)"
_CLASSES_CACHE_AREA = "extension_classes(extensions)"
_WEBUI_MANIFEST_CACHE_AREA = "webui_extension_manifest(extensions)(plugins)"
_WEBUI_MANIFEST_SUFFIXES = {
    "html": (".html", ".htm", ".xhtml"),
    "js": (".js", ".mjs"),
}
# cache.toggle_area(_EXTENSIONS_CACHE_AREA, False)
# cache.toggle_area(_CLASSES_CACHE_AREA, False)


class _Unset:
    pass


_UNSET = _Unset()
_EXTENSIONS_LOG_COUNTS: dict[str, int] = {}


# debug - extensions call counter
def _log_extension_call(name: str):
    try:
        every = int(os.getenv("EXTENSIONS_LOG", "0"))
    except ValueError:
        return

    if every <= 0:
        return

    _EXTENSIONS_LOG_COUNTS[name] = _EXTENSIONS_LOG_COUNTS.get(name, 0) + 1
    _EXTENSIONS_LOG_COUNTS["_total"] = _EXTENSIONS_LOG_COUNTS.get("_total", 0) + 1

    if _EXTENSIONS_LOG_COUNTS["_total"] % every == 0:
        for key, count in _EXTENSIONS_LOG_COUNTS.items():
            print(f"{str(count):<6} {key}")


class CallData(TypedDict):
    args: tuple
    kwargs: dict
    result: Any
    exception: BaseException | None


@dataclass
class Call:
    """Optional wrapper context. Legacy hooks receive the same plain data dict."""

    func: Callable
    data: CallData
    extras: dict[str, Any] = field(default_factory=dict)


def extensible(func):
    """Run scoped _functions/<module>/<qualname>/{wrap,start,end} hooks.

    A wrap extension's execute(call, proceed) surrounds start, original and
    end. Return proceed() (await it for async targets) or a replacement.
    Each proceed starts a fresh attempt with the current arguments.
    Start and end still receive only data, with mutable args, kwargs, result
    and exception. Setting a start result skips the original, including None.
    """
    module = [part for part in (getattr(func, "__module__", "") or "").split(".") if part]
    name = [part for part in getattr(func, "__qualname__", "").split(".") if part and part != "<locals>"]
    if not module or not name:
        return func
    base = os.path.join("_functions", *module, *name)
    start_point = os.path.join(base, "start")
    end_point = os.path.join(base, "end")
    wrap_point = os.path.join(base, "wrap")

    def _get_agent(args, kwargs):
        from agent import Agent

        candidate = kwargs.get("agent")
        if isinstance(candidate, Agent) and bool(getattr(candidate, "__dict__", None)):
            return candidate

        for a in args:
            if isinstance(a, Agent) and bool(getattr(a, "__dict__", None)):
                return a

        return None

    def _dispatch(run, args, kwargs):
        agent = _get_agent(args, kwargs)
        data: CallData = {"args": args, "kwargs": kwargs, "result": _UNSET, "exception": None}
        # A partial Agent has no plugin scope yet. Leave its existing dispatch intact.
        if agent is not None and not hasattr(agent, "config"):
            return run(agent, data)
        wrappers = _get_extension_classes(wrap_point, agent=agent)
        if not wrappers:
            return run(agent, data)
        call = Call(func, data)

        def proceed():
            data["result"], data["exception"] = _UNSET, None
            return run(agent, data)

        for cls in reversed(wrappers):
            if run is _run_sync and inspect.iscoroutinefunction(cls.execute):
                raise ValueError(f"Async wrapper {cls.__name__} on sync function")
            proceed = partial(cls(agent=agent).execute, call=call, proceed=proceed)
        return proceed()

    def _process_result(data):
        exc = data.get("exception")
        if isinstance(exc, BaseException):
            raise exc

        return data.get("result")

    def _call_original(data):
        args = data.get("args")
        kwargs = data.get("kwargs")
        if not isinstance(args, tuple):
            args = (args,)
        if not isinstance(kwargs, dict):
            kwargs = {}
        return func(*args, **kwargs)

    async def _run_async(agent, data):
        await call_extensions_async(start_point, agent=agent, data=data)
        if _process_result(data) is _UNSET:
            try:
                data["result"] = await _call_original(data)
            except asyncio.CancelledError as exc:
                data["exception"] = exc
                try:
                    await call_extensions_async(end_point, agent=agent, data=data)
                finally:
                    raise exc
            except Exception as exc:
                data["exception"] = exc
        await call_extensions_async(end_point, agent=agent, data=data)
        result = _process_result(data)
        return None if result is _UNSET else result

    def _run_sync(agent, data):
        call_extensions_sync(start_point, agent=agent, data=data)
        if _process_result(data) is _UNSET:
            try:
                data["result"] = _call_original(data)
            except Exception as exc:
                data["exception"] = exc
        call_extensions_sync(end_point, agent=agent, data=data)
        result = _process_result(data)
        return None if result is _UNSET else result

    if inspect.iscoroutinefunction(func):
        @wraps(func)
        async def wrapped(*args, **kwargs):
            result = _dispatch(_run_async, args, kwargs)
            return await result if inspect.isawaitable(result) else result
    else:
        @wraps(func)
        def wrapped(*args, **kwargs):
            return _dispatch(_run_sync, args, kwargs)
    return wrapped


class Extension:

    def __init__(self, agent: "Agent|None", **kwargs):
        self.agent: "Agent|None" = agent
        self.kwargs = kwargs

    @abstractmethod
    def execute(self, **kwargs) -> Any:
        pass


async def call_extensions_async(
    extension_point: str, agent: "Agent|None" = None, **kwargs
):
    _log_extension_call(extension_point)

    # fetch classes for this extension point and agent
    classes = _get_extension_classes(extension_point, agent=agent, **kwargs)

    # execute unique extensions
    for cls in classes:
        result = cls(agent=agent).execute(**kwargs)
        if isinstance(result, Awaitable):
            await result


def call_extensions_sync(extension_point: str, agent: "Agent|None" = None, **kwargs):
    _log_extension_call(extension_point)

    # fetch classes for this extension point and agent
    classes = _get_extension_classes(extension_point, agent=agent, **kwargs)

    # execute unique extensions
    for cls in classes:
        result = cls(agent=agent).execute(**kwargs)
        if isinstance(result, Awaitable):
            raise ValueError(
                f"Extension {cls.__name__} returned awaitable in sync mode"
            )


def get_webui_extensions(
    agent: "Agent | None", extension_point: str, filters: list[str] | None = None
):
    from helpers import subagents

    entries: list[str] = []
    effective_filters = filters or ["*"]

    # search for extension folders in all agent's paths
    folders = subagents.get_paths(
        agent,
        "extensions/webui",
        extension_point,
    )

    extensions = []

    for folder in folders:
        for filter in effective_filters:
            pattern = files.get_abs_path(folder, filter)
            extensions.extend(files.find_existing_paths_by_pattern(pattern))

    for extension in extensions:
        rel_path = files.deabsolute_path(extension)
        entries.append(rel_path)

    return entries


def get_webui_extension_manifest(
    agent: "Agent | None",
) -> dict[str, dict[str, list[str]]]:
    """Return every WebUI extension URL grouped by asset type and extension point."""
    from helpers import subagents

    cache_key = cache.determine_cache_key(agent)
    cached = cache.get(_WEBUI_MANIFEST_CACHE_AREA, cache_key)
    if cached is not None:
        return cached

    manifest: dict[str, dict[str, list[str]]] = {
        asset_type: {} for asset_type in _WEBUI_MANIFEST_SUFFIXES
    }
    roots = subagents.get_paths(agent, "extensions/webui")
    for root in roots:
        relative_files = sorted(files.list_files_in_dir_recursively(root))
        for asset_type, suffixes in _WEBUI_MANIFEST_SUFFIXES.items():
            for suffix in suffixes:
                for relative_file in relative_files:
                    if not relative_file.lower().endswith(suffix):
                        continue
                    extension_point = os.path.dirname(relative_file).replace(
                        os.sep, "/"
                    )
                    if not extension_point or extension_point == ".":
                        continue
                    absolute_path = files.get_abs_path(root, relative_file)
                    relative_path = files.deabsolute_path(absolute_path).replace(
                        os.sep, "/"
                    )
                    manifest[asset_type].setdefault(extension_point, []).append(
                        "/" + relative_path.lstrip("/")
                    )

    cache.add(_WEBUI_MANIFEST_CACHE_AREA, cache_key, manifest)
    return manifest


def _get_extension_classes(
    extension_point: str, agent: "Agent|None" = None, **kwargs
) -> list[Type[Extension]]:
    cache_key = cache.determine_cache_key(agent, extension_point)
    cached = cache.get(_CLASSES_CACHE_AREA, cache_key)
    if cached is not None:
        return cached

    from helpers import subagents

    # search for extension folders in all agent's paths
    paths = subagents.get_paths(agent, "extensions/python", extension_point)

    all_exts = [cls for path in paths for cls in _get_extensions(path)]

    # merge: first occurrence of file name is the override
    unique = {}
    for cls in all_exts:
        file = _get_file_from_module(cls.__module__)
        if file not in unique:
            unique[file] = cls
    classes = sorted(
        unique.values(), key=lambda cls: _get_file_from_module(cls.__module__)
    )
    cache.add(_CLASSES_CACHE_AREA, cache_key, classes)
    return classes


def _get_file_from_module(module_name: str) -> str:
    return module_name.split(".")[-1]


def _get_extensions(folder: str):
    folder = files.get_abs_path(folder)
    cached = cache.get(_EXTENSIONS_CACHE_AREA, folder)
    if cached is not None:
        return cached

    if not files.exists(folder):
        return []

    classes = modules.load_classes_from_folder(folder, "*", Extension)
    cache.add(_EXTENSIONS_CACHE_AREA, folder, classes)
    return classes


def register_extensions_watchdogs():
    from helpers import watchdog, projects

    def extensions_changed(items: list[watchdog.WatchItem]):
        cache.clear(_EXTENSIONS_CACHE_AREA)
        cache.clear(_CLASSES_CACHE_AREA)
        PrintStyle.debug("Extensions watchdog triggered:", items)

    # extensions and usr/extensions
    watchdog.add_watchdog(
        id="extensions_base",
        roots=[
            files.get_abs_path(files.EXTENSIONS_DIR),
            files.get_abs_path(files.USER_DIR, files.EXTENSIONS_DIR),
        ],
        handler=extensions_changed,
    )

    # usr/projects/**/extensions
    watchdog.add_watchdog(
        id="extensions_projects",
        roots=[projects.PROJECTS_PARENT_DIR],
        patterns=[f"*/{projects.PROJECT_META_DIR}/**/{files.EXTENSIONS_DIR}/**/*"],
        handler=extensions_changed,
    )

    # agents and usr/agents
    watchdog.add_watchdog(
        id="extensions_agents",
        roots=[
            files.get_abs_path(files.AGENTS_DIR),
            files.get_abs_path(files.USER_DIR, files.AGENTS_DIR),
        ],
        patterns=[f"*/{files.EXTENSIONS_DIR}/**/*"],
        handler=extensions_changed,
    )

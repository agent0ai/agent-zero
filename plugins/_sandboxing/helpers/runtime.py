from __future__ import annotations

import hashlib
import re
import threading
from pathlib import Path
from typing import Any

from helpers import files, plugins, projects, runtime
from helpers.sandbox_types import SandboxMount

from plugins._sandboxing.helpers.builtin_image import BUILTIN_IMAGE, LEGACY_BUILTIN_IMAGES

from plugins._sandboxing.helpers.images import (
    SandboxImageConfig,
    SandboxImageError,
    SandboxImageManager,
)
from plugins._sandboxing.helpers.manager import (
    SandboxConfig,
    SandboxError,
    SandboxManager,
    creation_type,
    validate_name,
)


PLUGIN_NAME = "_sandboxing"
_manager_lock = threading.RLock()
_manager: SandboxManager | None = None
_manager_config: tuple[SandboxConfig, SandboxImageConfig] | None = None


def normalize_config(value: dict[str, Any] | None) -> dict[str, Any]:
    raw = value if isinstance(value, dict) else {}
    default_image = str(raw.get("default_image") or BUILTIN_IMAGE).strip()
    if default_image in LEGACY_BUILTIN_IMAGES:
        default_image = BUILTIN_IMAGE
    default_type = str(raw.get("default_type", "auto")).strip().lower()
    default_network = str(raw.get("default_network", "host")).strip().lower()
    default_sandbox = str(raw.get("default_sandbox") or "default").strip()
    try:
        validate_name(default_sandbox)
    except SandboxError:
        default_sandbox = "default"
    store = Path(files.get_abs_path("sandboxes"))

    return {
        "proot_path": str(raw.get("proot_path") or "/usr/local/bin/a0-proot").strip(),
        "skopeo_path": str(raw.get("skopeo_path") or "/usr/bin/skopeo").strip(),
        "umoci_path": str(raw.get("umoci_path") or "/usr/bin/umoci").strip(),
        "default_image": default_image,
        "registry_auth_file": str(raw.get("registry_auth_file") or "").strip(),
        "image_cache_dir": str(raw.get("image_cache_dir") or f"{store}/images").strip(),
        "state_dir": str(raw.get("state_dir") or store).strip(),
        "uid_registry": str(raw.get("uid_registry") or store / "uids").strip(),
        "shared_dir": str(raw.get("shared_dir") or "usr/sandbox-shared").strip(),
        "default_sandbox": default_sandbox,
        "default_type": default_type
        if default_type in {"auto", "temporary", "permanent"}
        else "auto",
        "default_network": default_network
        if default_network in {"host", "none"}
        else "host",
        "temporary_lifetime_days": _positive_float(
            raw.get("temporary_lifetime_days"), 7.0
        ),
        "image_lifetime_days": _positive_float(raw.get("image_lifetime_days"), 30.0),
        "image_pull_timeout": _positive_float(raw.get("image_pull_timeout"), 900.0),
        "image_unpack_timeout": _positive_float(
            raw.get("image_unpack_timeout"), 900.0
        ),
        "max_image_bytes": max(
            1_048_576, _integer(raw.get("max_image_bytes"), 17_179_869_184)
        ),
        "start_timeout": _positive_float(raw.get("start_timeout"), 8.0),
        "stop_timeout": _positive_float(raw.get("stop_timeout"), 3.0),
        "exec_timeout": _positive_float(raw.get("exec_timeout"), 600.0),
        "max_output_bytes": max(4096, _integer(raw.get("max_output_bytes"), 1_048_576)),
    }


def manager_config(
    *, agent: object | None = None
) -> tuple[SandboxConfig, SandboxImageConfig]:
    raw = normalize_config(plugins.get_plugin_config(PLUGIN_NAME, agent=agent) or {})
    state_dir = _absolute_path(raw["state_dir"])
    instance_id = runtime.get_persistent_id()
    instances_dir = state_dir / "instances"
    if state_dir != _absolute_path("sandboxes"):
        instances_dir /= instance_id  # Configured legacy stores retain their instance namespace.
    sandbox = SandboxConfig(
        proot=_absolute_path(raw["proot_path"]),
        instances_dir=instances_dir,
        uid_registry=_absolute_path(raw["uid_registry"]),
        shared_dir=_absolute_path(raw["shared_dir"]),
        default_image=str(raw["default_image"]),
        instance_id=instance_id,
        user_dir=_absolute_path("usr"),
        plugins_dir=_absolute_path("plugins"),
        default_sandbox=raw["default_sandbox"],
        default_type=raw["default_type"],
        temporary_lifetime_days=float(raw["temporary_lifetime_days"]),
        start_timeout=float(raw["start_timeout"]),
        stop_timeout=float(raw["stop_timeout"]),
        exec_timeout=float(raw["exec_timeout"]),
        max_output_bytes=int(raw["max_output_bytes"]),
    )
    auth_file = str(raw["registry_auth_file"] or "")
    images = SandboxImageConfig(
        proot=_absolute_path(raw["proot_path"]),
        uid_registry=_absolute_path(raw["uid_registry"]),
        skopeo=_absolute_path(raw["skopeo_path"]),
        umoci=_absolute_path(raw["umoci_path"]),
        cache_dir=_absolute_path(raw["image_cache_dir"]),
        default_image=str(raw["default_image"]),
        auth_file=_absolute_path(auth_file) if auth_file else None,
        cleanup_days=float(raw["image_lifetime_days"]),
        pull_timeout=float(raw["image_pull_timeout"]),
        unpack_timeout=float(raw["image_unpack_timeout"]),
        max_output_bytes=int(raw["max_output_bytes"]),
        max_image_bytes=int(raw["max_image_bytes"]),
    )
    return sandbox, images


def get_manager(*, agent: object | None = None) -> SandboxManager:
    global _manager, _manager_config
    sandbox_config, image_config = manager_config(agent=agent)
    config = (sandbox_config, image_config)
    with _manager_lock:
        if _manager is None or _manager_config != config:
            try:
                images = SandboxImageManager(image_config)
            except SandboxImageError as exc:
                raise SandboxError(str(exc)) from exc
            _manager = SandboxManager(sandbox_config, images)
            _manager_config = config
        return _manager


def reset_manager() -> None:
    global _manager, _manager_config
    with _manager_lock:
        _manager = None
        _manager_config = None


def project_sandbox_name(project: str) -> str:
    slug = re.sub(r"[^A-Za-z0-9_.-]", "-", project)[:40]
    if slug != project:
        slug += "-" + hashlib.sha256(project.encode()).hexdigest()[:8]
    return f"project-{slug}"


def project_sandbox(agent: object | None) -> tuple[str, SandboxMount] | None:
    """Name and writable folder binding of the sandbox owned by the chat's active project."""
    context = getattr(agent, "context", None)
    project = projects.get_context_project_name(context) if context is not None else None
    if not project:
        return None
    folder = projects.get_project_folder(project)
    return project_sandbox_name(project), SandboxMount(Path(folder), files.normalize_a0_path(folder), False)


def ensure_running(name: str, *, agent: object | None = None):
    """Create or wake an agent destination. A project's own sandbox binds the project folder."""
    default_name, sandbox_type, network = defaults(agent=agent)
    project = project_sandbox(agent)
    owned = project is not None and name == project[0]
    return get_manager(agent=agent).ensure_running(
        name,
        network=network,
        sandbox_type=sandbox_type if name == default_name else None,
        mounts=[project[1]] if owned else (),
        ownership={"project_id": projects.get_context_project_name(agent.context)} if owned else None,
    )


def workdir(name: str, *, agent: object | None = None) -> str:
    project = project_sandbox(agent)
    return project[1].destination if project and name == project[0] else "/workspace"


def defaults(*, agent: object | None = None) -> tuple[str, str, str]:
    config = normalize_config(plugins.get_plugin_config(PLUGIN_NAME, agent=agent) or {})
    project = project_sandbox(agent)
    return (
        project[0] if project else str(config["default_sandbox"]),
        creation_type(config["default_type"], is_default=True),
        str(config["default_network"]),
    )


def resolve_sandbox_name(destination: str, *, agent: object | None = None) -> str:
    destination = str(destination or "default").strip()
    default_name, _, _ = defaults(agent=agent)
    if destination == "default":
        return default_name
    if destination.startswith("sandbox:"):
        return destination.split(":", 1)[1]
    return destination


def _absolute_path(value: str) -> Path:
    path = Path(value).expanduser()
    if not path.is_absolute():
        path = Path(files.get_abs_path(str(path)))
    return path.resolve(strict=False)


def _positive_float(value: Any, default: float) -> float:
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return default
    return parsed if parsed > 0 else default


def _integer(value: Any, default: int) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default

from __future__ import annotations

from dataclasses import dataclass, replace
import os
import re
from typing import Any

from helpers import files, plugins, skill_tools, subagents
from helpers.errors import RepairableException
from helpers.extension import extensible
from helpers.tool_actions import (
    BUNDLED_ACTIONS, MEMORY_ACTIONS, MEMORY_TOOL_ID, ToolActions,
    action_policy_id, bundled_path, requested_actions,
)


PLUGIN_NAME = "_tool_access"
INHERITED_TOOL_POLICY_DATA_KEY = "inherited_tool_policy"
PROMPT_PREFIX = "agent.system.tool."
PROMPT_SUFFIX = ".md"
NON_CONFIGURABLE_TOOLS = frozenset({"response", "vision_load"})
LEGACY_TOOL_IDS = {
    f"plugin:_{name}:{name}": (f"local:{name}",)
    for name in ("a2a_chat", "notify_user", "scheduler", "search_engine", "wait")
}
LEGACY_TOOL_IDS["plugin:_behavior_adjustment:behavior_adjustment"] = (
    "plugin:_memory:behaviour_adjustment",
    "plugin:_behavior_adjustment:behaviour_adjustment",
)
# Forget is retired: its saved permission now governs delete, the action that replaced it.
LEGACY_TOOL_IDS[action_policy_id(MEMORY_TOOL_ID, "delete")] = (action_policy_id(MEMORY_TOOL_ID, "forget"),)


@dataclass(frozen=True)
class ToolPolicyDecision:
    allowed: bool
    tool_id: str
    source: str
    mode: str
    reason: str = ""
    skill_definition: tuple[str, dict] | None = None


def normalize_policy(config: Any) -> dict[str, Any]:
    raw = dict(config) if isinstance(config, dict) else {}
    mode = str(raw.get("mode") or "inherit").strip().lower()
    default = str(raw.get("default") or "allow").strip().lower()
    mcp_default = str(raw.get("mcp_default") or "allow").strip().lower()
    raw["mode"] = "custom" if mode == "custom" else "inherit"
    raw["default"] = "block" if default == "block" else "allow"
    raw["mcp_default"] = "block" if mcp_default == "block" else "allow"
    raw["allowed"] = _normalize_ids(raw.get("allowed"))
    raw["blocked"] = _normalize_ids(raw.get("blocked"))
    return raw


def _policy_layers(policy: Any) -> list[dict[str, Any]]:
    if not isinstance(policy, dict):
        return []
    raw_layers = policy.get("_layers")
    if isinstance(raw_layers, (list, tuple)) and raw_layers:
        layers: list[dict[str, Any]] = []
        for item in raw_layers:
            layers.extend(_policy_layers(item))
        return layers
    normalized = normalize_policy(policy)
    if normalized["mode"] != "custom":
        return []
    return [
        {
            "mode": "custom",
            "default": normalized["default"],
            "mcp_default": normalized["mcp_default"],
            "allowed": list(normalized["allowed"]),
            "blocked": list(normalized["blocked"]),
        }
    ]


def serialize_inherited_policy(policy: dict[str, Any]) -> list[dict[str, Any]]:
    return _policy_layers(policy)


def intersect_policies(*policies: dict[str, Any]) -> dict[str, Any]:
    unique_layers: list[dict[str, Any]] = []
    seen_keys: set[tuple[str, str, tuple[str, ...], tuple[str, ...]]] = set()
    for policy in policies:
        for layer in _policy_layers(policy):
            key = (
                layer["default"],
                layer["mcp_default"],
                tuple(layer["allowed"]),
                tuple(layer["blocked"]),
            )
            if key not in seen_keys:
                seen_keys.add(key)
                unique_layers.append(layer)

    if not unique_layers:
        return normalize_policy(None)
    if len(unique_layers) == 1:
        layer = unique_layers[0]
        return {
            "mode": "custom",
            "default": layer["default"],
            "mcp_default": layer["mcp_default"],
            "allowed": list(layer["allowed"]),
            "blocked": list(layer["blocked"]),
        }

    blocked: list[str] = []
    for layer in unique_layers:
        for tool_id in layer["blocked"]:
            if tool_id not in blocked:
                blocked.append(tool_id)
    blocked_set = set(blocked)
    allowed: list[str] = []
    for layer in unique_layers:
        for tool_id in layer["allowed"]:
            if tool_id not in blocked_set and tool_id not in allowed:
                allowed.append(tool_id)
    return {
        "mode": "custom",
        "default": (
            "block"
            if any(layer["default"] == "block" for layer in unique_layers)
            else "allow"
        ),
        "mcp_default": (
            "block"
            if any(layer["mcp_default"] == "block" for layer in unique_layers)
            else "allow"
        ),
        "allowed": allowed,
        "blocked": blocked,
        "_layers": unique_layers,
    }


def _get_own_policy(agent: Any) -> dict[str, Any]:
    from helpers import projects

    context = getattr(agent, "context", None)
    project_name = (
        projects.get_context_project_name(context) or "" if context is not None else ""
    )
    profile = str(getattr(getattr(agent, "config", None), "profile", "") or "")
    for asset in plugins.find_plugin_assets(
        plugins.CONFIG_FILE_NAME,
        plugin_name=PLUGIN_NAME,
        project_name=project_name,
        agent_profile=profile,
        only_first=False,
    ):
        config = files.read_file_json(asset["path"])
        if not isinstance(config, dict) or not any(
            key in config
            for key in ("mode", "default", "mcp_default", "allowed", "blocked")
        ):
            continue
        policy = normalize_policy(config)
        if policy["mode"] == "custom":
            return policy
    return normalize_policy(plugins.get_default_plugin_config(PLUGIN_NAME))


def _live_superior_agent(agent: Any) -> Any:
    get_data = getattr(agent, "get_data", None)
    if callable(get_data):
        superior = get_data("_superior")
        if superior is not None:
            return superior
    else:
        data = getattr(agent, "data", None)
        if isinstance(data, dict) and data.get("_superior") is not None:
            return data.get("_superior")

    context = getattr(agent, "context", None)
    if context is None:
        return None
    get_output_data = getattr(context, "get_output_data", None)
    if not callable(get_output_data):
        return None
    parent_ctx_id = get_output_data("parent_context_id")
    if not parent_ctx_id or parent_ctx_id == getattr(context, "id", None):
        return None
    from agent import AgentContext

    parent_ctx = AgentContext.get(str(parent_ctx_id))
    if parent_ctx is None:
        return None
    parent_number = get_output_data("parent_agent_number")
    candidate = getattr(parent_ctx, "agent0", None)
    if isinstance(parent_number, int):
        seen_ids: set[int] = set()
        while candidate is not None and id(candidate) not in seen_ids:
            seen_ids.add(id(candidate))
            if getattr(candidate, "number", None) == parent_number:
                return candidate
            sub_get = getattr(candidate, "get_data", None)
            candidate = sub_get("_subordinate") if callable(sub_get) else None
    return getattr(parent_ctx, "agent0", None)


def _persisted_inherited_policy(agent: Any) -> dict[str, Any] | None:
    context = getattr(agent, "context", None)
    if context is None:
        return None
    data = getattr(context, "data", None)
    raw = (
        data.get(INHERITED_TOOL_POLICY_DATA_KEY)
        if isinstance(data, dict)
        else None
    )
    if raw is None:
        ctx_get_data = getattr(context, "get_data", None)
        if callable(ctx_get_data):
            raw = ctx_get_data(INHERITED_TOOL_POLICY_DATA_KEY)
    if isinstance(raw, dict):
        layers = _policy_layers(raw)
    elif isinstance(raw, (list, tuple)):
        layers = [layer for item in raw for layer in _policy_layers(item)]
    else:
        return None
    return intersect_policies(*layers) if layers else None


def _get_effective_policy(agent: Any, seen: set[int]) -> dict[str, Any]:
    seen.add(id(agent))
    own = _get_own_policy(agent)
    superior = _live_superior_agent(agent)
    if superior is not None and id(superior) not in seen:
        parent = _get_effective_policy(superior, seen)
    else:
        parent = _persisted_inherited_policy(agent)
    if parent is None:
        return own
    return intersect_policies(parent, own)


def get_policy(agent: Any) -> dict[str, Any]:
    return _get_effective_policy(agent, set())


def get_tool_catalog(agent: Any) -> list[dict[str, Any]]:
    from helpers import skills

    tool_paths = _local_tool_paths(agent)
    descriptions = _tool_descriptions(agent, set(tool_paths))
    catalog: list[dict[str, Any]] = []
    seen: set[str] = set()
    action_ids: set[str] = set()
    for name, tool_path in tool_paths.items():
        if name in NON_CONFIGURABLE_TOOLS:
            continue
        tool_id, origin = _canonical_from_path(tool_path, name)
        if tool_id in seen:
            continue
        seen.add(tool_id)
        if _plugin_tool_access(tool_id) is not None:
            continue
        actions = _actions_for_path(tool_id, tool_path)
        if actions:
            action_ids.update(action_policy_id(tool_id, action) for action in actions.actions)
        catalog.append(
            {
                "id": tool_id,
                "name": name,
                "label": name.replace("_", " ").title(),
                "origin": origin,
                "description": descriptions.get(name, ""),
                "available": True,
                **({"actions": list(actions.actions)} if actions else {}),
            }
        )

    for name, binding in skill_tools.registered(agent).items():
        if name in tool_paths or name in NON_CONFIGURABLE_TOOLS:
            continue
        tool_id = binding.policy_id(name)
        seen.add(tool_id)
        if _plugin_tool_access(tool_id) is not None:
            continue
        skill = skills.find_skill(binding.skill_name, agent=agent, include_hidden=True)
        actions = BUNDLED_ACTIONS.get(tool_id)
        if actions:
            action_ids.update(action_policy_id(tool_id, action) for action in actions.actions)
        catalog.append({
            "id": tool_id, "name": name, "label": name.replace("_", " ").title(),
            "origin": f"Plugin · {binding.plugin}",
            "description": skill.description if skill else "",
            "available": True,
            **({"actions": list(actions.actions)} if actions else {}),
        })

    try:
        from helpers.mcp_handler import MCPConfig

        for item in MCPConfig.get_for_agent(agent).get_tools():
            qualified, tool = next(iter(item.items()))
            tool_id = canonical_mcp_id(qualified)
            if tool_id in seen:
                continue
            server_name, _, tool_name = qualified.partition(".")
            seen.add(tool_id)
            catalog.append(
                {
                    "id": tool_id,
                    "name": qualified,
                    "label": " · ".join(
                        part.replace("_", " ").strip().title()
                        for part in (
                            server_name,
                            str(tool.get("title") or tool.get("name") or tool_name),
                        )
                        if part
                    ),
                    "description": str(tool.get("description") or ""),
                    "origin": f"MCP · {str(tool.get('server') or '').strip()}",
                    "available": True,
                }
            )
    except Exception:
        pass

    legacy_entries = {
        legacy_id: item
        for item in catalog
        for legacy_id in LEGACY_TOOL_IDS.get(item["id"], ())
    }
    policy = get_policy(agent)
    for tool_id in [*policy["allowed"], *policy["blocked"]]:
        if (
            tool_id in seen or tool_id in action_ids
            or _tool_name_from_id(tool_id) in NON_CONFIGURABLE_TOOLS
        ):
            continue
        seen.add(tool_id)
        name = _tool_name_from_id(tool_id)
        if replacement := legacy_entries.get(tool_id):
            catalog.append({
                **replacement,
                "id": tool_id,
                "label": f'{replacement["label"]} (legacy permission)',
            })
            continue
        catalog.append(
            {
                "id": tool_id,
                "name": name,
                "label": name.replace("_", " ").title(),
                "description": "",
                "origin": "Unavailable",
                "available": False,
            }
        )

    catalog.sort(key=lambda item: (item["label"].casefold(), item["id"]))
    return catalog


def canonical_mcp_id(tool_name: str) -> str:
    server, separator, name = str(tool_name or "").partition(".")
    return f"mcp:{server}:{name}" if separator and server and name else ""


def _plugin_tool_access(tool_id: str, agent: Any = None) -> bool | None:
    parts = tool_id.split(":", 2)
    if len(parts) == 3 and parts[0] == "plugin":
        return plugins.call_plugin_hook(
            parts[1], "tool_access", tool_name=parts[2], agent=agent
        )
    return None


def _canonical_tool_id(agent: Any, tool_name: str) -> str:
    return _tool_identity(agent, tool_name)[0]


def _tool_identity(agent: Any, tool_name: str) -> tuple[str, str]:
    if mcp_id := canonical_mcp_id(tool_name):
        try:
            from helpers.mcp_handler import MCPConfig

            if MCPConfig.get_for_agent(agent).has_tool(tool_name):
                return mcp_id, ""
        except Exception:
            pass

    paths = subagents.get_paths(agent, "tools", f"{tool_name}.py")
    path = next((candidate for candidate in paths if files.exists(candidate)), "")
    return (_canonical_from_path(path, tool_name)[0] if path else f"local:{tool_name}"), path


def _actions_for_path(tool_id: str, path: str) -> ToolActions | None:
    spec = BUNDLED_ACTIONS.get(tool_id)
    if spec and path and os.path.realpath(path) == os.path.realpath(files.get_abs_path(bundled_path(tool_id))):
        return spec
    return None


def _tool_action_identity(agent: Any, tool_name: str) -> tuple[str, ToolActions | None]:
    tool_id, path = _tool_identity(agent, tool_name)
    if not path and not tool_id.startswith("mcp:"):
        if binding := skill_tools.registered(agent).get(tool_name):
            tool_id = binding.policy_id(tool_name)
            return tool_id, BUNDLED_ACTIONS.get(tool_id)
    return tool_id, _actions_for_path(tool_id, path)


def get_tool_actions(agent: Any, tool_name: str) -> ToolActions | None:
    return _tool_action_identity(agent, tool_name)[1]


def resolve_tool(
    agent: Any,
    tool_name: str,
    *,
    canonical_id: str = "",
    tool_path: str = "",
    action: str | None = None,
    tool_args: dict[str, Any] | None = None,
    skill_tool: skill_tools.SkillTool | None = None,
    _policy: dict[str, Any] | None = None,
) -> ToolPolicyDecision:
    if skill_tool:
        canonical_id = skill_tool.policy_id(_tool_name_from_id(tool_name))
    if canonical_id:
        tool_id = canonical_id
        spec = BUNDLED_ACTIONS.get(tool_id)
    else:
        if tool_path:
            tool_id, _ = _canonical_from_path(tool_path, tool_name)
        else:
            tool_id, tool_path = _tool_identity(agent, tool_name)
        spec = _actions_for_path(tool_id, tool_path)
    requested = str(tool_name or "").strip()
    name = _tool_name_from_id(tool_id) if requested == tool_id else requested
    if name in NON_CONFIGURABLE_TOOLS:
        source = "framework-required" if name == "response" else "runtime-config"
        return ToolPolicyDecision(True, tool_id, source, "invariant")
    definition = None
    if skill_tool or not (tool_path or tool_id.startswith("mcp:")):
        binding = skill_tools.registered(agent).get(name)
        if skill_tool is None and binding and (not canonical_id or canonical_id == binding.policy_id(name)):
            skill_tool = binding
        if skill_tool:
            tool_id = skill_tool.policy_id(name)
            definition = binding.definition(agent, name) if binding == skill_tool else None
            if not definition:
                return ToolPolicyDecision(False, tool_id, "skill", "managed")
            spec = BUNDLED_ACTIONS.get(tool_id)
    if (allowed := _plugin_tool_access(tool_id, agent)) is not None:
        return ToolPolicyDecision(allowed, tool_id, "plugin", "managed", skill_definition=definition if allowed else None)

    policy = _policy if _policy is not None else get_policy(agent)
    if policy["mode"] != "custom":
        return ToolPolicyDecision(True, tool_id, "inherited", "inherit", skill_definition=definition)

    if tool_id in {"plugin:_a0_connector:input_remote", "plugin:_code_execution:input"}:
        local_input = tool_id == "plugin:_code_execution:input"
        execution_name = "code_execution_tool" if local_input else "code_execution_remote"
        execution_id = "plugin:_code_execution:code_execution_tool" if local_input else "plugin:_a0_connector:code_execution_remote"
        execution = resolve_tool(
            agent, execution_name,
            canonical_id=execution_id,
            action="terminal", _policy=policy,
        )
        if not execution.allowed:
            return ToolPolicyDecision(
                False, tool_id, execution.source, execution.mode, f"requires {execution_name}:terminal"
            )

    policy_ids = {tool_id, *LEGACY_TOOL_IDS.get(tool_id, ())}
    if skill_tool:
        policy_ids.update(set(skill_tool.legacy_denials).intersection(policy["blocked"]))
    if tool_id == "plugin:_behavior_adjustment:behaviour_adjustment":
        policy_ids.update(LEGACY_TOOL_IDS["plugin:_behavior_adjustment:behavior_adjustment"])
        policy_ids.add("plugin:_behavior_adjustment:behavior_adjustment")
    if spec:
        discovery = tool_args is None and action is None
        actions = list(spec.actions) if discovery else requested_actions(
            tool_id, tool_args if tool_args is not None else {spec.argument: action}
        )
        decisions = [
            _resolve_policy_ids(policy, tool_id, policy_ids | {action_id, *LEGACY_TOOL_IDS.get(action_id, ())})
            for action_id in (action_policy_id(tool_id, value) for value in actions)
        ]
        decision = next((decision for decision in decisions if decision.allowed == discovery), decisions[0])
    else:
        if tool_id in {action_policy_id(MEMORY_TOOL_ID, value) for value in MEMORY_ACTIONS}:
            policy_ids.add(MEMORY_TOOL_ID)
        decision = _resolve_policy_ids(policy, tool_id, policy_ids)
    return replace(decision, skill_definition=definition) if definition and decision.allowed else decision


def _resolve_policy_ids(policy: dict[str, Any], tool_id: str, policy_ids: set[str]) -> ToolPolicyDecision:
    layers = policy.get("_layers")
    if isinstance(layers, (list, tuple)) and layers:
        for layer in layers:
            decision = _resolve_single_policy_ids(layer, tool_id, policy_ids)
            if not decision.allowed:
                return decision
        return ToolPolicyDecision(True, tool_id, "scoped-policy", "custom")
    return _resolve_single_policy_ids(policy, tool_id, policy_ids)


def _resolve_single_policy_ids(policy: dict[str, Any], tool_id: str, policy_ids: set[str]) -> ToolPolicyDecision:

    if policy_ids.intersection(policy["blocked"]):
        return ToolPolicyDecision(
            False, tool_id, "scoped-policy", "custom", "blocked explicitly"
        )
    if policy_ids.intersection(policy["allowed"]):
        return ToolPolicyDecision(True, tool_id, "scoped-policy", "custom")

    default_key = "mcp_default" if tool_id.startswith("mcp:") else "default"
    is_allowed = policy[default_key] == "allow"
    return ToolPolicyDecision(
        is_allowed,
        tool_id,
        "scoped-default",
        "custom",
        "blocked by default" if not is_allowed else "",
    )


def ensure_tool_allowed(
    agent: Any,
    tool_name: str,
    *,
    canonical_id: str = "",
    tool_path: str = "",
    action: str | None = None,
    tool_args: dict[str, Any] | None = None,
    skill_tool: skill_tools.SkillTool | None = None,
) -> ToolPolicyDecision:
    decision = resolve_tool(
        agent, tool_name, canonical_id=canonical_id, tool_path=tool_path,
        action=action, tool_args=tool_args, skill_tool=skill_tool,
    )
    if decision.allowed:
        return decision
    profile = str(getattr(getattr(agent, "config", None), "profile", "") or "default")
    raise RepairableException(
        f'Tool "{tool_name}" is blocked for agent profile "{profile}".'
    )


@extensible
def include_allowed(agent: Any, path: str) -> bool:
    """Whether `§§include` may read this file for the agent. Plugins narrow it."""
    return True


def ensure_retired_host_tool_allowed(agent: Any, name: str, *, action=None, tool_args=None) -> None:
    """Preserve explicit denials from profiles created before destinations were unified."""
    policy = get_policy(agent)
    layers = policy.get("_layers")
    host_policy = (
        {
            **policy,
            "default": "allow",
            "_layers": [{**layer, "default": "allow"} for layer in layers],
        }
        if isinstance(layers, (list, tuple)) and layers
        else {**policy, "default": "allow"}
    )
    decision = resolve_tool(
        agent, name, canonical_id=f"plugin:_a0_connector:{name}",
        action=action, tool_args=tool_args, _policy=host_policy,
    )
    if not decision.allowed:
        raise RepairableException(f'The profile blocks {name} on the connected host.')


def allowed_memory_actions(
    agent: Any, *, _policy: dict[str, Any] | None = None
) -> list[str] | None:
    return allowed_tool_actions(agent, "memory", _policy=_policy)


def allowed_tool_actions(
    agent: Any, tool_name: str, *, _policy: dict[str, Any] | None = None,
) -> list[str] | None:
    tool_id, spec = _tool_action_identity(agent, tool_name)
    if not spec:
        return None
    policy = _policy if _policy is not None else get_policy(agent)
    return [
        action
        for action in spec.actions
        if resolve_tool(
            agent, tool_name, canonical_id=tool_id, action=action, _policy=policy
        ).allowed
    ]


def filter_tool_prompt(agent: Any, prompt_file: str, prompt: str) -> str:
    return filter_tool_prompts(agent, [(prompt_file, prompt)])[0]


def filter_tool_prompts(
    agent: Any, prompts: list[tuple[str, str]],
    *, _policy: dict[str, Any] | None = None,
    action_enums: dict[str, list[str]] | None = None,
) -> list[str]:
    policy = _policy if _policy is not None else get_policy(agent)
    if policy["mode"] != "custom":
        return [prompt for _prompt_file, prompt in prompts]

    known_names = _policy_tool_names(agent, policy)
    prompt_names = {
        name for prompt_file, prompt in prompts
        for name in _prompt_tool_names(prompt_file, prompt, known_names)
    }
    allowed_names = {
        name for name in known_names | prompt_names
        if resolve_tool(agent, name, _policy=policy).allowed
    }
    filtered = [
        _filter_tool_prompt(prompt_file, prompt, known_names, allowed_names)
        for prompt_file, prompt in prompts
    ]
    for name in sorted(prompt_names & allowed_names):
        spec = get_tool_actions(agent, name)
        actions = allowed_tool_actions(agent, name, _policy=policy) if spec else None
        if action_enums is not None and actions is not None:
            action_enums[name] = actions
        if spec and actions is not None and len(actions) < len(spec.actions):
            for index, (prompt_file, prompt) in enumerate(prompts):
                if filtered[index] and name in _prompt_tool_names(
                    prompt_file, prompt, known_names
                ):
                    filtered[index] += (
                        f"\nPermitted {name} actions for this agent: "
                        + ", ".join(actions)
                        + f". All other {name} actions are blocked.\n"
                    )
    return filtered


def _filter_tool_prompt(
    prompt_file: str,
    prompt: str,
    known_names: set[str],
    allowed_names: set[str],
) -> str:
    names = _prompt_tool_names(prompt_file, prompt, known_names)
    if names and not any(name in allowed_names for name in names):
        return ""

    blocked_names = known_names - allowed_names
    if not blocked_names:
        return prompt
    patterns = [
        re.compile(
            rf"(?:`{re.escape(name)}`|[\"']{re.escape(name)}[\"']|"
            rf"(?<![A-Za-z0-9_-]){re.escape(name)}\s+tool\b)",
            re.IGNORECASE,
        )
        for name in sorted(blocked_names, key=len, reverse=True)
    ]
    prompt = re.sub(
        r"^[ \t]*(?P<fence>`{3,}|~{3,})[ \t]*json\b[^\r\n]*\r?\n"
        r".*?^[ \t]*(?P=fence)[ \t]*(?:\r?\n|$)",
        lambda match: (
            ""
            if any(pattern.search(match.group(0)) for pattern in patterns)
            else match.group(0)
        ),
        prompt,
        flags=re.IGNORECASE | re.MULTILINE | re.DOTALL,
    )
    return "".join(
        line
        for line in prompt.splitlines(keepends=True)
        if not any(pattern.search(line) for pattern in patterns)
    )


def _local_tool_paths(agent: Any) -> dict[str, str]:
    result: dict[str, str] = {}
    for path in files.get_unique_filenames_in_dirs(
        subagents.get_paths(agent, "tools"), "*.py"
    ):
        name = os.path.splitext(os.path.basename(path))[0]
        if name not in {"__init__", "unknown"}:
            result[name] = path
    return result


def _policy_tool_names(agent: Any, policy: dict[str, Any]) -> set[str]:
    names = set(_local_tool_paths(agent))
    names.update(
        _tool_name_from_id(tool_id)
        for tool_id in [*policy["allowed"], *policy["blocked"]]
        if not tool_id.startswith("mcp:")
    )
    return names


def _prompt_tool_names(
    prompt_file: str, prompt: str, known_names: set[str]
) -> list[str]:
    fallback = _prompt_name(prompt_file)
    declared = [
        name for name in sorted(known_names) if _prompt_declares_tool(prompt, name)
    ]
    if fallback in known_names:
        return list(dict.fromkeys([fallback, *declared]))
    return declared or ([fallback] if fallback else [])


def _prompt_declares_tool(prompt: str, name: str) -> bool:
    escaped = re.escape(name)
    return bool(
        re.search(
            rf"^\s{{0,3}}#{{1,6}}\s+`?{escaped}`?(?:\s|:|$)",
            prompt or "",
            re.IGNORECASE | re.MULTILINE,
        )
        or re.search(
            rf"^\s*-\s+`{escaped}`\s*:",
            prompt or "",
            re.IGNORECASE | re.MULTILINE,
        )
    )


def _prompt_name(prompt_file: str) -> str:
    basename = os.path.basename(prompt_file)
    if basename.startswith(PROMPT_PREFIX) and basename.endswith(PROMPT_SUFFIX):
        return basename[len(PROMPT_PREFIX) : -len(PROMPT_SUFFIX)]
    return ""


def _tool_descriptions(agent: Any, tool_names: set[str]) -> dict[str, str]:
    descriptions: dict[str, str] = {}
    prompt_files = files.get_unique_filenames_in_dirs(
        subagents.get_paths(agent, "prompts"), f"{PROMPT_PREFIX}*{PROMPT_SUFFIX}"
    )
    for prompt_file in prompt_files:
        try:
            prompt = agent.read_prompt(os.path.basename(prompt_file))
        except Exception:
            continue
        for name in _prompt_tool_names(prompt_file, prompt, tool_names):
            if name in tool_names and name not in descriptions:
                descriptions[name] = tool_prompt_description(prompt, name)[:512]
    return descriptions


def _canonical_from_path(path: str, name: str) -> tuple[str, str]:
    if plugin_id := plugins.get_plugin_name_from_path(path):
        return f"plugin:{plugin_id}:{name}", f"Plugin · {plugin_id}"
    return f"local:{name}", "Agent Zero"


def _normalize_ids(raw: Any) -> list[str]:
    if not isinstance(raw, list):
        return []
    result: list[str] = []
    for value in raw:
        tool_id = str(value or "").strip()
        if tool_id and tool_id not in result:
            result.append(tool_id)
    return result


def tool_prompt_description(
    prompt: str,
    name: str,
    *,
    fallback: str = "",
) -> str:
    declaration = re.search(
        rf"^\s*-\s+`{re.escape(name)}`:\s+(.+)$",
        prompt or "",
        re.IGNORECASE | re.MULTILINE,
    )
    if declaration:
        return declaration.group(1).strip()
    in_fence = False
    for raw_line in (prompt or "").splitlines():
        line = raw_line.strip()
        if line.startswith(("```", "~~~")):
            in_fence = not in_fence
            continue
        if in_fence or not line or line.startswith("#"):
            continue
        return line
    return fallback or name.replace("_", " ").strip().capitalize()


def _tool_name_from_id(tool_id: str) -> str:
    parts = str(tool_id or "").split(":")
    return parts[min(2 if parts[0] in {"plugin", "mcp"} else 1, len(parts) - 1)]

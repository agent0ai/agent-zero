# Skill Tools DOX

## Ownership

- `registered` collects handler factories from the scoped `skill_tools` extension point.
- `SkillTool.definition` reads the callable declaration from the effective skill resolved by `helpers.skills`.

## Runtime Contracts

- An enabled plugin binds a callable and skill name to a trusted Python handler factory. Skill metadata supplies `tool.name` and the object-shaped `tool.parameters` schema. Metadata cannot select or import executable code.
- Use the chat's loaded skill names and normal scoped skill precedence and visibility. An override can supply a schema for the registered callable. An override without the declaration suppresses it.
- Tool Access catalog entries retain their plugin ID regardless of chat load. Current skill visibility and Tool Access apply to both native exposure and execution.
- A binding may supply an `available(agent)` predicate for transient runtime readiness. Recheck it when resolving the loaded declaration for native exposure and execution. Skill discovery and the Tool Access catalog remain independent of this predicate.
- Discovery gives same-name tool files precedence by path. The `Agent.get_tool/end` extension resolves registered skill handlers after ordinary file lookup and retains the selected handler's policy identity.
- Execution rechecks the current registration against the selected handler's plugin, skill name, and legacy denial IDs. Factory object identity may vary between lookups.
- Text-protocol instructions come from the loaded skill. Native Responses uses the same skill's structured schema.
- A call to a registered callable whose visible skill is not loaded loads that skill, provided `skills_tool` load and Tool Access both allow the call. The handler does not run: the call returns the skill body with a note to call again, logged as a skill load. A denied call leaves the loaded-skill ledger unchanged. Inside `parallel` such a call is refused before any job starts; `helpers/parallel_tools.py` owns that rule.

## Verification

- Run `tests/test_tool_action_policy.py` and `tests/test_skills_runtime.py`. Verify a new chat can load the skill, call the handler, and honor saved denials.

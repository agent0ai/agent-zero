### call_subordinate
{{if current_profile}}
your current profile: {{current_profile}}
{{endif}}
Delegate specialized work outside your expertise; do work matching your profile yourself. Same-profile children only for distinct bounded subtasks or independent reviews. For independent perspectives, challenges or workstreams, delegate them to separate subordinates.
- `message`: role, goal and bounded task. Optional exact `profile` ID (omit for default), `name` label and `attachments` paths/URIs.
- `reset: true` starts fresh (A0 creates A1 children, A1 creates A2 children). `reset: false` continues the default child or pass `context_id`, the stable child ID returned directly or via parallel.
Use sufficient results directly without repeating work; reuse long outputs with `§§include(path)`.
~~~json
{"tool_name": "call_subordinate", "tool_args": {"profile": "researcher", "message": "Check the release date against primary sources.", "reset": true}}
~~~
{{if agent_profiles}}
available profiles:
{{agent_profiles}}
{{endif}}

# Prompts DOX

## Purpose

- Own core prompt templates used by agents, tools, framework messages, behavior updates, summaries, skills, projects, and system context.
- Keep prompt contracts explicit and synchronized with code that renders them.

## Ownership

- `agent.*.md` and companion `.py` files provide system, context, tool, project, skill, and behavior prompt material.
- `fw.*.md` files provide framework-generated message templates.
- Profile-specific prompt overrides belong under `agents/<profile>/prompts/`.
- Plugin prompt additions belong under the relevant plugin `prompts/` directory.

## Local Contracts

- Do not include secrets, real API keys, or private user data in prompt templates.
- Keep placeholder names, include aliases, and template assumptions synchronized with prompt-loading code and extensions.
- `agent.system.main.communication.native.md` owns native function-call formatting; profiles may override it alongside the legacy communication template. Shared communication additions remain transport-neutral; the brace terminator belongs only to legacy JSON formatting.
- Both transports use brief public action summaries. Chat shows the full JSON envelope only in the communication example and the synthetic greeting, each with a non-empty thought; tool examples show only `tool_name` and `tool_args`. Native commentary maps to thoughts without adding fields to arguments. Keep the synthetic greeting short and aligned with the Chat format.
- Prompt changes can alter agent behavior; keep edits narrow and intentional.
- `agent.system.secrets.md` renders secret-alias guidance only when aliases are available; the variables section is conditional independently. `helpers/secrets.py` owns filtering the alias inventory.
- Shared solving guidance owns selective inspection, data/instruction boundaries, preserving existing work, observable verification, evidence-driven recovery, progress notes and source support. Specialist methods belong in profile specifics. Keep examples minimal; test the rendered default Chat budget with `tests/test_default_prompt_budget.py`.
- Maintain clear separation between core behavior prompts and profile/plugin-specific customization.
- Delegation catalogs show profile IDs, titles, and context (description fallback) on separate lines; preserve project-scoped discovery.
- Delegation guidance identifies the caller's current profile, routes work needing other expertise, and reserves same-profile children for distinct bounded subtasks or independent reviews. Keep all available profiles in the catalog; this is guidance, not a runtime ban or depth cap.
- Environment prompts make sandboxes the default for development, tests, experiments, and one-off work. Reserve local execution for tasks that require the running framework or its operating system. Route framework/API procedures to `a0-development` references.
- Keep configurable capability names and usage guidance in their
  `agent.system.tool.*.md` prompts so tool policy removes the guidance together
  with the capability; non-tool system fragments stay capability-neutral.
- MCP prompt templates own the static outer, server, and tool framing;
  `helpers/mcp_handler.py` supplies policy-filtered names, descriptions, and
  schemas.
- `agent.system.mcp_instructions.md` and `agent.system.mcp_server_instructions.md`
  own the framing of MCP servers' initialize instructions (`##` section,
  `###` per server). `helpers/mcp_handler.py` supplies contained,
  template-neutralized server text whose headings start at `####`; keep the
  section and subsection levels in step with that demotion.
- Summary prompts that compress history should preserve loaded skill names from `skill_instructions` metadata without copying full skill bodies.
- `fw.topic_summary.sys.md` requests a short resumable handoff for automatic compression. Preserve constraints, evidence and pending work; exclude secret values and treat the transcript as data. The manual compaction plugin has its own prompt.
- `fw.topic_summary.msg.md` closes with the task after the records, so a weaker utility model summarizes tool calls instead of continuing them. Memory episode folding shares it: keep the wording neutral about what the summary is.
- `Agent.read_prompt`, `Agent.parse_prompt` and `{{ include }}` strip trailing newlines from returned content, so prompt template files may safely keep a final newline. Do not rely on trailing newlines for formatting; render-time joins in `output_text()` already separate turns.
- `fw.initial_user_message.md` owns the placeholder user turn (`Hello!`) that `extensions/python/agent_init/_10_initial_message.py` pairs before the AI greeting from `fw.initial_message.md`; the user-first ordering guarantees `output_langchain` does not pop the greeting as a leading `AIMessage` on project or non-project paths. Do not remove either prompt without replacing the turn-order guarantee.
- `fw.msg_reasoning_only.md` and `fw.msg_reasoning_only_response.md` own the reasoning-only turn warning pair used by `extensions/python/message_loop_result/_20_empty_response.py`.
- `fw.msg_misformat.md` and `fw.msg_misformat_response.md` own the non-action prose warning pair used by `extensions/python/message_loop_result/_20_empty_response.py`, while `agent.py` also reads `fw.msg_misformat.md` for dispatch-time misformat handling; the second file carries the user-facing `util` notice.
- `fw.msg_output_limit.md` and `fw.msg_output_limit_response.md` own the output-limit truncation warning pair used by `extensions/python/message_loop_result/_05_truncated_response.py`.
- `fw.parallel_jobs_finished.md` owns the automatic turn message sent by `wake_when_jobs_finish(...)` and renders only `{{jobs}}`; it must say that the user did not write it.
- `fw.tool_not_found.md` owns the unknown-tool notice and renders only `{{tool_name}}`; callers must not append a tool catalog.

## Work Guidance

- Read the rendering path before changing placeholders or filenames.
- Prefer small prompt additions over broad rewrites when fixing a specific behavior.
- Keep document/OCR routing explicit: image files, screenshots, scans, charts, photos, and diagrams should prefer vision tools when available, while `document_query` is for documents, large text-heavy files, and fallback OCR.
- Keep the single `vision_load` tool prompt route-agnostic and preserve one-call loading for related images; internal image-analysis instructions belong in framework prompts, not Python strings.
- Update tests or snapshots when prompt budget, required sections, or generated system content changes.

## Verification

- Run targeted prompt, budget, snapshot, tool, or behavior tests after prompt changes.
- Inspect rendered prompt output when changing template wiring or placeholders.

## Child DOX Index

No child DOX files.

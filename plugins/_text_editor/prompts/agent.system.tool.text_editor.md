### text_editor
Text and Markdown, not binary or Office packages. Set `path`, `action` and `destination` (defaults to `local`; match the sandbox for sandbox files; for `host` load `host-file-editing` and respect permissions). Search via terminal `rg --files`, `rg -n PATTERN` or `git grep -n PATTERN`, then read matching ranges on the same destination.
- `read`: numbered lines, optional inclusive `line_from`, `line_to`, first {{default_line_count}} by default. Long lines or output may be truncated.
- `write`: create or overwrite with `content`, creating directories. For local Markdown writes or patches set `open_in_canvas: true` only if explicitly asked to open the Editor.
- `patch`: change without rewriting. Inspect context first. Choose exactly one:
  - `old_text` (exact, unique) and `new_text` for simple changes.
  - `patch_text` for context changes: `@@ exact anchor` followed by lines prefixed with space (context), `-` (remove) or `+` (insert). Use unique context; do not repeat removed lines as context.
  - `edits` immediately after read: nonoverlapping original line numbers, inclusive. `{from:2,to:2,content:"x\n"}` replaces, omit `content` to delete or omit `to` to insert before. Re-read after line count changes.
~~~json
{"tool_name": "text_editor", "tool_args": {"action": "read", "path": "/path/file.py", "line_to": 40}}
~~~

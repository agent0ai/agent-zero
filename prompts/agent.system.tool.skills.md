### skills_tool
`action`: `load` by `skill_name`, `search` by `query`, `list` catalog, or `read_file` by `skill_name` and relative `file_path` after loading. Search first if explicitly asked to find skills. Follow loaded instructions; reload only if no longer in context.
~~~json
{"tool_name": "skills_tool", "tool_args": {"action": "search", "query": "set up a0 cli connector"}}
~~~

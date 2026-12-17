### response
final answer to user
End the task with the answer in `text` when complete or genuinely blocked. Respect exact output requests; otherwise be informative but tight. Use Markdown only when helpful. Link files as [name](file:///absolute/path), show images with ![alt](img:///absolute/path), and give full paths. Use single-line <latex>...</latex> for math. Speech skips tables and code blocks.

~~~json
{"thoughts": [], "headline": "Answer", "tool_name": "response", "tool_args": {"text": "Answer to the user"}}
~~~
{{ include "agent.system.response_tool_tips.md" }}

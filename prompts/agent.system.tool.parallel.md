### parallel
run up to 8 independent tool calls concurrently. Batch ready independent calls even when they use different tools. Do not split by tool type. Each `tool_calls` item is a normal tool request object with the same `tool_name` and `tool_args` shape as a top-level reply; planning fields like `thoughts` or `headline` are ignored.
- Not for a single quick call, dependencies, shared state or skill loading. Never nest. Never include `document_query`. Call `response` only as a top-level tool. Run `goal` in the owning chat, not a worker.
- `call_subordinate` uses the same child lifecycle here as it does top-level; continue each job's `context_id` with `reset: false`.
- Sessions are isolated. Use sequential calls for interactive input, output polling or reset. A terminal job's shell closes when its command returns, ending what it left in the background.
- `action`: start (default), await, collect or cancel. `wait` defaults true. For servers or background work use `wait: false` with a foreground command, never `&` or `nohup`; fast results still return. `timeout` limits waiting only. Collect outstanding `job_ids` before an answer that needs them. Otherwise you may answer while jobs run: in the user's chat a new turn starts when one finishes.
~~~json
{"tool_name": "parallel", "tool_args": {"tool_calls": [{"tool_name": "call_subordinate", "tool_args": {"message": "Review A", "reset": true}}, {"tool_name": "call_subordinate", "tool_args": {"message": "Review B", "reset": true}}]}}
~~~
~~~json
{"tool_name": "parallel", "tool_args": {"action": "await", "job_ids": ["job-id"], "timeout": 300}}
~~~

## memory tool
- `memory`: args `action`, then `query`, `text`, `ids`, `area`, `threshold`, `limit`, `filter` as needed
- `load`: semantic `query`, similarity `threshold` 0–1, optional metadata `filter` and `limit`. Omit query to list matches newest first. Automatic `episodes` record dated events and merge over time. Example local-time filter: `area=='episodes' and end>='2026-12-02' and start<'2026-12-05'`.
- `save`: store durable facts or preferences in `text`, not greetings, test state or one-off actions. Returns an ID.
- `delete`: only `ids` seen in results; also removes derived fragments. Confirm uncertain destructive changes. Age alone is not evidence of staleness.
For changed facts, load related records, delete superseded IDs, then save one complete current version.
~~~json
{"tool_name": "memory", "tool_args": {"action": "load", "query": "report preferences", "limit": 3}}
~~~

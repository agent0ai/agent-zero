## memory tool
use when durable recall or storage is useful
- `memory`: args `action`, then `query`, `text`, `ids`, `area`, `threshold`, `limit`, `filter` as the action needs
- actions: `load` searches by meaning and metadata, `save` stores durable information and returns a memory ID, `delete` removes the memories listed in `ids`

notes:
- `threshold` is similarity from `0` to `1`
- `filter` is a metadata expression (e.g. `area=='main'`)
- `ids` is a list of memory IDs; every `load` result shows its `id`, so load first and delete only what you have seen
- `load` without `query` lists what matches `filter`, newest first
- area `episodes` holds dated notes of what happened in past work, written automatically; old ones are merged into coarser summaries
- episodes have `start` and `end` in local time like `2026-12-02T09:10:00`; for a period use `filter` `area=='episodes' and end>='2026-12-02' and start<'2026-12-05'`, to find when something happened use `query` with `filter` `area=='episodes'`
- confirm destructive changes when accuracy matters
- memories usually include timestamp metadata; use it as a soft recency signal, not a hard TTL
- when the user updates a durable fact/preference, load related memories first, delete the superseded ones by ID, then save one complete current version
- do not append a second memory for the same mutable subject when the new statement replaces the old one
- do not delete a memory only because it is old; delete it when current evidence shows it is stale, false, superseded, duplicated, or unwanted
- `delete` also removes fragment records derived from the deleted memories
- use `save` for stable current facts, not short-lived test markers, greetings, or one-off conversation events; events are recorded as episodes on their own

example:
~~~json
{
  "thoughts": ["I should search memory for relevant prior guidance."],
  "headline": "Loading related memories",
  "tool_name": "memory",
  "tool_args": {
    "action": "load",
    "query": "tool argument format",
    "threshold": 0.7,
    "limit": 3
  }
}
~~~

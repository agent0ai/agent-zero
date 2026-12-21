### sandbox
Manage PRoot dependency environments, not secret isolation. `action`: list, inspect, doctor, create, start, stop, save, cleanup, delete, images, pull_image, inspect_image, cleanup_images, delete_image. Supply `name` for named actions. Destructive deletion requires `confirm: true`.
- Active project: use its `default`. Otherwise create and reuse a named `temporary` sandbox unless assigned one. Save results before deletion or idle expiry. `sandbox_type` permanent never expires; automatic defaults to permanent for the configured default only.
- Creation: `network` host or none; optional `mounts` list of {source, destination, read_only} with absolute paths. `/shared` and `/a0/usr` are writable, `/a0/plugins` read-only. Writable binds affect real files.
- `image`: Docker/OCI reference for creation, pulls and lookups; requires /bin/sh and /bin/bash. Pulls can be slow. Existing instances pin digests. Referenced images cannot be deleted; cleanup removes only old unreferenced images.
~~~json
{"tool_name": "sandbox", "tool_args": {"action": "create", "name": "research", "sandbox_type": "temporary"}}
~~~

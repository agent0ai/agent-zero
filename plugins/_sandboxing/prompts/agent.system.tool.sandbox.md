### sandbox
Manage PRoot guests. `action`: list (summary), inspect (details), doctor, create, start, stop, save, cleanup, delete, images, pull_image, inspect_image, cleanup_images, delete_image. Supply `name` for named actions. Destructive deletion requires `confirm: true`.
- Only create explicitly for custom settings. Automatic `sandbox_type`: permanent for default/project, temporary otherwise. Save results before idle expiry.
- Python conflicts: run `python -m pip check` only in the affected guest. Ask for the failing command if inconclusive. Verify version and source before suggesting installs.
- Session reset keeps packages. Before rebuilding, inspect, ensure backups and obtain deletion approval. Recreate with the same name and custom settings only: managed `/workspace` reconnects automatically, packages do not.
- Creation: `network` host or none; optional custom `mounts` list of {source, destination, read_only} with absolute paths. `/shared` and `/a0/usr` are writable, `/a0/plugins` read-only. Writable binds affect real files.
- `image`: Docker/OCI reference for creation, pulls and lookups; requires /bin/sh and /bin/bash. Pulls can be slow. Existing instances pin digests. Referenced images cannot be deleted; cleanup removes only old unreferenced images.

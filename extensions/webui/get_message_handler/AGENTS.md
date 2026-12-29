# Get Message Handler Extensions DOX

## Purpose

- Own frontend extensions that provide or modify message rendering handlers.

## Ownership

- Files in this folder own handler registration behavior for rendered chat messages.

## Local Contracts

- JavaScript modules must export a default function when present.
- Preserve mutable context contracts used by `/js/messages.js`.
- The default function receives `{ type, handler }` and may assign a handler returning `{ element, ... }`. Register custom process-step types through the sibling `get_process_step_types` hook; standalone types are omitted.
- Pass the original handler argument as `log` to `drawProcessStep`. Keep each type's process/standalone role consistent when replacing a handler.
- The parallel handler renders `parallel` rows as process steps with the `PRL` code, its own badge accent in the process group stylesheet, and the `message-util` class, so the rows obey the Show utility messages setting; `get_process_step_types/parallel-types.js` registers the type and `get_tool_message_handler/parallel-handler.js` re-exports the handler for tool-shaped rows.
- The skills handler uses result headers to show the skill description, reference path, or a short list of matches, including catalogue calls with no recorded action. Recorded bodies stay in View details.
- The vision handler shows full paths from the loaded-image summary. For configured vision analysis it keeps the analysis count, query, and requested paths visible and the recorded analysis in View details.
- Do not render unsanitized model or user content.

## Work Guidance

- Coordinate handler changes with message components and plugin message extensions.

## Verification

- Smoke-test message rendering for affected message types after changes.

## Child DOX Index

No child DOX files.

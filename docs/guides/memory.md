# Memory Guide

Agent Zero can remember useful facts, preferences, and imported
knowledge so future chats do not always start from zero.

That power needs curation. Long-term AI memory is not a solved problem, even for
large AI labs and companies. A memory system can help the agent become more
useful, but it can also preserve stale assumptions, wrong conclusions, old test
data, or instructions that no longer fit. A sustainable memory system needs some
human gardening.

When Agent Zero does something unexpected, keeps repeating a bad habit, or seems
strangely confident about the wrong thing, Memory is one of the first places to
look.

## Open Memory

Open **Memory** from the dashboard or sidebar.

![Memory dashboard](../res/usage/memory-dashboard.png)

The dashboard shows remembered entries and imported knowledge chunks. Each row
has metadata, a content preview, copy and delete actions, and a detail view.

## Search And Filter

Use the controls at the top to narrow what you are looking at.

![Memory dashboard controls](../res/usage/webui/memory-dashboard-controls.png)

The most useful controls are:

- **Memory Directory:** choose the memory store you want to inspect.
- **Area:** filter between `main`, `fragments`, `episodes`, and `skills`.
- **Search:** find memories related to a phrase, behavior, project, tool, error, or preference.
- **Threshold:** adjust how strict the similarity match should be.
- **Limit:** control how many results are returned.
- **Clear:** reset the filters.

Start with ordinary words. If Agent Zero keeps using the wrong command, search
for the command. If it keeps assuming the wrong project rule, search for the
rule, client name, repo name, or phrase it keeps repeating.

## Inspect And Edit

Click a memory row to open its details.

![Memory editing](../res/usage/memory-editing.png)

In the detail view you can:

- read the full content;
- check whether it came from conversation memory or imported knowledge;
- copy the memory with metadata;
- copy only the content;
- edit the text;
- delete the entry.

Edit a memory when it is almost right but needs correction. Delete it when it is
wrong, obsolete, duplicated, too vague, or harmful to future reasoning.

## What To Keep

Good memories are durable and useful:

- stable user preferences;
- project-specific conventions;
- commands that were verified and still apply;
- decisions that should persist across chats;
- verified fixes for recurring problems;
- important constraints that are not obvious from files alone.

Good memory reads like a note you would happily give a future teammate.

## What To Remove

Remove or rewrite memories that are likely to poison future processing:

- stale setup instructions;
- old paths, ports, service names, or commands;
- temporary experiments;
- failed guesses saved as facts;
- outdated project decisions;
- broad personality instructions that make the agent overcorrect;
- private data that should not have been remembered;
- memories copied from a confused or interrupted chat.

The danger is not that one bad memory always wins. The danger is that it becomes
one more piece of "evidence" nudging the agent in the wrong direction again and
again.

## When Behavior Looks Wrong

Check Memory early when Agent Zero:

- keeps following an old instruction after you corrected it;
- keeps using a tool, path, or workflow you no longer want;
- mixes two projects together;
- remembers a false preference;
- repeats a wrong explanation;
- ignores current project instructions in favor of old context;
- acts as if a test result or setup step happened when it did not.

A good debugging loop is:

1. Search Memory for the repeated behavior or phrase.
2. Open likely entries and read the full content.
3. Edit entries that are useful but inaccurate.
4. Delete entries that are simply wrong.
5. Run the task again with a clear correction in the chat.

## Use Project Memory For Project Context

Keep project-specific memories in the project where they belong. Client rules,
repository conventions, local commands, and workflow preferences should not leak
into unrelated work.

If Agent Zero is mixing contexts, check whether the memory belongs in global
memory or project memory. Moving from "global forever" to "this project only" is
one of the simplest ways to keep the system sane.

## Be Careful With Bulk Cleanup

The dashboard can select multiple rows and copy, export, or delete them.

Before deleting many memories:

- export or back up important entries;
- search narrowly instead of deleting by broad category;
- delete obvious junk first;
- keep useful memories even if they are old;
- avoid wiping imported knowledge unless you know how to rebuild it.

Memory curation is not about making the database empty. It is about keeping the
right signal and removing the noise that makes the agent less trustworthy.

## Episodes: What Happened, And When

Facts tell Agent Zero what is true. Episodes tell it what happened. Each time
the agent responds, it saves a short dated note about that piece of work in the
`episodes` area. During long work it also saves one every 12 messages, so a
task that is stopped halfway still leaves a trace.

You can simply ask:

- "What did we do earlier today?"
- "When did we fix the login page?"
- "What happened in this project last week?"

Agent Zero is also reminded on its own: when past work relates to the current
task, up to three related episodes appear in its context with their dates.

A turn where you only ask about earlier work leaves no episode of its own:
the work it asks about already has one.

Each project keeps its own timeline. Chats outside projects share one. Deleting
a chat does not delete its episodes, the same way facts learned in a deleted
chat stay.

Episodes fade with age, like your own memory of last spring. For ten days
every episode is kept in full. After that, the five oldest episodes are replaced
by one summary of them, and much later five summaries by one again. Recent work
stays detailed and old work stays as the outline. The setting **Episodes detail
days** controls how long full detail lasts.

Merged episodes are deleted for good. Raising the setting later does not bring
them back, so if you want a longer detailed period, set it before the episodes
get old.

Episodes show up in the Memory dashboard under the **Episodes** area, where you
can read, edit, or delete them like any other entry. To turn recording off, or
to change how often long work is recorded, open the Memory plugin settings.
Work done while recording is off stays unrecorded after you turn it back on.

## Solutions Became Ordinary Memories

Earlier versions kept a separate `solutions` area, filled after every turn.
It is gone: reusable procedures belong to skills. Nothing was deleted. Solutions
you already had are now ordinary `main` memories, so you can search, edit, and
delete them like any other entry.

If you keep knowledge files in a `solutions` folder, move them to `main`.
Files left in a `solutions` folder are no longer imported, and the entries that
came from them are removed from Memory the next time the store loads. The files
themselves stay on disk.

## Optional LongMemory Provider

The built-in memory system above stays the default and needs no Node.js runtime.
An optional JavaScript adapter at
`plugins/_memory/helpers/longmemory_provider.mjs` can use the official
`longmemory` npm package for JS/TS integrations. It loads the package only when
you explicitly opt in.

Requirements:

- Node.js 20 or newer.
- Install `longmemory` in the environment that runs the adapter, for example
  `npm install longmemory@^2.1.6`. Agent Zero does not install it automatically.
- The in-memory form needs no service. The persistent `store: 'sqlite'` form
  also needs the package's native SQLite dependency to load in that environment.

```js
import { createLongMemoryProvider } from './plugins/_memory/helpers/longmemory_provider.mjs';

const memory = await createLongMemoryProvider({
  enabled: true,
  store: 'sqlite',
  db_path: './longmemory.db',
  tenant_id: 'acme',
  user_id: 'alice',
});
await memory.ingest({ user_id: 'alice', text: 'I prefer TypeScript' });
const result = await memory.recall({ text: 'What language?', mode: 'strict' });
await memory.close();
```

Use `provider: 'longmemory'` instead of `enabled: true` if you already select
providers by name. Without an opt-in the factory returns `null` and never
imports `longmemory`, so the existing memory path is unchanged. The adapter
exposes only the verified `ingest`, `recall`, and `close` operations. Do not use
the Python `longmemory` package unless its identity has been verified separately.

## Related

- [Usage Guide](usage.md): where Memory fits in the everyday Agent Zero workflow.
- [Projects Guide](projects.md): how project memory keeps client, repo, and task context separated.
- [Troubleshooting](troubleshooting.md): quick checks when Agent Zero behaves unexpectedly.
- [Backup And Restore](usage.md#backup-and-restore): what to do before large memory cleanup.

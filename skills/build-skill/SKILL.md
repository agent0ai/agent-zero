---
name: build-skill
description: "Create, rename, move, audit, test or refine Agent Zero skills and reusable workflows."
---

# Build Skill

Skills are small folders that teach Agent Zero a repeatable workflow. Keep the always-visible metadata precise, keep `SKILL.md` lean, and move detailed material into scripts, references, or assets only when the task needs it.

## Standard Shape

Every skill folder must be named exactly like the skill and contain `SKILL.md`.

```text
skill-name/
├── SKILL.md
├── scripts/      # optional deterministic helpers
├── references/   # optional details loaded only when needed
└── assets/       # optional output resources or templates
```

The frontmatter should contain `name`, `description`, and optional `triggers` when lexical discovery needs phrases that do not fit naturally in the description:

```yaml
---
name: skill-name
description: What the skill does and when to use it.
triggers:
  - "user phrase that should surface this skill"
---
```

Use lowercase letters, digits, and hyphens. Prefer short verb-led names such as `build-skill`, `review-plugin`, or `host-file-editing`.

## Workflow

1. Identify two or three real user requests that should trigger the skill.
2. Decide where the skill lives (see Placement). The default is `usr/skills/<skill-name>/`.
3. Write the frontmatter description with the core trigger condition and key context; add `triggers` for short user phrases that should rank highly in skill search or relevant-skill recall.
4. Keep the body focused on procedure, contracts, failure handling, and the files/scripts to load next.
5. Move long examples, schemas, policies, or variant-specific detail to one-level-deep `references/` files.
6. Add scripts only for deterministic or repeatedly rewritten operations, and test representative scripts.
7. Validate by searching, loading, and using the skill on a median-user prompt.

## Placement

Paths are relative to the Agent Zero root (`/a0` in Docker). Everything under `usr/` survives updates.

| Scope | Location |
| --- | --- |
| Every chat (default) | `usr/skills/<skill-name>/` |
| One project | `usr/projects/<project>/.a0proj/skills/<skill-name>/` |
| One agent profile | `usr/agents/<profile>/skills/<skill-name>/` |
| A tool or UI owned by a custom plugin | `usr/plugins/<plugin>/skills/<skill-name>/` |

Root `skills/` and `plugins/` hold the skills bundled with Agent Zero and are replaced on update. Write there only when contributing to Agent Zero itself, and load `a0-development` for that.

## Writing Rules

- Put trigger language in frontmatter, not in a body section. Use `description` for the compact always-visible purpose and `triggers` for phrase matches used by search and relevant-skill recall.
- Do not add README, changelog, quick reference, or install guide files inside the skill.
- Avoid compatibility aliases in prompts or skill bodies when renaming; update references to the new name.
- Prefer concise examples over long prose.
- Do not duplicate the same guidance in both `SKILL.md` and references.
- When multiple skills could apply, keep each skill's responsibility narrow and name the handoff clearly.

## Validation

Exercise the live path after edits:

```text
1. Search for the skill with skills_tool using a short ordinary phrase a user would type.
2. Load it and confirm the frontmatter parses and the body reads as intended.
3. Open each referenced script, reference, or asset with read_file to catch broken paths.
4. When the skill gates a tool, confirm the tool is called only after the skill is loaded.
```

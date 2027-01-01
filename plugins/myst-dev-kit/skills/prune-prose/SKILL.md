---
name: prune-prose
description: Use when auditing agent instructions or reviewing Git or Perforce documentation changes for duplication, drift, or avoidable context cost.
---

# Prune prose

copy dependency: agentic-workflow. Follow [local integration](../agentic-workflow/LOCAL-INTEGRATION.md).

Run Python 3.10+ on `scripts/scan_prose.py` relative to this installed skill directory. Pass `--root DIR` and choose one scope:

- `--paths PATH ...` for files or directories. Omit for the whole tree.
- `--git-diff` for HEAD to disk including untracked files. Append `--staged`, `HEAD` (tracked only), or `A..B` for a specific comparison.
- `--p4-files FILE` for a CL list or opened/describe file lines (`-` reads stdin). Use `--p4-depot-prefix //depot/Main` to map that subtree to `--root`. Without a prefix, depot paths must match existing files after removing the depot name. Use workspace-relative paths or a prefix for missing deletes. Supply `--base-dir DIR` with mirrored originals for deltas. Verify missing bases assumed added.

Repeat `--skip-glob`, `--tier1-glob`, or `--product-glob` for local exceptions. Use `--json` (default) or `--markdown`, optionally `--out FILE` outside the root.

Check warnings and ownership first. Skip verified human-facing or protected files (LICENSE, CHANGELOG.md, references/upstream/**, _Raw/**, binaries/media and verified overrides). Skip code and links. Stop triage on `preflight_action=skip`.

## Tier 1

For high-tax instructions (AGENTS.md, CLAUDE.md, SKILL.md, rules, docs/agents/**, GLOSSARY*.md, CONTEXT*.md), report exact net bytes including deletions. Mark unknown bases explicitly.

1. Restates code or types? Delete the restatement.
2. Enforceable by lint, types or tests? Implement and verify the check before deleting prose.
3. Duplicates or conflicts with authority, or adds unjustified always-loaded text? Link the source, deduplicate or prune.

## Tier 2

Preserve design intent in design_*.md, plan_*.md, spec.md, reference/**, docs/**, ADRs and other readable working prose. Never flag length alone. Flag only code/type restatement, conflicts with code or authority, and hard enforceable rules left as prose.

Advisory only. Never hard-block a human. Never edit or delete outside approved scope. Obtain owner decisions where indicated. Never publish, commit or submit outside `review-and-submit`.

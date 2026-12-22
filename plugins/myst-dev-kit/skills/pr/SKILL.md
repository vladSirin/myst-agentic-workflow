---
name: pr
description: "Write a Git pull request body with Summary, Evidence, and Merge Danger. Use for Git PR descriptions, including verified review results. Git-only: not for Perforce changelist descriptions."
---

copy dependency: agentic-workflow, review-and-submit

For Git PRs only, follow the [local integration contract](../agentic-workflow/LOCAL-INTEGRATION.md),
[upstream instructions](references/upstream/UPSTREAM.md) ([credits](references/upstream/CREDITS.md))
and [review evidence rules](REVIEW-EVIDENCE.md).

Format the body as `## Summary`, `## Evidence` and `## Merge Danger`. Run
[../review-and-submit/scripts/check_description.py](../review-and-submit/scripts/check_description.py)
with Python and `--vcs git --body <path> --ledger <json>`.

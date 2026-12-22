---
name: pr
description: "Write a Git pull request body with Summary, Evidence, and Merge Danger. Use for Git PR descriptions, including verified review results. Git-only: not for Perforce changelist descriptions."
---

For Git PRs only, follow the [local integration contract](../agentic-workflow/LOCAL-INTEGRATION.md),
[upstream instructions](references/upstream/UPSTREAM.md) ([credits](references/upstream/CREDITS.md))
and [review evidence rules](REVIEW-EVIDENCE.md).

Format the body as `## Summary`, `## Evidence` and `## Merge Danger`. Validate with
`python tools/check_description.py --vcs git --body <path> --ledger <json>`.

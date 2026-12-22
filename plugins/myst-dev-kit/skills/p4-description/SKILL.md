---
name: p4-description
description: "Perforce-only: draft changelist descriptions with established title tags, review evidence, and submit risk. Use for P4 CL descriptions."
---

copy dependency: agentic-workflow, review-and-submit

Follow the [local integration contract](../agentic-workflow/LOCAL-INTEGRATION.md)
and [description evidence rules](../review-and-submit/DESCRIPTION-EVIDENCE.md).

Derive `[JobFamily][Author]` tags from related submitted Perforce history
for the touched area and author. Mark unknown or unresolved tags provisional
and ask the user before finalizing them.

Write pure ASCII. Use `[JobFamily][Author] <summary>` on line 1, then `## Summary`,
`## Evidence` and `## Submit Risk`. Put `Standards:` and `Spec:` on separate
column-zero lines under Evidence. Cover `Reversibility` and `Impact` under
`## Submit Risk`.

Run [../review-and-submit/scripts/check_description.py](../review-and-submit/scripts/check_description.py)
with Python and `--vcs p4 --body <path> --ledger <json>`.

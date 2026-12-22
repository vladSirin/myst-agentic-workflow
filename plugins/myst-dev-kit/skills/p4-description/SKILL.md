---
name: p4-description
description: "Perforce-only: draft changelist descriptions with established title tags, review evidence, and submit risk. Use for P4 CL descriptions."
---

Follow the [local integration contract](../agentic-workflow/LOCAL-INTEGRATION.md)
and [description evidence rules](../review-and-submit/DESCRIPTION-EVIDENCE.md).

Write pure ASCII. Use `[Tag1][Tag2] <summary>` on line 1, then `## Summary`,
`## Evidence` and `## Submit Risk`. Put `Standards:` and `Spec:` on separate
column-zero lines under Evidence. Cover `Reversibility` and `Impact` under
`## Submit Risk`.

Validate with `python tools/check_description.py --vcs p4 --body <path> --ledger <json>`.

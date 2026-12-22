---
name: code-review
description: "Review a Git changeset or Perforce changelist on separate Standards and Spec axes. Use when the user asks for a code review, branch or PR review, pending CL review, work-in-progress review, or review since a fixed point."
---

Follow the [local integration contract](../agentic-workflow/LOCAL-INTEGRATION.md),
[upstream code-review](references/upstream/UPSTREAM.md) and
[review input mapping](REVIEW-INPUTS.md).

Evaluate Standards and Spec separately against the pinned contract.
For a contract defect, report `BLOCKING` with the exact file, line or
expression, trigger, failure path, consequence and observed static or
runtime proof. Never invent files, lines or test results.

Return `GREEN` for a clean axis. Avoid cosmetic suggestions and API-breaking
renames when the code meets the contract.

The coordinator must verify fresh reviewer completion for each reviewed axis
and retain reviewer identity, context, verdict and completion evidence.
Unverified or inherited reports leave that axis and publication gate pending.

Route fixes back to the originating reviewer with the new pin and delta.
A headless replacement must review the same axis at the same or higher tier
with prior findings, new pin, delta and preserved round count. Without a
qualifying reviewer, keep blockers open as `pending_reassessment`.

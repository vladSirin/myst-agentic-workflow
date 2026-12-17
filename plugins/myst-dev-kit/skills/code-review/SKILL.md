---
name: code-review
description: "Review a Git changeset or Perforce changelist on separate Standards and Spec axes. Use when the user asks for a code review, branch or PR review, pending CL review, work-in-progress review, or review since a fixed point."
---

Read the [local integration contract](../agentic-workflow/LOCAL-INTEGRATION.md)
(copy dependency: agentic-workflow) and [review input mapping](REVIEW-INPUTS.md),
then follow [upstream code-review](references/upstream/UPSTREAM.md). Resolve upstream
`SKILL.md` links to `UPSTREAM.md`. Reviewers report only. Review-and-submit owns publication and description formatting.

Select fresh context explicitly. Record identity, context, verdict and completion
per axis. Only a confirmed fresh report completes an initial review. Retain
inherited reports and repeat only that axis. If freshness cannot be verified,
leave the required axis and publication gate pending. Record confirmed Spec skips.

Send fixes to the original reviewer with the new pin and delta. When using a
stateless headless dispatcher that does not resume sessions, a fresh isolated
reassessment session on the same axis and at least the same reviewer tier may
reassess and clear prior findings only when explicitly supplied with the
originating reviewer's prior findings, the new pin, the delta, and the
preserved round count. Preserve the round count and stop at the round cap for
human decision. If neither the originating reviewer nor a conforming headless
reassessment is available, keep prior blockers open and report reassessment as
pending.

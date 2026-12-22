---
name: review-and-submit
description: "MANDATORY protocol when the user says 'review and submit' (any variant) or before publishing ANY changeset — a Perforce changelist submit, or a git merge/PR against the shared branch. Changeset organization, two-axis review (Standards + Spec), VCS-specific descriptions with review evidence, preflight validators, and human-gated publication."
---

Follow [local integration](../agentic-workflow/LOCAL-INTEGRATION.md) and use
[VCS mechanics](VCS-MECHANICS.md) for all live Git and Perforce commands.

Run `python tools/review_decision.py --input <state.json>` for each state
transition (see `--help` for fields). Follow its action, next axes and round.
Use the [Git](../pr/SKILL.md) or [Perforce](../p4-description/SKILL.md)
formatter with [description evidence](DESCRIPTION-EVIDENCE.md). Validate with
`python tools/check_description.py --vcs <git|p4> --body <path> [--ledger <json>]`.

1. Publish only when the engine permits it and a human names this changeset
   and explicitly requests publication after fixes and clean preflight.
   Open blockers or preflight warnings prevent publication. Neither
   `ready-for-human` nor pre-fix approval authorizes it. In `/goal` mode,
   stop before publication unless that exact changeset was pre-authorized
   and the approval still holds.
2. A blocker requires the artifact, pin, trigger, failure path, consequence
   and observed static or runtime proof. Set `evidence_status` to
   `"unsupported"` for missing proof or `"contradicted"` for contrary proof.
3. Start [review](../code-review/SKILL.md) on both axes. Re-run only affected
   axes. Parallel axes count as one cycle. Preserve the three-round budget
   across resets and renames. A main-session fix alone never clears a blocker.
4. Use a headless replacement only within the cap, on the same axis and at
   the same or higher tier. Supply the prior finding, new pin, fix delta
   and preserved round count.
5. Skip Spec only with explicit user confirmation or a recorded `workflow-skip` tag.
6. Report every open blocker. Record `ACCEPTED` or `DEFERRED` for each
   remaining WARNING or INFO finding.

---
name: review-and-submit
description: "MANDATORY protocol when the user says 'review and submit' (any variant) or before publishing ANY changeset — a Perforce changelist submit, or a git merge/PR against the shared branch. Changeset organization, two-axis review (Standards + Spec), VCS-specific descriptions with review evidence, preflight validators, and human-gated publication."
---

copy dependency: agentic-workflow, prune-prose

Follow [local integration](../agentic-workflow/LOCAL-INTEGRATION.md) and use
[VCS mechanics](VCS-MECHANICS.md) for all live Git and Perforce commands.

Resolve script links relative to this skill's installed directory. Run
[scripts/review_decision.py](scripts/review_decision.py) with Python
and `--input <state.json>` for each state
transition (see `--help` for fields). Follow its action, next axes and round.
Use the [Git](../pr/SKILL.md) or [Perforce](../p4-description/SKILL.md)
formatter with [description evidence](DESCRIPTION-EVIDENCE.md).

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
5. Skip Spec only with explicit user confirmation for this changeset or an
   existing `Workflow: skipped (<reason>)` tag the user approved for this
   changeset. If approval is absent or unverified, ask before skipping.
   Record the confirmed reason.
6. Report every open blocker. Record `ACCEPTED` or `DEFERRED` for each
   remaining WARNING or INFO finding. Publishing with `WARNING` requires
   `warnings_dispositioned: true`. Publishing with `Spec: SKIPPED` requires
   `spec_skip_confirmed: true`.

## Mandatory preflight before publication

1. Run the project validators configured in the target repo's
   `AGENTS.md` or scripts. Explicitly state if none are defined. Report any
   warning or non-zero exit, fix the cause and rerun.
2. Run [scan_prose.py](../prune-prose/scripts/scan_prose.py) against the exact reviewed comparison.
   Use `--git-diff <base>...<head>` for clean committed changes or PRs, `--git-diff --staged` for staged-only reviews,
   `--git-diff <base>` for mixed committed and working-tree changes (bare `--git-diff` only when `HEAD` is the reviewed base),
   or `--p4-files <list>` for Perforce CLs (add `--p4-depot-prefix <prefix>` when depot paths differ from the workspace root).

   On `preflight_action: "skip"` (only code or verified human-facing/protected files), skip all prose checks.
   Otherwise check for stale status, conflicting docs and invalidated instructions during [prune-prose](../prune-prose/SKILL.md) fast triage.
   For Tier 1, report net byte delta and flag restatements, rules enforceable by checks and duplicate authority.
   For Tier 2, check only for code restatement, conflicts and hard rules left in prose. Never flag design docs for length alone.
   Report actionable findings as advisory `WARNING`s. They invalidate approval and prevent publication until addressed.
   Fix, re-pin and re-review, or record the human decision per ID in `## Evidence` (`ACCEPTED` or `DEFERRED`, `warnings_dispositioned: true`).
   Prose then passes. Once all checks pass (`preflight_clean: true`), fresh explicit human approval permits publication.
3. If preflight changes reviewed content, re-pin and rerun each affected
   review axis before publication.
4. Refresh `## Evidence` with actual final review and preflight results.
   Validate with Python using [scripts/check_description.py](scripts/check_description.py)
   and `--vcs <git|p4> --body <path> --ledger <json>`.

Any fix, pin or scope change, `WARNING` verdict, or preflight warning or
failure permanently invalidates prior approval (`approval_invalidated: true`).
A clean rerun never restores it. Require fresh explicit human approval
naming the exact updated changeset.

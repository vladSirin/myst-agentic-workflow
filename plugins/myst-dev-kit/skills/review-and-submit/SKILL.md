---
name: review-and-submit
description: "MANDATORY protocol when the user says 'review and submit' (any variant) or before publishing ANY changeset — a Perforce changelist submit, or a git merge/PR against the shared branch. Changeset organization, two-axis review (Standards + Spec), VCS-specific descriptions with review evidence, preflight validators, and human-gated publication."
---

# Review and Submit Protocol

A **changeset** is one named, described, reviewable unit of work: a Perforce changelist or a
git branch/PR. Shared rules are here. After resolving the target VCS, use
[VCS-MECHANICS.md](VCS-MECHANICS.md) to load only that VCS's command reference.
Team specifics (audit checks, tag vocabularies, job families) live in the
project's own docs.

Read [LOCAL-INTEGRATION](../agentic-workflow/LOCAL-INTEGRATION.md) before selecting
VCS-specific dependencies. Required copy dependencies: agentic-workflow and
code-review, plus pr for Git targets or p4-description for Perforce targets.
Check the selected local entries before dependent work. A nested Git mirror does
not change a Perforce target. Never invoke or load the Git-only pr workflow for P4.

## Source-control sync (applies at all times)

Use the selected VCS mechanics for file actions and task setup:

- **Perforce only:** open each modified, added, or deleted file in the named CL
  before presenting results; never batch checkouts to the end of a session.
- **Git only:** work on a named branch created at task start, never on the
  default branch.

During an active review, a file the changeset did not already contain goes in a
NEW changeset unless the fix itself requires it.

## Trigger

Any explicit submit instruction naming a changeset ("review and submit {ID}", "submit
{CL}", "review and merge {PR}"). A bare "submit" naming no changeset: ask which one.

---

## 1. Organize the changeset

One named changeset, created at task START using the selected VCS mechanics.
**Perforce only:** use the default changelist only if the user asks, and never
sweep it wholesale. Verify the file list before review: every intended file in,
nothing unrelated mixed in.

**Description:** use the target's Myst formatter, with the scope and existing
source pointer. For Git, select [pr](../pr/SKILL.md); for Perforce, select
[p4-description](../p4-description/SKILL.md). Use the host's Myst namespace or the
full installed Myst entry path. Keep its three sections: Summary / Evidence /
Merge Danger for Git, or Summary / Evidence / Submit Risk for P4.

Supply [DESCRIPTION-EVIDENCE.md](DESCRIPTION-EVIDENCE.md) with the formatter brief.
It owns this protocol's evidence handoff and compatibility checks. Initial drafts
state which reviews and checks have not run. After review, Step 7 supplies the
actual final results; a formatter never supplies review or publication authority.

- Explain the change, its reason, evidence, and risk briefly. Use the smallest
  useful visual or ASCII sketch the formatter permits; link details rather than
  duplicating long histories. Keep essential findings and verification limits
  even when a longer description is needed. There is no separate narrative cap.
- **Owner reports verbatim.** Quote the user's verdict without expanding its
  mechanism, values, or scope. Record its limits alongside.
- **Claims of work done carry evidence.** State an observed result with its source;
  otherwise label it unverified. Do not turn planned checks into completed work.
- Perforce: retain the related submitted-history title tags and English/ASCII
  text throughout. Do not infer tags from the current tool account.

---

## 2. Pin the change

Resolve the changeset before spawning anything: a bad ID, a published changeset, or an
empty diff stops here, in front of the user. Produce the file list and the actual diff the
reviewers read, using the selected VCS mechanics; include added files in full.
Pin the requested Git scope or Perforce workspace, shelf, or submitted
version; include complete added and removed content. Reuse supplied immutable
captures only as those captures. Stale, incomplete, or uncheckable evidence stops
dispatch; a filename list is not a reviewed diff.

### Live links and evidence pins

Normal docs and comments use live file and symbol/heading links, without revision
stamps. They refer to current content. Update them when a target or the meaning of
a claim changes; editing a document does not require updating every reference.

Revision/hash pins belong only to review evidence. Store the shared input pin once in
the review record. Each finding uses a stable file and symbol/heading anchor within
that pinned input; name a separate pin only when it refers to another version.
New reviews get fresh pins. Keep old reports unchanged as historical evidence.
This distinction does not weaken the evidence or re-review gates.

---

## 3. Identify the spec source

In order: the `Ticket:` line; issue references in commit messages; a path the user passed;
a design or plan doc matching the feature.
Skip Spec review only with explicit user confirmation or an existing
user-approved `Workflow: skipped (<reason>)` tag for this changeset. If the
spec is missing and no approved tag exists, ask for the source or confirmation
before skipping. Record the skip and its reason in the Spec report.

---

## 4. Spawn both axes in parallel

Read the local **`myst-dev-kit:code-review`** entry (or its full installed path in
copy hosts), then follow its source and local input mapping. Do not use an
ambiguous bare engine name or bypass the wrapper. It defines the two axes,
standards sources, smell baseline, and briefs. Deltas:

- The diff is Step 2's; the spec is Step 3's; paste the smell baseline into the Standards
  brief.
- Each brief: cite the affected file plus a symbol, heading, or short quoted phrase
  within the review record's shared pin; identify another version separately when
  needed. Use these stable anchors in findings and re-review briefs; keep line numbers
  out of durable references. If an inline-comment
  tool requires a line position, derive it from the pinned content for that UI
  attachment and keep the stable anchor in its body. Categorize BLOCKING / WARNING /
  INFO. Keep findings concise and structured, with complete causal evidence.
  End with one line `Verdict: GREEN | WARNING | BLOCKING`.
- Each BLOCKING finding must meet the evidence gate in Step 5. Include the
  artifact/revision, trigger or violated contract, failure path, and consequence,
  backed by observed command output or a checkable source trace.
- Each brief states: a reviewer reports only; it never submits, shelves, pushes, merges, or
  edits files. Publication happens in the main session through Steps 6-7, nowhere else.
- Each brief states the prose-fix rule (Step 5): for a false or unverifiable claim in the
  description, a ticket, or a doc, prescribe strip first, downgrade second, and a corrected
  value only when derived from a command the fix will show.
- Supply the facts the reviewer cannot observe (binary assets, a live editor, tooling it
  cannot run) as observed values in the brief; mark which you inferred.
- Full model and effort; never downgrade reviewers to save tokens.

Keep both axis results visible, including a confirmed Spec skip. Prose is not a third axis: what a document proposes is not reviewed;
whether it contradicts what shipped is the Docs-alignment preflight (Submission step).

**Re-review:** brief only what changed (findings fixed, findings declined and why, evidence
requested, whether you adopted the reviewer's prescription). Re-run only the affected
axis, including the axis asked to support or reassess a blocker. Apply Step 5's round
budget before dispatch.

---

## 5. Aggregate, then fix

Present both reports under `## Standards` and `## Spec`. Never merge or re-rank findings
across axes and never name a single winner; end with findings per axis and the worst issue
within each. The gate verdict for Steps 6-7 is the worst of the two; both stay recorded.

**BLOCKING on either axis:** apply the evidence gate and round budget below before an
edit or another dispatch. Within that budget, fix supported blockers and re-run the
affected axis without waiting for the user. A finding you decline goes in the re-review
brief with the reason, and that axis re-runs on it; a BLOCKING re-raised on a finding you
declined goes to the user as a Step 6 decision, with your reason and the reviewer's,
never another automatic re-run. Report what was fixed, declined, and why when the round
ends.

**First-pass GREEN** can carry prior approval into Step 6 only if the user
named this exact changeset and explicitly requested publication (publish,
submit, push, or merge). Naming it for review alone grants no approval.
Any fix, change to the pin, or preflight warning or failure invalidates that
approval. For GREEN without valid approval or WARNING, stop at Step 6.

### Evidence before blocker-driven edits

Check each BLOCKING finding against the pinned content before editing:

- **Artifact/revision:** the affected file and symbol/heading within the shared
  pinned review input, or a separate pin when another version was read.
- **Trigger or contract:** a concrete input, condition, or cited rule that is violated.
- **Failure path:** how that condition reaches the fault in this content.
- **Consequence:** the incorrect result or broken requirement that follows.

Support the chain with a command and its observed output, or a source trace another
reader can check. An inherently static finding can use source evidence alone; a runnable
reproduction is not required. A severity label, smell name, proposed fix, or unsupported
claim is not evidence. Check that the cited content and result support the claimed fault,
not just that all four fields exist.

If support is missing, stale, or does not establish the fault, request evidence or
reassessment from the originating reviewer (or, for a stateless headless dispatcher that
cannot resume sessions, a fresh isolated reassessment on the same axis and at least the
same reviewer tier explicitly supplied with the prior findings, new pin, delta, and
preserved round count). Keep the finding BLOCKING and record the gap; make no
blocker-driven edit and no silent downgrade. Evidence supplied by the main session does
not clear the finding. Only that reassessment's new verdict can clear it.

### Automatic review budget

Default to **three rounds for the same changeset**, counting the initial review. A round
is one review cycle: parallel Standards and Spec reports count together as round 1;
each later affected-axis cycle counts once, even if both axes run together. A request
for blocker evidence or reassessment is a review cycle too. Preflight checks and the
docs-alignment check are not review rounds; content changes they cause still follow
the affected-axis review rule.

Before each dispatch, record the changeset identity, pinned revision/content, round
number, participating axes and reviewers, and finding dispositions in the actual
review evidence. Preserve this record through a handoff, resumed session, branch rename,
or re-pin after a repair. These do not start a new budget. If prior round history is
missing, recover it or ask the user; do not assume round 1.

Existing early stops still apply: a repeated declined blocker goes to Step 6 at once;
a round with no blockers is the last round. If blockers remain at the end of round 3,
stop automatic edits and review dispatches. Present both axis results, unresolved
finding IDs and evidence gaps, repair/decline history, and the used budget. Ask the user
to decide the approach, defer, or authorize a bounded continuation. Record an explicit
number of extra rounds and scope before continuing; the counter continues from 3.
Exhaustion or continuation approval neither clears blockers nor authorizes publication.

### Fixing a false claim: strip, downgrade, derive

Stop at the first rung that applies:

1. **Strip.** A file already owns the fact (count, status, quoted line, CL number): delete
   the sentence; point at the owner if needed.
2. **Downgrade.** The sentence asserts work done ("verified in PIE", "criteria MET", "no
   callers anywhere") and nothing else records that state: make it true by weakening it
   ("not verified", "checked with `<command>`: `<result>`"). Never strengthen.
3. **Derive.** Correct the value only from a command run now, shown next to it, and
   regenerated before submit.

Never answer a wrong count with more counts: a corrected assertion is the next pass's
target. A stripped or downgraded one ends the loop only once you re-read what asserts
things about the text you changed (labels, headings, summaries, the description) and fix
those by the same ladder.

### Fixes that never cost a re-review

At any severity: rendering already verified review results into Evidence without
changing their meaning; a missing or wrong project title tag; an
EOL flip; non-ASCII in the description; a missing `Ticket:` / `Workflow: skipped` line whose
ticket or decision already exists; deleting a sentence from the description. The list is
closed: nothing on it can change behaviour or add reviewable content. Off it: creating the
ticket or making the skip decision; deletions inside tickets or docs; validator findings
that touch file content. Anything else, a wrong claim in the description body included, is
a real finding. You skip the reviewer pass, never the gate.

### Fix discipline

Implement the finding, not the reviewer's prescription; if you adopt theirs, say so in the
re-review brief. Explanation goes in the brief, never into comments or doc prose. A round
with no BLOCKING finding is the last round: record remaining WARNING and INFO items as
`[ACCEPTED]` / `[DEFERRED]` and go to Step 6. Scope freezes when review starts.

---

## 6. Wait for the user's decision

Reached with a GREEN or WARNING aggregate, a repeated declined BLOCKING, or unresolved
blockers at the round limit. Never publish with open blockers. Offer
publication when eligible, fixes with affected-axis review, fixes for
named findings only, or deferral. Recommend
one option and explain why. Wait for the user's decision unless Step 5's
first-pass approval applies.

**No direct submit after fixing a BLOCKER.** Re-run the axis that raised it and present the
new aggregate here first. Step 5's closed repair list never clears a BLOCKING finding.
Only the originating reviewer's own re-verdict — or, for a stateless headless dispatcher
that cannot resume sessions, a conforming fresh reassessment on the same axis and at least
the same reviewer tier supplied with the prior findings, new pin, delta, and preserved
round count — clears its BLOCKING, and the user still decides on the result.

**A changeset implementing a `ready-for-human` ticket is never published**, in any mode.
Park it (VCS-MECHANICS), append `GATED-SHELVED: process error - agent implemented a
ready-for-human ticket` to the description, and report it. Only the user changes that
ticket's `Status:`, to any value; an agent that thinks it is mislabeled says so and stops.
Shipped-but-unverified is a different case: `resolved` plus an `Outstanding:` line, published
normally.

**Every publication requires explicit human approval for one changeset.**
The user must name the exact changeset and explicitly request the action
(e.g. "publish commit abc1234", "submit 1970", "push branch topic", or
"merge PR 42"). Perform only that action. A review request, ticket status,
batch instruction, or standing permission never authorizes publication.

- Honor pre-authorization only for unchanged first-pass GREEN with no fixes
  and clean preflight. Ask again after any fix, pin or scope change, WARNING,
  or preflight warning or failure. Passing a rerun cannot restore old approval.
- In `/goal` mode, prepare the changeset through evidence and preflight,
  then stop for human approval unless the user explicitly pre-authorized
  publication of that exact changeset and the conditions above still hold.
  Goal mode grants no publication authority. Park unrelated work.
- Without approval, ask if attended. If unattended, park the changeset,
  append `GATED-SHELVED: awaiting human review`, report it, and move on.

---

## 7. Put verified results in Evidence

Give the selected formatter the pinned scope, final
axis reports (or confirmed skip), finding dispositions, existing detail references,
owner acceptance and its limits, and actual preflight results available so far.
Follow [DESCRIPTION-EVIDENCE.md](DESCRIPTION-EVIDENCE.md). Keep results inside
Evidence and remaining risks inside Merge Danger / Submit Risk. Do not append a
separate Review heading or pass-count record.

Keep detailed reviewer identity, pass history, artifact/revision anchors, and
finding dispositions in the actual review evidence. Link existing durable detail
when useful; if it is unavailable, preserve essential unresolved findings briefly
in the body. Never manufacture a new report or review verdict just for formatting.
A missing review is not a formatting repair and cannot become GREEN.

Re-derive final results from the actual reports immediately before publication.
Checks not yet run remain explicitly unverified. Preflight can change readiness;
update Evidence from its real results and follow the existing re-approval rules
if a warning, failure, fix, or scope change occurs. Apply the final description
through VCS-MECHANICS only within the user's authorized scope.

---

## Submission step

1. **Project preflight validators**, if any are defined (the project's CLAUDE.md /
   AGENTS.md or scripts directory names them): on a warning or non-zero exit, report, fix,
   re-run. None defined: say so.
2. **Docs-alignment check**, when the changeset contains any `.md`/`.txt`. Spawn ONE
   general-purpose sub-agent:

   ```
   Alignment check on changeset {ID} - NOT a review.

   Prose in this changeset: {md/txt file list}
   Code/assets in this changeset: {everything else, or "none - docs-only changeset"}
   Diff: {the pinned diff from Step 2}

   Report ONLY contradictions between what the prose claims and what is true: a doc
   describing behaviour the code in this changeset does not have; a plan whose phase
   status is stale against what shipped; two documents in this changeset disagreeing;
   a documented instruction that the diff invalidates.

   Do NOT critique the design, the writing, the structure, or anything the document
   proposes. Do NOT suggest improvements. If nothing contradicts, say "aligned" and
   stop. Under 200 words. No verdict line.

   You report only: never edit files and never run any version-control write command.
   ```

   Fix each contradiction by the Step 5 ladder and re-run. No severity, no verdict, never a
   review round.
3. **Perforce on Windows only:** check for whole-file EOL flips using the selected
   mechanics. Re-diff and review any repair.
4. **Refresh and validate the final description.** Update Evidence with actual final
   review and preflight results. Run the project description validator against that
   final text; repeat it if the description changes. Confirm compatibility with
   required consumers as described in DESCRIPTION-EVIDENCE. A validator warning
   or failure follows the existing report/fix/re-run and Step 6 approval rules.
   If preflight changed reviewed content, re-pin it and follow Step 5 for the
   affected review axis before publication.
5. **Publish** (VCS-MECHANICS) only with the required decision and passing preflight;
   report the final submitted number or merge SHA. A quiet submit is not evidence
   any audit passed.
6. Note any post-submit verification needed.

The user has final authority on submit, fix, or defer. Always wait for explicit approval
before publishing.

# Myst review input mapping

## Project and spec

Use the project's tracker. Honor a verified spec supplied by the caller;
otherwise follow upstream lookup.
Skip Spec review only with explicit user confirmation or an existing
user-approved `Workflow: skipped (<reason>)` tag for this changeset. If the
spec is missing and no approved tag exists, ask for the source or confirmation
before skipping. Record the skip and its reason in the Spec report.

## Pin one review input

Load only the target's [Git](GIT-INPUTS.md) or [Perforce](PERFORCE-INPUTS.md)
inputs. Give both axes the same scope, revisions, file actions and diff. Verify
caller evidence before dispatch. Stop on stale, incomplete, empty or unverifiable
input. Include available hashes for immutable evidence. For an explicitly
requested snapshot, report its source, age and limits.

Keep pin checks, inventory and context in the coordinator's ledger. Add in-scope
ticket changes missing from the Git range. If a reviewer needs an observation
outside the change, quote it with its source and test conditions. Mark unknown
conditions and leave interpretation to the reviewer.

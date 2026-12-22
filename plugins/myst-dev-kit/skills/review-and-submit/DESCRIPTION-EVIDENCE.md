Run the skill-relative validator [scripts/check_description.py](scripts/check_description.py)
with Python and `--vcs <git|p4> --body <path> --ledger <json>`.

Under `## Evidence`, copy the exact final ledger verdicts onto separate
column-zero `Standards:` and `Spec:` lines. Include the ticket or workflow
skip pointer, the confirmed reason for any Spec skip, and actual preflight
results and limits. Give each remaining `WARNING` or `INFO` finding's ID
and recorded `ACCEPTED` or `DEFERRED` disposition.

Ground risk in the actual rollback options and affected users or systems.
Use `Door` and `Blast Radius` for Git, `Reversibility` and `Impact` for Perforce.

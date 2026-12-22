Under `## Evidence`, put the exact final ledger verdicts on separate
column-zero `Standards:` and `Spec:` lines. Include the ticket or confirmed
skip pointer. Give each remaining WARNING or INFO finding's ID and its
`ACCEPTED` or `DEFERRED` disposition from the final ledger.

Under `## Merge Danger`, describe rollback options (`Door`) and who or what
the change affects (`Blast Radius`).

Run [../review-and-submit/scripts/check_description.py](../review-and-submit/scripts/check_description.py)
with Python and `--vcs git --body <path> --ledger <json>`.

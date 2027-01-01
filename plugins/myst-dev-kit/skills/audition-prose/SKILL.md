---
name: audition-prose
description: Use when the user explicitly asks to inventory agent-facing prose and test which instructions can be removed through controlled ablation.
disable-model-invocation: true
---

# Audition prose

Advisory only. Never hard-block a human. Never delete or publish without explicit approval for that action.

copy dependency: agentic-workflow, prune-prose

Use [local integration](../agentic-workflow/LOCAL-INTEGRATION.md), [classification](../prune-prose/SKILL.md) and the [ablation protocol](references/ablation-protocol.md). Resolve scripts from this installed directory.

## 1. Inventory

Run the [scanner](../prune-prose/scripts/scan_prose.py) read-only with `python ../prune-prose/scripts/scan_prose.py --root <project> --json`. Group by ownership (governing, product, imported, template, historical) independently of exposure. Record exposure and edit eligibility in evidence. Separate product contracts and inactive templates from active rules. Report skipped files and warnings. Split eligible prose into claims.

| File | Bytes | Ownership | Claim | Bucket (delete / enforce / judgment) | Evidence |
| --- | ---: | --- | --- | --- | --- |

**Gate 1** Ask the human to approve enforcement scope. Delete candidates remain proposals.

## 2. Freeze

Turn approved enforceable rules into passing checks, tests or lints first. Freeze identical code and checks across Git worktrees or Perforce/non-Git snapshot copies. Map prose differences to claims. Run `python scripts/audition_prose.py preregister --input plan.json --out preregistration.json` in private storage using absolute paths.

**Gate 2** Obtain human approval of the frozen plan, digest and budget before replicate 1.

## 3. Run

Verify the freeze with `python scripts/audition_prose.py preregister --verify preregistration.json`. The host runs fresh isolated replicates. Keep raw transcripts, original outputs, `key-map.json` and hidden probes outside evaluated workspaces and maintained trees. Run automated probes only on untouched originals.

Use the [protocol's JSON schemas](references/ablation-protocol.md) and bind each input to the approved `preregistration_sha256`. Collect one normalized or Codex JSONL log per run. Inspect gaps and leaks before scoring.

```text
python scripts/audition_prose.py audit-transcript --manifest transcripts.json --preregistration preregistration.json --out audit.json
python scripts/audition_prose.py blind --manifest replicates.json --preregistration preregistration.json --out-dir judge --key-map key-map.json --seed 154
```

Give a separate judge only the blinded directory and rubric. Keep the manifest order private. Use the key map on the host to associate original probe results with blind IDs. Retain the JSON summary from `blind` separately in private storage and copy its `key_map_sha256` into the top level of `probe-results.json`. The seed 154 fixture produces `47b75627a64ae6e33f01d438bd2f2229c82a804aa5148354dc7b87e15be8ef82`. Use the current run's receipt for each new experiment.

## 4. Decide

```text
python scripts/audition_prose.py score --preregistration preregistration.json --key-map key-map.json --judge-scores judge-scores.json --probe-results probe-results.json --transcript-audit audit.json --json --out score.json
```

You can also pass the retained digest with `--expected-key-map-sha256 <hex>`. Scoring requires the probe binding or this flag and checks every supplied binding. Keep the receipt away from the judge. The host rejects manifests and mappings above the frozen replicate budget.

Use `--markdown` in place of `--json` for a scorecard. Omitting the audit gives `INCONCLUSIVE`. Present sanitized findings, contamination and coverage, unopened observations and bundle recommendations. Unopened files and bundle decisions never authorize individual deletions.

**Gate 3** Ask the human to approve specific deletions. Route recurring failures to tests or lints, never new prose.

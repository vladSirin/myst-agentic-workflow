# Agent prose garbage collection verification — 2027-01-01

Ticket #155 records verification for parent Spec #150 (Tickets #151–#155).
Wave 1 covers `prune-prose` and the `review-and-submit` preflight. Wave 2 covers
`audition-prose`, blinding, transcript auditing, and scoring.

Verification ran on Windows with Python `3.13.7`. No version bumps, tags,
commits, or publication occurred.

## Automated Verification & Distribution Checks

| Command or check | Observed result |
|---|---|
| `python -m unittest discover -s tests -p "test_*.py" -v` | **210 passed**, 0 failures, 0 errors. |
| `python tools/verify_upstream.py --require-complete` | Exit `0` — `Verified 26 imported bundles against pinned source; 0 declared pending imports; 8 local skills.` |
| `agy plugin validate ./plugins/myst-dev-kit --strict --json` | Exit `0` — `skills: 34`, `findings: []`. |
| Retired-machinery grep from [the test workflow](../.github/workflows/tests.yml) | Tracked files returned exit `1` (0 hits). Untracked Wave 1 and Wave 2 files had 0 hits. |
| Public `agents/openai.yaml` scan for `display_name` | 0 hits. |
| Excluded-vendor scan across `audition-prose`, `fixtures/audition-prose`, and `tests/test_audition_prose.py` | 0 hits. |
| `git diff --check` | Exit `0`. |
| Python 3.10+ AST compatibility via `ast.parse(..., feature_version=(3, 10))` | Both `scan_prose.py` and `audition_prose.py` passed. |
| Copied-install execution | `scan_prose.py` exit `0`, `audition_prose.py preregister` exit `0`, `audition_prose.py preregister --verify` exit `0`. |
| Copied-install links | All relative links in `prune-prose/SKILL.md` and `audition-prose/SKILL.md` resolved inside the copy. |

The copied-install check used a temporary directory outside the repository
containing `agentic-workflow`, `prune-prose`, and `audition-prose`. Commands ran
from an unrelated working directory.

Adding `review-and-submit` to that minimal copy left `../pr/SKILL.md` unresolved
in `review-and-submit/SKILL.md`. The four-skill copy omitted its separately
documented dependencies `pr`, `p4-description`, and `code-review`.

## Real Read-Only Phase 1 Dogfood Inventory (`myst-agentic-workflow`)

The read-only run used `scan_prose.py --root . --product-glob "plugins/*/skills/**"`.
Raw JSON went only to a temporary directory outside the repository and was
discarded. The scan modified or deleted zero existing documents.

### Full directory walk

The walk counted **12,167 files**, including **11,903** under `fixtures/`.
That directory included local, gitignored upstream test checkouts from prior
sessions. For periodic audits, exclude generated or cached fixture checkouts
with `--skip-glob` or scan tracked files only.

| Metric | Full walk | Tracked only |
|---|---:|---:|
| `eligible_count` | 5094 | 98 |
| `tier1_instruction` | 1676 / 4,010,010 B | 36 / 57,045 B |
| `tier2_working_doc` | 3418 / 8,026,027 B | 62 / 224,531 B |
| `skipped_code` | 3631 | 89 |
| `skipped_human_or_protected` | 3442 | 74 |

### Tracked-only inventory

Passing the output of `git ls-files` via `--p4-files` limited the inventory to
**261 tracked files** totaling **1,162,714 B**.

| Ownership | Exposure | Files | Bytes | Tier 1 | Tier 2 | Skipped |
|---|---|---:|---:|---:|---:|---:|
| governing | conditional | 16 | 99,328 | 0 | 16 | 0 |
| governing | unknown | 33 | 322,197 | 0 | 0 | 33 |
| historical | conditional | 7 | 43,384 | 0 | 7 | 0 |
| historical | unknown | 1 | 268,244 | 0 | 0 | 1 |
| imported | unknown | 68 | 183,494 | 0 | 0 | 68 |
| product | conditional | 36 | 79,404 | 0 | 36 | 0 |
| product | discoverable | 17 | 30,174 | 17 | 0 | 0 |
| product | explicit-only | 15 | 12,403 | 15 | 0 | 0 |
| product | unknown | 61 | 107,203 | 0 | 0 | 61 |
| template | conditional | 6 | 16,039 | 3 | 3 | 0 |
| template | injected | 1 | 844 | 1 | 0 | 0 |

- The repository had no root `AGENTS.md`. The scanner classified `reference/AGENTS.md` (844 B) as `template` / `injected` and kept it separate from active repository governance.
- The 32 tracked product skills split into 17 `discoverable` and 15 `explicit-only`. The two untracked additions, `prune-prose` and `audition-prose`, brought the total to 34.
- The scanner protected and skipped all 68 imported upstream files. It classified 7 ADRs and `CHANGELOG.md` as `historical`.

## Honest Scope, Limitations & Follow-Up Evidence

**Verified locally** through deterministic 9-replicate fixture replay,
adversarial unit and contract tests, mutation controls, and the real read-only
Phase 1 inventory.

**Follow-up pilot evidence remains pending.** The live multi-replicate LLM
ablation pilot against real task branches or snapshots has yet to run.

- **Deferred Wave 1 warning** `W-mixed-recreated` is non-blocking. In mixed/bare Git diff mode, deleting a tracked file and recreating it as untracked causes `scan_prose.py` to overwrite the deletion's `base_bytes` with `0`. This inflates net `delta_bytes`. Preflight still includes the file.
- **Wave 2 review status (PASSED)** — After simplifying `audit-transcript` shell certification to a strict fail-closed single-command allowlist (covering literal file reads, bounded `git status` / `git diff [HEAD] -- <paths>` / `git log -n <N> HEAD -- <paths>`, ancestor-of-forbidden overlap rejection, unquoted backslash rejection, and JSON-escaped single-character `replicate_id` scrubbing), final verification review `pipeline-40bd98ea-c359-41e3-9bda-7e2722be22f6` returned `overall_verdict: pass` (`frontier_spec_verified: true`, zero findings on both Standards and Spec axes).
- **CI coverage** comes from the pinned upstream frontmatter job in GitHub Actions. Its independent YAML parser did not run locally.
- **Release status** remains local and uncommitted for both waves. Separate human review, a `MINOR` version bump per new skill, tagging, and publication authorization remain pending.

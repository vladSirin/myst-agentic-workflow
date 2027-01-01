# Ablation protocol

## Isolation

Start every replicate from the same frozen baseline. For Git, create a clean detached worktree at the pinned revision per run. For Perforce or non-Git, capture one read-only snapshot including approved local changes and make independent copies. Verify the same invariant code and checks by digest before each run. Apply only the condition's prose manifest. Reset session, caches and writable state between runs.

Keep plans, raw transcripts, untouched original outputs, hidden probes, judge material and `key-map.json` in private host storage outside all evaluated workspaces and maintained repository trees. Exclude this storage from evaluated agents' access. Run probes against read-only originals with scratch output elsewhere.

## Freeze before sampling

From the installed skill, use private absolute file paths for these arguments.

```text
python scripts/audition_prose.py preregister --input plan.json --out preregistration.json
python scripts/audition_prose.py preregister --verify preregistration.json
```

Supply exactly these top-level fields. Strings are nonblank, digests are lowercase 64-hex SHA-256, numbers are finite and booleans are distinct from numbers.

- `schema_version` integer 1, `experiment_id` string, `baseline_digest` binding common code and checks, `isolation_mode` either `git-worktree` or `snapshot-copy`.
- `tasks` contains at least one object with unique string `id`, string `title`, `rubric_digest` and a nonempty list of unique string `mandatory_probes`.
- `conditions` contains at least two objects in nondecreasing `prose_bytes` order (nonnegative integers), each with unique string `id`, string `label` and `manifest_digest` binding the prose variant.
- `prune_rule` sets `policy` to `smallest_acceptable_condition`, positive `min_median_delta`, booleans `require_no_probe_regression` and `equality_counts_as_beat`, positive integer `min_valid_replicates_per_task_condition` and `cross_task_aggregation` of `all_tasks_must_pass`, `median_across_tasks` or `mean_across_tasks`.
- `budget` sets integer `max_replicates` at least tasks × conditions × minimum valid replicates per cell, nonnegative integer `max_retries_per_replicate` and positive `timeout_sec`.
- `stopping_rule` is a string. `judge` contains string `model` and `rubric_digest`.

Freeze adds `preregistration_sha256` over the payload excluding that field, using SHA-256 of UTF-8 bytes from `json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False)`. Record the approved hash separately. Verify schema and digest before runs and scoring, compare to the approved hash and recheck referenced artifacts. Changes require a new freeze and approval. Existing outputs are never overwritten.

## Private host files

Every JSON document below includes `schema_version` (integer 1) and the approved `preregistration_sha256`. The host verifies the frozen plan and each binding. Use UTF-8, unique keys and finite numbers. Each manifest has a `replicates` array. Every row identifies a unique `replicate_id`, a frozen `task_id` and a frozen `condition_id`. Use the same identity across files. Supply `workspace_root` and any separate `artifact_root` for isolation. Relative input paths in manifests resolve from the manifest directory.

Use unlinked paths throughout. Private output files must be new and outside judge trees. Both manifests and the key map must stay within the frozen `budget.max_replicates`, counting all rows before disqualification. Validation errors exit 2. Operational errors such as missing input files exit 1. Both audit and score print to stdout unless `--out` names a file.

## Audit transcripts

```text
python scripts/audition_prose.py audit-transcript --manifest transcripts.json --preregistration preregistration.json [--out audit.json]
```

Each row adds a JSONL `path` and `format`. Set a nonempty array of unique `target_files` in the manifest or on each row. The row list overrides the manifest list. Specify restricted paths with string arrays `forbidden_paths`, `oracle_paths`, `rubric_paths`, `other_condition_paths` and `prior_outputs` at either level. Lists combine. Include aliases and private filenames. The audit also checks other conditions' workspace roots and common oracle, rubric, key-map and prior-output names. Boolean `allow_cross_condition_vcs` defaults to false and can be overridden per row. Keep it false to flag branch enumeration, all-branch history, reflogs and inspection of other refs.

Resolve recorded paths, targets and restrictions from each replicate's `workspace_root`. The audit normalizes separators, case, drive names and dot segments lexically, then compares whole path components. Other conditions' workspace and artifact roots are restricted. An unknown destination outside the workspace reached through `..` creates a `workspace_escape` gap. Declare aliases explicitly because lexical resolution cannot follow filesystem links.

`audit-transcript` certifies only a single literal workspace read, including `cat FILE | head -n N` or its short-count and `tail` variants, or a bounded local Git read.
Git allows only `git status`, `git diff -- PATHS`, `git diff HEAD -- PATHS` and `git log -n N HEAD -- PATHS` (also `-N`, positive decimal).
Compound commands, redirections, wrappers, Git pathspecs starting with `:` and anything else outside the allowlist yield `incomplete` coverage and `clean_certified: false`. Record direct reads as structured tool events when available.

Only two formats are supported. Supply one UTF-8 JSON object per line with a final newline.

- `normalized-jsonl` records have `schema_version` 1. Use `type` of `injected`, `opened`, `partially_observed` or `attempted` with a string `path`. Example event `{"schema_version":1,"type":"opened","path":"guide.md"}`.
- For a normalized `shell` event supply `command`, string `output` and optional integer `exit_code` (default 0). Independently verified `resolved_paths` inform exposure and leak checks but cannot clear an `unverified_shell_command` gap. A `child_session` marker signals missing child evidence. Include the child's normalized events directly when available.
- `codex-jsonl` supports the sanitized `response_item` pair in the fixtures. A `payload` of type `function_call` has `name` set to `exec_command`, `call_id` and `arguments` containing a JSON string with `cmd`. A `function_call_output` payload repeats `call_id` and carries string `output` with the process exit code.

The report's `replicates` retain identity and `format`. Each row has `exposure` mapping targets to the strongest evidence, `unopened_files`, `coverage_status`, `coverage_gaps`, `leaks`, `clean_certified` and `exposure_summary`. Direct evidence takes precedence in the order injected, opened, partially observed, attempted. The audit classifies each shell segment separately. A limited read such as `Get-Content -TotalCount 1` or a pipeline ending in `head` or `Select-Object -First` gives `partially_observed`. A target with no evidence is `not_observed` under complete coverage and `unknown` under incomplete coverage. Unopened files exclude injected and opened targets.

Coverage is `complete` or `incomplete`. Gaps include `truncated_jsonl`, `malformed_json_line`, `missing_tool_output`, `unknown_event_shape`, `shell_indirection` and `missing_child_session`. Any gap or leak prevents certification. Incomplete coverage without an observed open reports “no observed open — coverage incomplete”. This lightweight audit recognizes recorded events and common commands. It cannot establish what happened outside the log.

## Blind candidate artifacts

```text
python scripts/audition_prose.py blind --manifest replicates.json --preregistration preregistration.json --out-dir judge --key-map key-map.json [--seed 154]
```

Each replicate adds a nonempty `artifacts` array of objects with a neutral, unique filename `name` and source `path`. Optional row hints are `branch`, `cl` (decimal digits) and `condition_label`. Use arrays `branch_names`, `changelists`, `path_hints` and `redact_terms` on the manifest or individual rows. Provide both local and remote workspace spellings. Use neutral task IDs. The host checks filenames and task IDs for leaks.

Keep both destinations outside candidate roots and source directories. The judge directory must be new or empty. The key map must be new and outside it. The integer seed defaults to 0. The host shuffles manifest rows with that seed and assigns `cand-01`, `cand-02` and so on. Keep the input order confidential because the seed is public. The example dataset uses seed 154.

The host accepts UTF-8 and BOM-marked UTF-8, UTF-16 and UTF-32 in either byte order. It rejects binary and archive extensions and NUL bytes in unmarked input. It preserves encoding and hashes the original and sanitized bytes separately. It removes diff header identifiers, condition hints, standalone replicate IDs of at least two characters, named branches, changelists, workspace paths and literal redaction terms. Both scrubbing and residual checks cover slash, backslash, JSON-escaped and URL-encoded paths. Code hashes remain intact. Surviving identifiers abort publication. Review copies for unlisted hints before releasing them.

- The judge tree contains only `<blind_id>/<name>` copies and `judge-manifest.json`. The manifest adds `blind_seed` and `candidates`. Each candidate contains `blind_id`, `task_id` and `artifacts` with `name` and `sanitized_sha256`.
- The private key map adds `seed`, `mappings` and `key_map_sha256`. Each mapping contains `blind_id`, all three identity fields and `artifacts` with `name`, `original_sha256`, `sanitized_sha256` and a `scrub_counts` object of nonnegative counts by rule.

`blind` hashes the whole key map except its top-level `key_map_sha256` using the same canonical JSON convention as the freeze. The private stdout summary includes that digest. Retain this receipt independently of the map and copy the digest into the top level of the host's `probe-results.json` or pass it directly to `score`. Keep it out of the judge directory. The unchanged fixture with seed 154 gives `47b75627a64ae6e33f01d438bd2f2229c82a804aa5148354dc7b87e15be8ef82`. Regenerate the receipt whenever the inputs change.

## Score the evidence

```text
python scripts/audition_prose.py score --preregistration preregistration.json --key-map key-map.json --judge-scores judge-scores.json --probe-results probe-results.json [--expected-key-map-sha256 <hex>] [--transcript-audit audit.json] [--json | --markdown] [--out score.json]
```

Scoring requires an independent digest from `--expected-key-map-sha256` or `probe-results.json`. Every supplied flag and top-level `key_map_sha256` in the map, probes, scores or audit must match the recomputed digest. A missing independent binding or any mismatch exits 2. Each audit row must match the map's replicate, task and condition tuple.

Judge scores use a `scores` array with `blind_id` and numeric `score`. Original probe results use a `results` array with `blind_id` and `probes` mapping names to pass booleans. Optional `baseline_probes` uses the same shape. Optional `exercised` defaults to true and records whether the added branch ran. Put any `untested_items` string array at the top level of probe results. Supply unique known blind IDs. Optional identity fields must agree with the map. Attach `sanitized_sha256` or `original_sha256` directly to a single-artifact row or supply `artifacts` entries with `name` and the corresponding hashes. Supplied digests must match the map.

A missing score, missing mandatory probe result, missing audit row, leak, incomplete coverage or lack of certification disqualifies the replicate. Omitting the audit makes coverage incomplete for every row. Check valid counts for every frozen task and condition. A short cell or no eligible condition gives `INCONCLUSIVE`, a null selection, reasons and no `PRUNE`. This is a successful report with exit 0.

A failed mandatory probe or regression from a baseline pass always excludes the condition from selection, even on a disqualified or unscored run. Compute each larger minus smaller median score per task using decimal arithmetic. Aggregate those deltas by minimum for `all_tasks_must_pass`, median for `median_across_tasks` or mean for `mean_across_tasks`. A beat requires exceeding `min_median_delta`. Equality also counts when `equality_counts_as_beat` is true. For example, 7.3 minus 7.2 meets a threshold of 0.1 exactly.

Walk eligible conditions from smallest to largest. Select the first that no larger eligible condition beats. With A=9, B=8, C=7 and threshold 2, counting equality lets A beat C. A cannot beat B, so select B, prune `A-only` and keep `B-over-C`. Excluding equality selects C.

JSON is the default. The report includes `overall_verdict` (`DECIDED` or `INCONCLUSIVE`), `selected_condition`, `inconclusive_reasons`, `coverage_status`, `disqualified_replicates`, `ineligible_conditions`, `per_task_breakdown`, and `raw_scores`, `medians` and `ranges` keyed by task then condition. Each entry of `pairwise_comparisons` reports `larger`, `smaller`, `per_task_deltas`, `aggregate_delta` and `beats`. Use `--markdown` for a compact scorecard.

Each `bundle_candidates` entry has `delta`, `larger`, `smaller`, `granularity` of `bundle_candidate` and `verdict`. The highest increment is named `<largest>-only` and others use `<larger>-over-<smaller>`. Keep increments through the selected condition and prune those above it. Explicitly untested items and increments with no exercised run appear separately in `untested_deltas` with `INCONCLUSIVE` verdicts. Every `unopened_observations` entry has `authorizes_deletion` set to false.

Map recommendations to exact manifest differences. Bundle evidence leaves `claim_level_removals` empty. Isolate and rerun individual claims before attributing an effect. Share sanitized findings only and obtain human approval before deleting anything.

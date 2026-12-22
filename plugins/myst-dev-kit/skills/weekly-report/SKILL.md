---
name: weekly-report
description: "Use for a 7-day VCS-agnostic (Perforce/Git) work report with optional token usage and local archive."
argument-hint: "[optional: workspace, --days N, --since ..., audit, --no-tokens, --no-save]"
disable-model-invocation: true
---

Read [Myst's local integration contract](../agentic-workflow/LOCAL-INTEGRATION.md) (`copy dependency: agentic-workflow`) first. Read-only on tracked repo state (`--no-optional-locks` in Git) and **user-invoked only** (for OpenCode, add `"weekly-report": "deny"` under `permission.skill`).

1. **Collect & gate:** Run `scripts/collect_weekly_work.py --workspace "<path>" --vcs <p4|git>` (Git `2.37+`; explicit `--vcs` when both exist; `--days 7` default or `--days <N>` / `--since`). Unless `--no-tokens`, run `scripts/collect_token_usage.py --workspace "<path>" --since "<meta.window_start_iso>" --until "<meta.window_end_iso>" --completed-count <counts.completed>`. Every enabled collector must exit `0` with valid JSON; for VCS output only, verify `meta.complete == true` and `counts.completed == counts.completed_ids_returned == len(completed)` (token JSON lacks those fields). On failure, stop without archiving and report incomplete coverage.
2. **Evidence & privacy:** Ground every ID, count, and verification note in collector output (no invented IDs). Show **tier** labels only — never internal model codenames.
3. **Audit & temporal honesty:** In `audit` mode, expand `wip_older` and `uncommitted_or_default` / working-tree details, and distinguish Perforce bounded fields (`bounded_opened_files_count`) from current-time fields (`current_file_count`, `current_shelved_count`; historical shelf state is unknown). Separate post-window activity (`wip_after_window`, `post_window_files_count`) from window evidence.
4. **Flags & archive:** `--no-tokens` omits all token/cost KPIs, columns, and sections. When workspace token usage is zero, omit per-deliverable workspace efficiency while reporting `all_machine` context and caveats. Unless `--no-save`, pipe finished Markdown to `scripts/save_weekly_report.py --project "<meta.project_name>" --vcs "<meta.vcs>" --window "<meta.window_start_local> to <meta.window_end_local>"` and end with a **Local Archive** notice (links to `saved_path`/`index_path`, archive dir, retained count, 90-day retention).
5. **Synthesis:** Reply in the user's language keeping IDs/tags/symbols in English. Write **3 Key Takeaways** (`<= 22 words` each), group `completed` by workstream ordered by team impact (collapse routine hygiene in `team` mode while keeping every ID), rate `wip_active` readiness, and end with **numbered Next Priorities**. Validate finished reports with `python tools/check_weekly_report.py` when run inside this repo.

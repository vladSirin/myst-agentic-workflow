![Myst Dev Kit Banner](assets/banner.svg)

# myst-agentic-workflow

[![License: MITNC-1.0](https://img.shields.io/badge/License-MITNC--1.0-red.svg)](LICENSE)

**A lean agentic skills library for Antigravity, [Codex](https://github.com/openai/codex), and [OpenCode](https://opencode.ai) — one shared source, per-tool install.**

Skills for the delivery loop (discussion → spec → tickets → triage → implement → verify → review/publish), engineering discipline (TDD, debugging, design, grilling), and a vendored two-axis code-review engine. Protocols are VCS-agnostic, with Perforce and git command forms. The plugin supplies skills and their reference files; it registers no agents, commands, or hooks.

## Highlighted skills

Use these skills to explore a question or work through a decision.

### [Deep dive](plugins/myst-dev-kit/skills/deep-dive/SKILL.md)

Work through a hard decision. Deep dive makes the strongest case for both sides,
asks one key question, and waits for your answer before giving a recommendation.
Invoke `myst-dev-kit:deep-dive` with the decision you want to examine.

Example request:

```text
Use myst-dev-kit:deep-dive to help me decide whether to improve our current tool or replace it.
```

### [Roundtable](plugins/myst-dev-kit/skills/roundtable/SKILL.md)

Explore a topic through a simulated discussion with 3-5 thinkers. A moderator
compares their arguments and draws out the main disagreements and conclusions.
Invoke `myst-dev-kit:roundtable` with the topic you want to explore.

Example request:

```text
Use myst-dev-kit:roundtable to examine the tradeoffs of adding AI agents to our development process.
```

## Version status

For current version status, see [GitHub Releases](https://github.com/vladSirin/myst-agentic-workflow/releases)
and [CHANGELOG.md](CHANGELOG.md). See the [v5.6 acceptance limits](docs/upstream-source-verification.md#v56-acceptance-limits)
for the scope of historical checks.

## Install

| Tool | Install |
|---|---|
| **Antigravity** | `git clone https://github.com/vladSirin/myst-agentic-workflow.git`<br>`cd myst-agentic-workflow`<br>`agy plugin validate ./plugins/myst-dev-kit --strict --json`<br>`agy plugin install ./plugins/myst-dev-kit` |
| **Codex** | Paste both, then start a new session:<br>`codex plugin marketplace add vladSirin/myst-agentic-workflow`<br>`codex plugin add myst-dev-kit@myst` |
| **OpenCode** — or any tool that scans `~/.agents/skills` | `npx skills add vladSirin/myst-agentic-workflow --global` — per-skill selection at personal scope (Node ≥ 22.20; add `--copy` on Windows). Omit `--global` for project scope. |

Antigravity also discovers skills in `.agents/skills` and `~/.gemini/config/skills`.

**Updating** — Antigravity's `agy plugin` has no `update` subcommand. Run
`git pull` in your clone and back up any personal edits inside
`~/.gemini/config/plugins/myst-dev-kit`. Run `agy plugin uninstall myst-dev-kit`,
then `agy plugin install ./plugins/myst-dev-kit`.

For Codex, run `codex plugin marketplace upgrade`. For npx installs, re-run the add command.

Copy installs also need the [refresh cleanup steps](docs/upstream-refresh-install-cleanup.md)
when crossing this migration boundary. Re-running add can leave retired skill
folders. Check ownership and preserve personal edits before replacement or removal.
For a Codex marketplace registered from a local path, re-run
`codex plugin add myst-dev-kit@myst`, then start a new session. Marketplace
upgrade refreshes Git sources; see [SETUP](SETUP.md#update) for the local-path case.

## Migrating from v4

Two steps — details in the [CHANGELOG](CHANGELOG.md)'s v5.0.0 section:

1. Fetch `retire-legacy.ps1` from this repo and run it with `-WhatIf` (report-only), then without. It cleans v4 per-user state — the dedicated clone, generated reviewer agents, stale config keys — refuses to touch state it cannot prove committed, and backs up configs before writing.
2. Run your tool's install commands from the table above.

Also check personal instruction files (`~/.codex/AGENTS.md`, `AGENTS.override.md`) for references to commands v5 removed. The v4 installer scripts are gone; a single deprecation stub remains that prints these steps and exits nonzero. The stub and `retire-legacy.ps1` are transitional and will be removed together in a later MINOR release.

## What you get

[`plugins/myst-dev-kit/skills/`](plugins/myst-dev-kit/skills/) is the library — one directory per skill, one shared source for every tool. Browse it directly: each `SKILL.md`'s frontmatter description is its trigger ("use when…"), which is exactly what your agent reads when deciding to load it.

Codex generates menu labels from namespaced skill names, such as
`myst-dev-kit:handoff` becoming **Myst Dev Kit: Handoff**. Public metadata leaves
`display_name` unset so this host default applies. Invocation policies and short
descriptions stay in local metadata. **Personal** is the installation scope.
OpenCode uses the names in SKILL.md; it does not inherit the Codex display prefix.

Two kinds of skill, split by how they start:

- **User-invoked** — intended to start only on your request. Antigravity natively honors `disable-model-invocation: true` in `SKILL.md` frontmatter. Migrated Codex entries also carry native invocation metadata. OpenCode needs a permission rule and an explicit `/name` command; see the [tested handoff setup](SETUP.md#opencode-invocation-configuration). The frontmatter flag alone does not enforce this in every host.
- **Model-invoked** — the agent loads them itself whenever the task matches the description. You can also call any of them explicitly; the marker only removes the automatic path, never the manual one.

OpenCode 1.18.35 hides skill commands from slash-menu suggestions. A custom
command alias can show a skill in that menu; it must load the public Myst wrapper.
See the [tested menu setup](SETUP.md#slash-menu-suggestions-11835).
Skill discovery, menu display and model execution are separate checks.

### Delivery & publishing

The pipeline: discussion → spec → tickets → triage → implement → verify → review/publish.

Model-invoked:

- **[agentic-workflow](plugins/myst-dev-kit/skills/agentic-workflow/SKILL.md)** — guides non-trivial feature work through acceptance and spec closeout. Covers project pointers, dependency routing, and glossary paths.
- **[review-and-submit](plugins/myst-dev-kit/skills/review-and-submit/SKILL.md)** — mandatory two-axis review, verified Evidence, preflight, and human-gated publication. Copy installs need agentic-workflow, prune-prose, code-review, and the target formatter (pr for Git or p4-description for Perforce).
- **[code-review](plugins/myst-dev-kit/skills/code-review/SKILL.md)** — Matt Pocock's bundled two-axis review starts fresh Standards and Spec reviewers. Myst pins the Git or Perforce input, tracks completion per axis, and returns fixes to the reviewer who raised them. Invoke `myst-dev-kit:code-review`, or its full Myst path in copy hosts ([VCS routing](docs/vcs-review-routing-2026-10-20.md)).
- **[pr](plugins/myst-dev-kit/skills/pr/SKILL.md)** — Git-only PR bodies using intact Matt Pocock source and show-me credits; Myst adds project vocabulary, ticket pointers, and verified review evidence. Never used for P4 targets. Copy installs need agentic-workflow.
- **[p4-description](plugins/myst-dev-kit/skills/p4-description/SKILL.md)** — local Perforce-only descriptions with established title tags, ASCII text, factual review evidence, and Submit Risk. Inspired by pr/show-me; never invokes Git-only pr. Copy installs need agentic-workflow.
- **[changelist-verification](plugins/myst-dev-kit/skills/changelist-verification/SKILL.md)** — hard rule for multi-changeset tasks: execute one at a time with a stop-and-verify gate between each by default. Batch overrides apply only to local work.

User-invoked:

- **[to-spec](plugins/myst-dev-kit/skills/to-spec/SKILL.md)** — synthesize the conversation into a spec through unchanged upstream instructions and local tracker, glossary, and state rules. Copy installs need agentic-workflow.
- **[to-tickets](plugins/myst-dev-kit/skills/to-tickets/SKILL.md)** — Matt Pocock source with Myst tracker routing; split approved work into tracer-bullet tickets with blockers and parent links.
- **[triage](plugins/myst-dev-kit/skills/triage/SKILL.md)** — Matt Pocock source with Myst tracker and glossary routing; categorise, verify, grill, and write agent briefs.
- **[implement](plugins/myst-dev-kit/skills/implement/SKILL.md)** — implement a spec or ticket through Matt Pocock's bundled plain-source skill. Myst resolves ticket IDs and supplies the ticket's committed and uncommitted Git changes or its named Perforce changelist for review. Copy installs need agentic-workflow, tdd, review-and-submit, prune-prose, code-review, and the target formatter required by review-and-submit.
- **[implement-spec](plugins/myst-dev-kit/skills/implement-spec/SKILL.md)** -- Matt Pocock's task-graph/worktree workflow uses fresh agents for an approved Git spec. User-only; never for Perforce. Myst retains project, dependency, review and publication rules. Copy installs need the declared dependencies and their closure.
- **[wayfinder](plugins/myst-dev-kit/skills/wayfinder/SKILL.md)** — Matt Pocock's decision map uses fresh agents for parallel research tickets. Myst maps the tracker, glossary and research artifacts to the project. User-invoked.

### Engineering

Model-invoked:

- **[prune-prose](plugins/myst-dev-kit/skills/prune-prose/SKILL.md)** — local skill that classifies Git diffs and Perforce CLs into Tier 1 instructions and Tier 2 working docs. Copy installs need agentic-workflow.
- **[tdd](plugins/myst-dev-kit/skills/tdd/SKILL.md)** — test-first development through unchanged plain upstream references and red-green cycles, with local glossary and review routing. Copy installs also need agentic-workflow, codebase-design, review-and-submit, prune-prose, code-review, and its target formatter.
- **[diagnosing-bugs](plugins/myst-dev-kit/skills/diagnosing-bugs/SKILL.md)** — Matt Pocock source with Myst glossary and VCS routing; diagnose hard bugs and performance regressions.
- **[design](plugins/myst-dev-kit/skills/design/SKILL.md)** — design and plan documents: correct name, correct location, standard template, WIP-to-final lifecycle.
- **[prototype](plugins/myst-dev-kit/skills/prototype/SKILL.md)** — intact Matt Pocock logic demos and contrasting UI variants, with Myst project/VCS capture and validation routing. Copy installs need agentic-workflow.
- **[codebase-design](plugins/myst-dev-kit/skills/codebase-design/SKILL.md)** — Matt Pocock's deep-module vocabulary and Design It Twice procedure. Fresh agents design alternative interfaces using the project's glossary. Copy installs need agentic-workflow.
- **[domain-modeling](plugins/myst-dev-kit/skills/domain-modeling/SKILL.md)** — Matt Pocock source with Myst glossary-path routing; sharpen domain terms and record durable ADRs. Supports legacy, new, and scoped glossary paths.
- **[research](plugins/myst-dev-kit/skills/research/SKILL.md)** — Matt Pocock's fresh background agent writes a cited note from primary sources. Myst supplies project pointers and write scope. Copy installs need agentic-workflow.
- **[wizard](plugins/myst-dev-kit/skills/wizard/SKILL.md)** — intact Matt Pocock human-only Bash wizard method and fixed template, with Myst setup/CI and VCS capture routing. Copy installs need agentic-workflow.
- **[writing-for-agents](plugins/myst-dev-kit/skills/writing-for-agents/SKILL.md)** — intact upstream writing reference and skill mechanics; Myst resolves project/document scope and authority. Copy installs also need agentic-workflow.

User-invoked:

- **[audition-prose](plugins/myst-dev-kit/skills/audition-prose/SKILL.md)** — local-origin skill for inventorying instructions and testing proposed deletions. User-only. OpenCode needs a [manual invocation rule](SETUP.md#opencode-invocation-configuration). `copy dependency: agentic-workflow, prune-prose`.
- **[improve-codebase-architecture](plugins/myst-dev-kit/skills/improve-codebase-architecture/SKILL.md)** — Matt Pocock's fresh explorer finds deepening opportunities for an HTML report. Myst maps the glossary, ADRs, history and skill dependencies. User-invoked. OpenCode needs its local invocation rule.

### Thinking & productivity

Model-invoked:

- **[grilling](plugins/myst-dev-kit/skills/grilling/SKILL.md)** — Matt Pocock's design interview asks independent questions while a fresh agent checks project facts. Copy installs need agentic-workflow.
- **[roundtable](plugins/myst-dev-kit/skills/roundtable/SKILL.md)** — intact Hammer dialogue method, round controls, and ASCII frames; Myst retains English discovery and local display metadata.

User-invoked:

- **[grill-me](plugins/myst-dev-kit/skills/grill-me/SKILL.md)** — intact Matt Pocock user-only alias, routed to Myst's grilling engine. Copy installs need agentic-workflow and grilling.
- **[grill-with-docs](plugins/myst-dev-kit/skills/grill-with-docs/SKILL.md)** — intact Matt Pocock composition of grilling and domain-modeling, with Myst dependency identity and project-doc mapping. User-only; copy installs need agentic-workflow, grilling, and domain-modeling.
- **[deep-dive](plugins/myst-dev-kit/skills/deep-dive/SKILL.md)** — bring it a decision you keep circling: it steel-mans *both* sides to their strongest versions, surfaces the real crux, asks you one decisive question, and only after your answer gives a verdict with boundary conditions and next actions. For questions still tangled, answers that feel plausible but shaky, or premises you suspect you're not seeing. Original Hammer source is preserved as plain references; English discovery and user-only metadata stay local.
- **[teach](plugins/myst-dev-kit/skills/teach/SKILL.md)** — intact Matt Pocock stateful teaching method and formats, with Myst workspace/vocabulary/authority routing. User-only; copy installs need agentic-workflow.
- **[to-questionnaire](plugins/myst-dev-kit/skills/to-questionnaire/SKILL.md)** — intact Matt Pocock send interview and discovery-questionnaire method, with Myst project/destination/authority routing. User-only; copy installs need agentic-workflow.
- **[handoff](plugins/myst-dev-kit/skills/handoff/SKILL.md)** — compact the conversation into an OS-temporary handoff file. Unchanged upstream bytes in plain references, read through a user-invoked local entry.
- **[wait-what](plugins/myst-dev-kit/skills/wait-what/SKILL.md)** — Matt Pocock source with Myst glossary routing; re-explain with context and simple project terms. User-only; OpenCode needs its local invocation rule.
- **[weekly-report](plugins/myst-dev-kit/skills/weekly-report/SKILL.md)** — local-origin, VCS-agnostic (Perforce and Git) weekly team summary over a rolling 7-day window from the current hour, with optional local AI token usage/value estimation and 90-day local archive. User-only; read-only on VCS. Copy installs need agentic-workflow.

Imported content comes from [mattpocock/skills](https://github.com/mattpocock/skills)
and the Hammer app's advanced-capability bundle
([dreamwords/hammer-releases](https://github.com/dreamwords/hammer-releases);
`deep-dive` by 卡兹克, `roundtable` by 李继刚); the remaining skills are local-origin.
Each of the twenty-four Matt imports records its own pinned upstream commit and file hashes in its UPSTREAM.json.
Both Hammer imports record their selected release and existing permission. [LICENSE](LICENSE) and
per-skill provenance notes preserve their respective attribution.

**Source restoration is complete on main.** All twenty-six
retained or added imports have complete unchanged source bundles and separate
Myst entry points. The source guarantee does not imply identical runtime
behavior: the local entries own Myst integration. The
[plain-reference packaging decision](docs/adr-0009-plain-upstream-references.md)
permits one entry filename mapping while preserving every upstream byte.

See [source verification](docs/upstream-source-verification.md) for provenance
checks and [CONTRIBUTING](CONTRIBUTING.md) for the one-skill PR process.

The [reference templates](reference/README.md) cover project navigation, issue
tracking, triage labels, domain vocabulary, and Unreal Engine ignore rules.

## Support

A working team library shared as-is: no support commitments, no roadmap, and releases track this team's needs. Issues and PRs are welcome ([CONTRIBUTING.md](CONTRIBUTING.md)); responses are best-effort. Pin a tag if you need stability.

## Layout

```
myst-agentic-workflow/
├── README.md / CHANGELOG.md / CONTRIBUTING.md / SETUP.md / LICENSE
├── bump.ps1                          # 2 manifest versions + CHANGELOG check + optional tag
├── retire-legacy.ps1                 # transitional v4-state cleanup (dies with the stub in a later MINOR)
├── .github/workflows/tests.yml       # CI: PS 5.1 parse, ASCII/BOM, lint, pinned-source verification
├── tools/verify_upstream.py          # repository-only pinned-source verifier
├── tools/check_review_probes.py      # scores review protocol probe results
├── upstream-policy.json             # local skills and explicit migration debt
├── .github/workflows/release.yml     # tag push v* -> GitHub Release from the CHANGELOG section
├── .agents/plugins/marketplace.json  # plugin marketplace (Codex native)
├── assets/                           # banner and logo
├── docs/                             # ADRs, migration and verification guides
├── fixtures/                         # review protocol test cases
├── tests/                            # review protocol, upstream verification, and weekly report tests
├── plugins/myst-dev-kit/
│   ├── plugin.json                   # Antigravity manifest
│   ├── .codex-plugin/plugin.json     # Codex manifest
│   ├── README.md                     # standalone plugin overview
│   ├── LICENSE
│   ├── assets/logo.svg
│   └── skills/                       # the library — ONE shared source for every tool
└── reference/                        # starter docs for a consuming project
```

## Releases

Every `v*` tag auto-publishes a GitHub Release with that version's CHANGELOG
section as the body. [GitHub Releases](https://github.com/vladSirin/myst-agentic-workflow/releases)
lists the published versions and artifacts. The [CHANGELOG](CHANGELOG.md)
describes what changed in each version.
Architecture decisions live in the ADRs under [`docs/`](docs/);
[ADR-0007](docs/adr-0007-lean-library-supersedes-vendor-render-model.md) records the
v5 restructure and its tradeoffs.

## License

Myst-authored content is licensed under **MIT + NO CLAUDE (`MITNC-1.0`, `LicenseRef-MITNC-1.0`)**.
It grants MIT-style terms to everyone except the excluded parties defined in
[LICENSE](LICENSE), including Anthropic, PBC, its affiliates, and their tools and models.

Vendored [mattpocock/skills](https://github.com/mattpocock/skills) content remains
MIT-licensed. Hammer v0.30.0 content in `deep-dive` and `roundtable` has no public
license. Vendoring and redistribution rely on the existing owner authorization
(sxc, 2026-08-27). The license notices grant no rights to Hammer content.
See [LICENSE](LICENSE) and each skill's provenance.

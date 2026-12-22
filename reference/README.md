# Consumer project templates

Merge the relevant snippets into the project's existing instructions.
Adjust paths and fill in project choices before use. Live project guidance
takes precedence over these examples.

- [Claude Code](claude/CLAUDE.md) and [Codex/OpenCode](codex/AGENTS.md) provide
  project pointers and link to [setup](../SETUP.md).
- The [workflow map](docs/MustRead/MustRead_agentic_workflow.md) directs
  contributors to local guidance and verification commands.
- Configure the [issue tracker](docs/agents/issue-tracker.md),
  [triage labels](docs/agents/triage-labels.md), and
  [domain docs](docs/agents/domain.md). For glossary structure, see the
  [upstream format](../plugins/myst-dev-kit/skills/domain-modeling/references/upstream/GLOSSARY-FORMAT.md).
- The [Unreal Engine ignore fragment](ue/p4ignore.fragment) belongs in
  the project's `.p4ignore` where applicable.

Wrappers that load agentic-workflow's
[local integration contract](../plugins/myst-dev-kit/skills/agentic-workflow/LOCAL-INTEGRATION.md)
need that skill's whole directory plus their declared skill dependencies in a
copy install. Missing dependencies must be reported, not replaced by a same-name
skill from another package. Project domain templates require explicit local
pointers before use; they do not rename existing vocabulary files.

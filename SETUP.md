# Team Setup — AI Tooling (Claude Code + Codex + OpenCode)

How to get the Myst team's AI setup on your machine, whichever tool(s) you use.

## What you get, from where

| Layer | Delivered by | Contains |
|---|---|---|
| **Committed core** | Perforce sync (automatic) | Team `CLAUDE.md`/`AGENTS.md`, `.claude/settings.json` (hooks + marketplace registration), rules, hook scripts, team docs (`Docs/MustRead`, `Docs/agents`) |
| **Dev kit** | the `myst-dev-kit` plugin (this repo) | the skills library — delivery workflow, publication protocols, engineering/productivity skills, the vendored code-review engine |
| **Personal layer** | you, outside Perforce | `~/.claude/`, `CLAUDE.local.md`, `.claude/settings.local.json`, personal skills/plugins |

Governance is **advisory everywhere**: nothing blocks your work; the server-side
audit reports non-compliant submits to Feishu `#cl-audit` after the fact.

## Install (once per user, per tool)

- **Claude Code**: type `/plugin install myst-dev-kit@myst` into the chat box,
  then restart the session. No `marketplace add` step inside team projects — the
  committed `.claude/settings.json` pre-registers the `myst` marketplace via
  `extraKnownMarketplaces`, and that is the only thing it pre-registers (plugins
  like `context7` come from the built-in `claude-plugins-official` marketplace).
  **Nothing installs itself when you trust the repo** — there is no plugin
  prompt to accept. Outside a team project, register first:
  `claude plugin marketplace add vladSirin/myst-agentic-workflow`.
- **Codex**:

  ```
  codex plugin marketplace add vladSirin/myst-agentic-workflow
  codex plugin add myst-dev-kit@myst
  ```

  then a new session. Codex reads `AGENTS.md` natively from the synced project.
- **OpenCode**: `npx skills add vladSirin/myst-agentic-workflow --global` — pick the
  skills you want; `--global` selects personal scope. Omit it for project scope.
  Add `--copy` on Windows. OpenCode auto-scans the installed skills.
  OpenCode also reads the project's `AGENTS.md` natively.

## OpenCode invocation configuration

OpenCode does not recognize disable-model-invocation; its
[documented skill fields and permissions](https://opencode.ai/docs/skills/#write-frontmatter)
use a separate host policy. To preserve explicit invocation for handoff, merge
this setting into the project's `opencode.json`, preserving existing settings,
then start a fresh session:

```json
{
  "permission": {
    "skill": {
      "handoff": "deny"
    }
  }
}
```

Invoke `/handoff` explicitly or run `opencode run --command handoff`.
The setting blocks model skill-tool calls, including those requested by another
skill, while the explicit command still loads the public wrapper. Both paths
were tested on 1.18.35. Copying the skill directory leaves
this permission unset. Configure it in the host.

### Slash-menu suggestions (1.18.35)

OpenCode 1.18.35
[registers skill commands](https://github.com/anomalyco/opencode/blob/v1.18.35/packages/opencode/src/command/index.ts#L135)
but [hides them from autocomplete](https://github.com/anomalyco/opencode/blob/v1.18.35/packages/tui/src/component/prompt/autocomplete.tsx#L450).
Do not treat a missing suggestion as a missing skill or change the upstream
instructions to fix menu display.

For a visible /handoff suggestion, use an optional
[custom command](https://opencode.ai/docs/commands/#json). Merge these fields
into the project's existing `opencode.json`. Replace the path placeholder with
the absolute path to its installed public Myst entry. Preserve existing settings
and keep the skill-tool denial for this user-only skill.

```json
{
  "permission": {
    "skill": {
      "handoff": "deny"
    }
  },
  "command": {
    "handoff": {
      "description": "Compact the current conversation into a handoff document.",
      "template": "Read and follow the public Myst handoff wrapper at <absolute-installed-path>/handoff/SKILL.md. Follow its bundled source instructions for this request: $ARGUMENTS"
    }
  }
}
```

Start a fresh session and type `/handoff`. The test confirmed that the alias
and description appeared in the menu. Execution and permission enforcement
for this custom template remain unverified.

## Update

- **Claude Code** — two steps, then restart:
  `claude plugin marketplace update myst` then
  `claude plugin update myst-dev-kit@myst`. The marketplace refresh alone moves
  nothing you have installed.
- **Codex** — one step: `codex plugin marketplace upgrade`. There is no separate
  plugin-update subcommand. This refreshes Git marketplace snapshots. For a
  marketplace registered from a local path, re-run
  `codex plugin add myst-dev-kit@myst` to select its changed plugin, then start
  a new session. The local-path refresh alone left the old cache in the tested
  CLI.
- **npx consumers** — re-run the add command at the same selected scope.
  When crossing the upstream refresh boundary, first follow the
  [copy-install cleanup guide](docs/upstream-refresh-install-cleanup.md).
  It covers retired folders, rollback and personal edits. Add does not remove
  every name that disappeared from the selected source.

The [Releases page](https://github.com/vladSirin/myst-agentic-workflow/releases)
is authoritative for published versions. The CHANGELOG head can describe an
unreleased preview. These repository-based install and update commands can select
changes on the default branch before a release is tagged.

Start a fresh session after updating.

## Migrating from v4

If this machine had the v4 kit (installer scripts, the dedicated clone at
`~/.myst-agentic-workflow`, generated reviewer agents):

1. Fetch `retire-legacy.ps1` from this repo and run it with `-WhatIf`
   (report-only), then without. It refuses to touch state it cannot prove
   committed and backs up configs before writing.
2. Run your tool's install one-liner above.
3. If step 1's report flags duplicate install records in
   `~/.claude/plugins/installed_plugins.json` (machines set up before v4.50.0
   that never ran the converge step), follow the recovery command it prints —
   the CHANGELOG's v5.0.0 section has the same instructions.

Details: the CHANGELOG's v5.0.0 section. Also check `CLAUDE.local.md` and
`~/.claude/CLAUDE.md` for references to commands v5 removed.

## Per-tool notes

- **Claude Code** is the fully-loaded tool: always-on rules (`.claude/rules/`),
  team hooks, and the plugin's skills.
- **Codex / OpenCode** read `AGENTS.md` (the same baseline; parity is maintained
  in the depot) plus the plugin's skills. Both spawn the review protocol's
  sub-agents natively; Codex may need `features.multi_agent_v2` enabled in
  `~/.codex/config.toml` once.
- **Opt out** (Claude): `{ "enabledPlugins": { "myst-dev-kit@myst": false } }`
  in `.claude/settings.local.json`. The committed core works regardless.

## Personal layer (never version-controlled)

- **`~/.claude/CLAUDE.md`** — global personal instructions (additive).
- **`CLAUDE.local.md`** at repo root — per-project personal instructions
  (additive; `.p4ignore`d).
- **`.claude/settings.local.json`** — personal hooks/permissions.
  ⚠ To remove a hook locally, DELETE the key — an empty array
  (`"PreToolUse": []`) is an active override that shadows team hooks.
- **`~/.claude/skills/`, `~/.agents/skills/`** — personal skills; personal scope
  overrides project scope in resolution order, so your choice always wins.
- **Codex**: `~/.codex/AGENTS.md` (additive). `AGENTS.override.md` REPLACES the
  project file — escape hatch only.
- Improved something generally useful? Push it back:
  see [CONTRIBUTING.md](CONTRIBUTING.md).

## Verify your install (1 minute)

1. Claude: `/plugin` shows `myst-dev-kit` at the current version; typing `/`
   lists dev-kit skills (`tdd`, `grilling`, `review-and-submit`...).
2. Codex: `codex plugin list` shows `myst-dev-kit@myst` installed.
3. OpenCode: `opencode debug skill` lists the skills you added.
4. For a daily-use check, draft a description through the appropriate skill:
   `pr` for this Git repository, or `p4-description` for a UE Perforce CL.
   Check Summary / Evidence / Merge Danger for Git, or Summary / Evidence /
   Submit Risk for Perforce. Include only actual review results. Discovery and
   a visible menu entry are separate from a successful skill execution.

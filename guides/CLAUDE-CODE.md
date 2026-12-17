# Claude Code runtime

The kit installs into Claude Code as well as Codex. Codex stays the default; add `--runtime claude` to opt in. Everything installs under `~/.claude` (or `CLAUDE_CONFIG_DIR`), never into `~/.codex`.

## What gets installed

| Component | Location | Origin |
| --- | --- | --- |
| Runtime skill and setup skill | `~/.claude/skills/<name>/` | Copied unchanged |
| Nine subagents | `~/.claude/agents/ao_*.md` | Generated from the Codex role TOMLs |
| DeepSeek helper scripts | `~/.claude/scripts/` | Copied, only with `ao_deepseek_worker` |
| Receipt and backups | `~/.claude/.adaptive-agent-orchestrator*/` | Same recoverable lifecycle as Codex |

The Codex role TOMLs stay the single source of truth. `scripts/claude_runtime.py` renders them using [profiles/claude/claude.toml](../profiles/claude/claude.toml):

- Models: `gpt-6-astra` to `opus`, `gpt-6.1-sol` and `gpt-6-luna` to `sonnet`.
- `read-only` to the tools `Read, Grep, Glob`; `workspace-write` adds `Edit, Write, Bash`.
- `ao_explorer` and `ao_reviewer` also get Bash, `ao_researcher` gets web tools, and `ao_deepseek_worker` inherits all tools so MCP stays reachable.
- Codex-only wording in role text (`CODEX_HOME`, `.codex`, `Codex`) is rewritten for Claude.

Edit the mapping file, then reinstall with `--replace`, to change models or tools. Do not edit the generated agents; `doctor` reports them as modified.

## Install

Interactive:

```sh
python scripts/setup.py --runtime claude
```

Direct:

```sh
python scripts/manage.py install --runtime claude
python scripts/manage.py doctor --runtime claude
```

Useful options: `--target DIR`, `--parts skills|roles|all`, `--role ao_reviewer` (with `--parts roles`), `--replace` (backs up differing files first). `--with-profile-config` is rejected because Claude Code has no named runtime presets. `--profile` selects the role source only; the capacity of 4 or 2 is advisory guidance in Claude Code.

Add routing to one project's `CLAUDE.md` (appended, existing content preserved):

```sh
python scripts/register_project.py --runtime claude --project "<PROJECT>" --project-skills
```

`--project-skills` links `<PROJECT>/.claude/skills`, so copy the skills there first, or omit the flag to link the installed user-wide skill.

Uninstall and restore use the same commands as Codex with `--runtime claude`.

## Use

Start a new Claude Code session, run `/agents` to confirm the `ao_*` roles are listed, then ask for orchestration or run `/adaptive-agent-orchestrator <task and acceptance criteria>`.

Optional DeepSeek MCP server, with the project root as the working directory:

```sh
claude mcp add --scope project deepseek_async -- python "<CLAUDE_CONFIG_DIR>/scripts/deepseek_mcp.py"
```

## Limits

- Offline `doctor` checks prove file integrity only. Subagent discovery, model aliases, `effort` support and tool names depend on your Claude Code version and account, and this kit has not run a paid dispatch test.
- Read-only is a tool allowlist plus a prompt contract, not a sandbox. Bash on the explorer and reviewer can in principle write; the role prompt forbids it.
- `agent_usage.py` reads Codex rollouts, so per-child token tables are unavailable under Claude Code.
- `scripts/update.py` hands off to the Codex installer; update Claude installs by rerunning `manage.py install --runtime claude --replace` from the new source.

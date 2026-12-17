# Claude Code runtime adapter

Read this only when the active runtime is Claude Code. The routing policy, topology levels, ownership rules and acceptance bar in `SKILL.md` are unchanged; this page maps the Codex-specific mechanics.

## Mapping

| Codex wording | Claude Code equivalent |
| --- | --- |
| `$adaptive-agent-orchestrator` | `/adaptive-agent-orchestrator`, or ask for orchestration |
| `spawn` with `agent_type` and `message` | Agent tool with `subagent_type` set to the role name and the contract in `prompt` |
| Concurrent children | Several Agent calls in one message. Capacity from the profile is advisory; Claude Code has no per-session thread cap setting |
| send / wait / close | Each Agent call returns when the child finishes; continue a finished child with SendMessage and its agent ID |
| `sandbox_mode` | Tool allowlist in the generated agent file. It limits tools only; there is no OS sandbox |
| Model pins `gpt-6-*` | Aliases from `profiles/claude/claude.toml` (astra to opus, sol and luna to sonnet) |
| `$CODEX_HOME`, `.codex/scripts/` | `$CLAUDE_CONFIG_DIR` (default `~/.claude`), `.claude/scripts/` |
| Project `AGENTS.md` routing | Project `CLAUDE.md` routing block |

## Rules that still apply

- Subagents cannot spawn subagents, so recursive delegation is already impossible. Do not try to work around it.
- Read-only roles hold only read tools, plus Bash for `ao_explorer` and `ao_reviewer` (inspection and running existing checks; the prompt forbids edits). Treat that as a contract, not isolation.
- Name the role from the installed set (`ao_explorer`, `ao_researcher`, `ao_worker`, `ao_worker_complex`, `ao_worker_critical`, `ao_tester`, `ao_reviewer`, `ao_design_advisor`, `ao_deepseek_worker`). If the roles are not installed or not listed in `/agents`, use the built-in `general-purpose` or `Explore` agent with the same contract and say so.
- One writer per path. Run read-only helpers in parallel and writers only on disjoint paths.

## DeepSeek and usage tracking

- `ao_deepseek_worker` keeps every tool so MCP tools stay reachable. Register the optional server once, with an absolute path and the project root as the working directory:

```sh
claude mcp add --scope project deepseek_async -- python "<CLAUDE_CONFIG_DIR>/scripts/deepseek_mcp.py"
```

  Without it the role falls back to the `deepseek_worker.py` wrapper. Both need the `dsh` CLI and never apply a patch to the checkout; root reviews and applies it.
- `agent_usage.py` reads Codex rollout files. Under Claude Code it records no per-child token data, so report usage as unavailable rather than estimating it.

## Limits

Subagent discovery, model access, effort support and tool names depend on the installed Claude Code version and account. Offline checks of the installed files do not prove dispatch. Start a fresh session, confirm the roles appear in `/agents`, and report any gap.

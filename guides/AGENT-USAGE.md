# Agent Usage Guide

Run these commands from the project root. The tool stores only metadata in a SQLite database under `CODEX_HOME/adaptive-orchestrator/analytics`.

## Start a run

```powershell
python scripts/agent_usage.py start
```

`start` uses the current `CODEX_THREAD_ID` and prints the run identifier to use in reports.

## Report a run

```powershell
python scripts/agent_usage.py report RUN_ID --child THREAD_ID --job JOB_ID
python scripts/agent_usage.py report RUN_ID --child THREAD_ID --child THREAD_ID --job JOB_ID --job JOB_ID --json
```

Repeat `--child` and `--job` to include multiple Codex child threads and jobs. Add `--json` for machine-readable output. A requested child or job with no stored record is reported as missing rather than omitted or counted as zero.

Use `--dsh SESSION_ID` for a direct wrapper in this workspace with one turn since start. For MCP use `--job` only. The worker saves measured counters to each attempt artifact even when Codex disconnects. The default job root is required.

Inline example

```powershell
python scripts/agent_usage.py report 01JEXAMPLE --child 019b-child --job 7f3a-job --json
```

## Usage semantics

- **Codex:** reads turn-scoped `token_usage_record` snapshots.
- **DSH v4:** reads `assistant/message` usage per attempt. Requires Python 3.14 with `compression.zstd`; without it, those usage values remain unknown.
- **Unknown is never zero:** missing or unsupported values stay unknown/null and are never coerced or summed as zero.
- **Cache:** cached-input counters are reported separately from input totals and are not added again as usage; missing cache data is unknown, not zero.
- **No billing claims:** these are local metadata observations only. Do not present them as aggregate billing, invoices, exact cost, or provider-verified charges.

## Boundaries

One run covers the root turn active at start, including earlier responses in that
turn. Start before delegation. Repeat start in the same turn to recover its ID.
Supply direct child IDs from the actual trace. The collector requires matching
parent, working directory and root turn. Child logs without these identifiers
remain unknown. Explicit job IDs select whole jobs including prior attempts.
Reports refresh a single SQLite snapshot, retaining selected IDs. Run again after
the last response flushes. The report cannot include the response printing it.

Codex uses response IDs and per-response counters. DSH v4 uses one completed
turn in the worker time window, counting only assistant/message.data.usage.
Its input includes inputTokens plus cacheReadTokens and cacheWriteTokens.
Nested stream usage is a duplicate. No reliable independent reasoning count
was observed for DSH. Gaps, multiple turns or unsupported formats yield unknown.
Use a trusted private Codex home. IDs and token counts are sensitive.
For installed copies use the script under the active Codex home.

## Phase 4.4 context and attribution

Pass the ID returned by start as `usage_run_id` to deepseek_task_start. When
`usage_linked` is true, report RUN_ID includes the entire job on every refresh.
A missing or false flag requires --job. No latest-run inference. Linking
runs on the MCP client side after admission, so a disconnected client may
need manual recovery. Only the default job root with matching CODEX_HOME and
project is supported. No registration changes are required after updating
the scripts and restarting MCP.

For fresh single read-only tasks independent of installed skills, use
`context_mode: "lean"` on start or `--context-mode lean` on the CLI. A
temporary DSH patch disables skill-filesystem and upstream-skills only for
that invocation. Check the observed catalog count because profiles vary.
Use default mode for writes, continuations, or any skill-dependent task.
Read-only is requested permission, not evidence of OS sandboxing.

The JSON report includes first_input, skills, tools, prompt_chars and steps for
new DSH attempts. First input includes the task itself. Character counts
describe logged sections, not token counts. Uncached input means input minus
cache reads, including cache writes. Output includes any reported reasoning.
Use the [paired pilot](../docs/validation/phase44-context.md) for interpretation.

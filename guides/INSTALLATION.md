# Installation details

For AI-guided project-local installation, use [adaptive-orchestrator-setup](../skills/adaptive-orchestrator-setup/SKILL.md).
This is distinct from the existing Codex-home wrappers described below: project skills
go in `.agents/skills/`, roles in `.codex/agents/`, and any concurrency setting is an
explicit project-config merge. The setup skill does not silently invoke the global-default
wrappers or copy itself into the target project.

The installer requires Python 3.11+ and uses only the standard library. Run `./setup.sh` on macOS/Linux or `./setup.ps1` in Windows PowerShell for interactive setup. It installs the runtime and setup skills, asks about optional roles and the target Codex home, then runs the offline integrity check. It reads the package manifest before install and refuses missing, modified, or unlisted distributable files. distribution.json selects paths and permitted extensions; unrelated source artifacts are not installed. Use the extracted release directory as-is.

Setup also asks for a resource profile and an optional named preset, defaulting preset installation to No. Use --profile adaptive or --profile adaptive-max-2-subagents. Both reference the same role bindings and skills. --with-profile-config additionally installs <profile>.config.toml as a receipt-managed component; activate it in a new CLI session with codex -p <profile>. See [profile details](PROFILES.md). Existing base config.toml and project instructions are preserved.

`CODEX_HOME` can point at a custom Codex home; otherwise the installer uses `~/.codex`. `--target` overrides both. Components are installed into `skills/<skill-name>` and `agents/ao_*.toml`. The role files are optional and can be omitted with `--parts skills`. Selecting roles also installs the DeepSeek handoff helper and its process-tree guard under `scripts/`; `ao_deepseek_worker` uses these only when assigned a bounded task and `dsh` is available. The helper requests `read-only`; its report leaves effective DSH permissions unverified. See the [DeepSeek + Codex teammate onboarding guide](DEEPSEEK-CODEX-ONBOARDING.md) for installing DSH, configuring credentials, a one-shot smoke check and first Codex handoff. It returns only the final response and compact run evidence, suppressing raw reasoning/event output.

To add only the DeepSeek bridge role to an existing Codex home without replacing other role files, run `python scripts/manage.py install --parts roles --role ao_deepseek_worker`. This installs the synchronous wrapper, async MCP server, durable job store and process-tree guard under that Codex home; it does not edit any Codex configuration. The installer refuses a conflicting existing file unless `--replace` is explicitly supplied, and preserves replaced content in a recoverable backup.

### Global async MCP

Choose user-wide setup in [the setup skill](../skills/adaptive-orchestrator-setup/SKILL.md#user-wide-setup-explicit-choice-only) to register stdio once in Codex home. Omit cwd so each Codex thread can launch in its own workspace. Keep the script and Python paths absolute. Check for same-name project overrides. Verify with `codex mcp get deepseek_async` and fresh sessions in two repositories. A global tool registration does not authorize sending any project data. Use only explicitly selected, shareable inputs.

On Windows a full Codex App Server shutdown may terminate the worker tree. The optional [independent worker service](#optional-windows-independent-worker-service) can keep an already accepted attempt running after Desktop exit, with no reboot or logoff guarantee. Reloading MCP while the host remains open and shutting down the entire host are different lifecycle events. Inspect unknown jobs manually. For independence from host shutdown use the optional Windows independent worker service or a separately launched project-scoped HTTP service.

### Optional asynchronous DeepSeek MCP bridge

The MCP bridge avoids holding one long-running Codex tool call: `deepseek_task_start`
returns a task ID, then status/wait/list/result tools read durable progress and a
completed patch. Follow-up continues the stored DSH session only when explicitly
requested. The bridge copies only the selected repository-relative input paths into
a job workspace under `<CODEX_HOME>/deepseek-worker/jobs`; it omits `.env*`, `.git`,
`.codex`, common dependency/build caches and recognized credential files. Results and
patches stay in that job-data directory and are never applied to the source checkout.

Opt in by installing the role files, then manually adding a server entry to the
target project's trusted `.codex/config.toml`. Use an absolute path to the installed
server script for each machine. Keep the project root as `cwd` and preserve existing
settings:

```toml
[mcp_servers.deepseek_async]
command = "python"
args = ["<absolute-CODEX_HOME>/scripts/deepseek_mcp.py"]
cwd = "<absolute-target-project>"
startup_timeout_sec = 10
tool_timeout_sec = 60
enabled_tools = [
  "deepseek_task_start",
  "deepseek_task_status",
  "deepseek_task_list",
  "deepseek_task_wait",
  "deepseek_task_followup",
  "deepseek_task_result",
  "deepseek_task_cancel",
]
```

Codex reads project `.codex/config.toml` only for trusted projects. Restart/reload
Codex after the manual config change. To disable the bridge, remove only the
`[mcp_servers.deepseek_async]` table and its child tables from that project config;
uninstalling the optional role removes receipt-managed scripts, but does not edit
Codex configuration. The synchronous worker remains available when this MCP server
is not configured.

Both transports scope all job operations to a single project. Start stdio with
the project as its working directory. Use a local job store with OS file locking.
An attempt holds its lock until completion. A second server skips locked jobs.
After admission, a dedicated local supervisor owns the bounded wrapper, its
timeout and artifacts. Closing Codex, losing the client connection or restarting
MCP does not request cancellation. Work can keep using provider credits. Use
`deepseek_task_cancel` and confirm a terminal status to stop a task.

To reconnect, start either transport with the same resolved workspace and local
job root (and the same Windows user when using the independent worker service).
Use `deepseek_task_list` if the receipt was lost, then
`deepseek_task_status`, `deepseek_task_wait` and `deepseek_task_result` with the
original ID. A wait timeout leaves the worker running. The supervisor updates
`heartbeat_age_seconds` through a per-attempt marker about once per second.
A stale heartbeat alone never authorizes replay. Review the returned patch and
recheck the current checkout before applying it.

The default cap is three simultaneous attempts per job root. Excess submissions
are rejected. Pending prompts are not queued on disk. The wrapper deadline
(600 seconds maximum), provider failures and machine shutdown still apply.
Host policies that kill all descendants also apply; the optional Windows
independent worker service can keep an already accepted attempt running after
Desktop exit, with no reboot or logoff guarantee. For clients that forcibly
terminate process trees, use that service or launch the loopback HTTP server
independently of Codex. The synchronous CLI wrapper does not gain this lifecycle.

If the supervisor crashes, the bridge checks its lock and worker PID. An unknown
attempt requires manual inspection and a new bounded task. For failed or timed-out
jobs, inspect the patch and prior checks before setting `partial_reviewed=true`
on follow-up. Missing or failed cleanup evidence blocks continuation.

#### Opt-in long MCP tasks

Budget mode is opt-in. On `deepseek_task_start`, supply `total_seconds` (`601` to
`3600` wall seconds counted from first admission), `max_attempts` (`2` to `12`,
including the first attempt) and a short `checkpoint_id` label together; partial
budget fields are rejected. Each `timeout_seconds` must be at most `600` and is
clipped to the remaining wall budget. The budget caps wrapper invocations and wall
time, not dollars or tokens. Review time counts. Cleanup and artifact collection
can finish after the deadline. A timed-out outer supervisor may leave an unknown
outcome. Only completed and clean wrapper timeouts are eligible for continuation.
A failed, unknown or cancelled checkpoint stops this chain. Root must be present
to review each slice. No unattended restart is scheduled.

Read `budget.remaining_seconds`, `budget.remaining_attempts` and the current
`attempt` before continuing. Results include `history` with prior checkpoint IDs
and artifact paths. Patches are cumulative against the original snapshot.
Review the latest patch once rather than applying every cumulative patch.

```json
{
  "task": "Implement the parser fix and run focused checks.",
  "input_paths": ["src/parser.py"],
  "permission_mode": "workspace-write",
  "timeout_seconds": 600,
  "total_seconds": 1800,
  "max_attempts": 4,
  "checkpoint_id": "parser-1"
}
```

Acceptance is root-only. The root agent reviews returned artifacts and partial
changes before continuing with `deepseek_task_followup`, sending `task_id`, a
narrow task, `expected_attempt` (the previous attempt number), a new unique
`checkpoint_id` and `partial_reviewed=true`, even when the previous checkpoint
completed:

```json
{
  "task_id": "task-...",
  "task": "Fix only the failing edge case and report the diff.",
  "expected_attempt": 1,
  "checkpoint_id": "parser-2",
  "partial_reviewed": true,
  "timeout_seconds": 300
}
```

Follow-up must use the same persisted DSH session, workspace and permission mode,
and the prior attempt must have stopped cleanly. Stale attempts with an unexpected
`expected_attempt` are rejected. The bridge never replays an attempt automatically,
including after failure, timeout, cancellation or host shutdown. Without the
optional Windows independent worker service, a host shutdown can terminate the
supervisor, worker tree and cleanup processes; the service runs only an already
accepted attempt after Desktop exit and has no reboot or logoff guarantee.
Inspect status, artifacts and leftover processes before retrying, and never treat
a host restart as acceptance. Work may still consume provider credits.

#### Optional Windows independent worker service

On Windows, the optional independent worker service registers one on-demand
Task Scheduler entry per user and job root. It runs as an interactive limited
account, has no login trigger, and opens no network listener. It is not used
until explicitly enabled for the stdio server.

Use the same Python interpreter and Windows account as the MCP server.
These examples assume the default user installation. Adjust the script path
for a custom Codex home and pass the same `--job-root` on every command
if configured. Register the service and verify its status.

```powershell
python "$HOME/.codex/scripts/deepseek_service.py" install
python "$HOME/.codex/scripts/deepseek_service.py" status
```

Then add `--independent-service` to the existing `deepseek_async` stdio `args`
in the active user or project Codex config and reload Codex:

```toml
args = ["<absolute-CODEX_HOME>/scripts/deepseek_mcp.py", "--independent-service"]
```

The service must use the same Windows user and job root as Codex. DSH must
already work outside Codex in that environment. Short-lived handoff files are
encrypted with Windows DPAPI. Stale handoffs older than 15 minutes are pruned on the next submission. Job artifacts remain sensitive. The same
600-second checkpoint limit still applies. After the Desktop host exits, the
service runs only an attempt that was already accepted. It never grants
automatic approval or replays an attempt. Root must reconnect with the same
user and job root to review results and continue. No reboot or logoff guarantee
applies.

To uninstall, drain jobs, remove `--independent-service` from the
`deepseek_async` stdio args, reload Codex, then run:

```powershell
python "$HOME/.codex/scripts/deepseek_service.py" uninstall
```

#### Shared HTTP server and dashboard pilot

The optional HTTP mode lets Codex and another MCP client use the same running job
manager, so task IDs and lifecycle state are shared. Install its extra dependency
in a dedicated virtual environment from the kit directory with
`python -m pip install -r requirements-mcp-http.txt` (MCP 1.x, >=1.28).
Keep that environment active when starting the server from the
target project:

```powershell
python <CODEX_HOME>/scripts/deepseek_mcp_http.py --workspace-root <absolute-target-project>
```

It binds to `127.0.0.1:8765` and exposes Streamable HTTP at `/mcp`. To use a
different port in `1..65535`, pass `--port`:

```powershell
python <CODEX_HOME>/scripts/deepseek_mcp_http.py --workspace-root <absolute-target-project> --port 9001
```

The custom example exposes `http://127.0.0.1:9001/mcp`; the host stays fixed at
`127.0.0.1` and the path stays `/mcp`. Configure both clients to this same endpoint.
The server pins one workspace at startup; callers
cannot choose arbitrary workspace paths. Its dashboard UI is returned with task
tool results, while tools retain text/JSON results for hosts without MCP Apps UI.
Both current transports can observe and request cancellation of the same job.
Drain jobs before upgrading. Older servers can invalidate live job state.

This is a local development pilot only. Do not expose the endpoint with a tunnel or
public listener: this version has no authentication layer. ChatGPT's remote MCP
connection and actual iframe rendering are not verified by package tests and need
a separately secured HTTPS deployment and ChatGPT connection setup.

The bridge's isolated workspace is an output boundary, not an OS sandbox. DSH still
runs with its own user identity and may be able to access other files/services under
that identity. Review selected inputs before sending them to the configured DeepSeek
service. `read-only` / `workspace-write` records the requested DSH mode; effective
permissions remain unverified. Codex must inspect the returned patch and run its own
acceptance checks before applying it.

On conflict, inspect the existing destination first. `--replace` makes a recoverable copy and updates only the named components. A receipt at `.adaptive-agent-orchestrator/install.json` records hashes for components managed by this kit. Uninstall acts only on receipt-listed paths; modified contents require `--force` and are backed up. Restore a backup with `python3 scripts/manage.py restore BACKUP_ID`; restoration also preserves the current contents. `config.toml`, other agent definitions, and unrelated skills are not managed.

After installation, start a new Codex session and invoke one of the skill names. If discovery fails, check the exact Codex home used by the running runtime, inspect its skill/agent search configuration, then run `doctor --target PATH`. Do not infer effective model selection just from a TOML declaration: confirm it in runtime output when that matters.

## Register skill routing in a project

Interactive setup now asks for an existing project directory. After install and
doctor succeed, it automatically appends a clearly marked routing block to that
project's `AGENTS.md` (creates the file if missing). Enter skips this step; setup
never guesses a project from the kit checkout or modifies global instructions.
The block links only to the installed adaptive-agent-orchestrator skill.
It guides automatic consideration, small-task root-only behavior and conditional
graph/report creation. It is guidance, not proof of runtime invocation.

For another project, or after a direct `manage.py install`, run:

```sh
python scripts/register_project.py --project /path/to/project --target /path/to/codex-home --skill adaptive-agent-orchestrator
```

`--target` defaults to `CODEX_HOME` or `~/.codex`. Registration requires the runtime skill.
Existing blocks that reference a legacy alias require manual review before registration.
Existing content is preserved byte-for-byte as a prefix, including BOM and line
endings (UTF-8 or BOM-marked UTF-16). Identical reruns do nothing. Edited, duplicate
or incomplete managed blocks stop registration without rewriting anything.
Symlink/reparse targets and existing registration locks are refused. A stale
`.AGENTS.md.orchestrator.lock` after interruption must be inspected before retry;
if append was interrupted, inspect the partial block as well. Avoid concurrent
editor writes during registration: the lock coordinates installers, not editors.

Registration is intentionally outside installer receipt ownership. Uninstall and
restore do not erase project instructions; after uninstall/moving Codex home,
review/remove the marked routing section yourself. A changed registration is
never automatically replaced. Skill install may succeed even if project routing
fails: setup reports this separately and returns failure rather than claiming full
completion. Do not commit machine-specific absolute skill paths to a shared repo
without review; each teammate should register against their own installation.

For already installed project-local skills, use portable relative routing instead:

```sh
python scripts/register_project.py --project /path/to/project --project-skills --skill adaptive-agent-orchestrator
```

`--project-skills` verifies the selected entries in that project's `.agents/skills/`
and cannot be combined with `--target`. It never falls back to global skills. Changing
an existing absolute-path block to relative paths still requires manual review of the
conflicting block; the helper refuses to replace it. The same append-only encoding,
lock, symlink and rerun safeguards apply.

## DeepSeek worker limits and evidence

Send UTF-8 task text on stdin to `python scripts/deepseek_worker.py`. The JSON
response uses ASCII escapes, so Unicode answers survive legacy Windows terminal
encodings; a JSON decoder restores the original text. Raw DSH events and stderr
are not forwarded. This wrapper does not change Astra/Luna model configuration.

The wrapper caps stdout at 1 MiB and stderr at 256 KiB, drains both concurrently,
and stops the owned process tree on overflow or timeout. `--max-stdout-bytes` and
`--max-stderr-bytes` can lower those caps. Each JSON event is limited to 64 KiB,
with at most 4096 lines processed. Malformed UTF-8/JSON, duplicate JSON keys,
nonfinite numbers, conflicting session IDs, duplicate/empty finals, error events,
or a nonzero child exit cannot produce a successful answer. Unknown event types
are counted as `other`; only a successful final answer enters the parent context.
The task input itself is limited to 1 MiB. Timeout remains 1–600 seconds, followed
by bounded cleanup; descendants outside the owned process tree are not covered.

Child environment inheritance uses an explicit allowlist: OS executable paths,
Windows system directories, user/config/cache directories, temporary directories,
locale variables and `DEEPSEEK_API_KEY` for authentication. Unrelated provider keys,
`NODE_OPTIONS`, `PYTHONPATH`, arbitrary `DSH_*`, proxy and custom certificate
variables are not inherited. `DSH_PERMISSION_MODE` is set from the selected flag.
Custom deployments relying on excluded variables need an explicit, reviewed
allowlist change. This filtering does not sandbox DSH's access to files, its own
stored credentials, config or services; it never reads or copies `.env` files.

Report fields distinguish `requested_permission_mode` from
`effective_permission_mode` (currently `null`) and `permission_verification`
(`unverified`). This replaces the ambiguous `permission_mode` field. The Codex
role's `workspace-write` sandbox and DSH's requested `read-only` mode are separate
layers; neither a flag echo nor a child event proves enforcement.

`exit_code` preserves the child's observed code; the wrapper returns 0 for a valid
success, 124 for timeout and 1 for job/protocol/output/cleanup failures (2 for invalid
input, 127 for a missing CLI). Failed runs omit `answer`. A missing session is
reported as `session_id: null`, `session_evidence: missing`; an observed ID is
child-reported correlation, not independent attestation. Timeout/overflow retain
captured session evidence and mark `output_capture_complete: false`. Observed byte
counts may be lower bounds when capture stops early. `cleanup_errors` records
cleanup problems separately without replacing the primary timeout/overflow reason.

The offline integration suite uses real subprocesses and process guards with a
fake DSH protocol, including Windows `.cmd` launch, UTF-8/CP1252, blocked stdin,
output floods, failed jobs and descendant-held pipes. It spends no model credits
and does not establish live DSH compatibility or effective permission enforcement.

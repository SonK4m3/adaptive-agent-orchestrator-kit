# Model Routing & Delegation Policy

## Purpose and ownership

Prioritize accepted correctness and hard constraints. Normally optimize time next. For flexible, cost-sensitive work follow the [economy policy](economy.md). Root owns architecture, integration, review of the actual diff and final acceptance.

## Routing order

Apply these checks in order:

1. **Constraints and execution capability:** honor privacy, user and repository constraints; verify that the selected worker and workspace can perform the required operation. Requested permission is not proof of effective permission.
2. **Task clarity:** ensure the objective, owned paths, constraints, and acceptance checks are concrete enough for the next workstream. If missing context could change the solution, explore first.
3. **Risk:** decide whether architecture reasoning, specialist input, or independent review is needed before or after implementation.
4. **Delegation benefit:** compare parallel or external work with root execution, including setup, handoff, and verification overhead.

Root may implement directly when work is tiny or tightly coupled, external sharing is unsuitable, or delegation does not add value. For suitable implementation delegation, DeepSeek Harness is the default worker through the existing `scripts/deepseek_worker.py` wrapper. Root may invoke it directly; no Luna supervisor or minimum Codex subagent count is required. Do not dispatch DeepSeek merely to test a route already known to be unavailable or incompatible.

## Work topology and specialists

- **L0:** root only, including direct tool use where appropriate.
- **L1:** root plus one useful worker or specialist. A direct DeepSeek wrapper invocation is a delegated workstream even when no Codex subagent is spawned.
- **L2:** two or more independent workstreams whose separate outputs reduce time or risk.
- **L3:** staged or parallel work for material cross-system complexity, dependency chains, or high-risk verification.

Topology level describes coordinated workstreams, not Codex subagent count. No minimum number of agents is required. Split larger implementation into bounded tasks with explicit acceptance; execute dependent DeepSeek tasks sequentially, review each handoff before the next writer, and parallelize only independent work with exclusive write ownership.

Use Luna Explorer when code structure, behavior, or a reproduction is unclear and resolving it can change the implementation. Use Luna Researcher for version-sensitive external facts that need current primary sources. Use Astra for consequential architecture decisions or independent review when risk warrants it. These roles are demand-driven: do not repeat exploration already completed or add a specialist without a distinct output.

## DeepSeek execution and fallback

Before dispatch, state the task contract, exclusive write scope, cwd/worktree, requested permission, and independent acceptance checks. Send only relevant non-sensitive context. Keep the active repository or selected worktree as the wrapper cwd; the wrapper has no `--cwd` option. Confirm the actual cwd and Git root. The DSH session or tool cwd can differ from the intended file target, so verify both.

### Existing wrapper interface

When the optional `deepseek-async` MCP server is available and a task may outlive one tool call, prefer `deepseek_task_start`, then track by task ID with status/wait/list and fetch the result after it settles. Supply only explicit repository-relative input paths. The bridge copies those paths into its job workspace, excludes sensitive/config/cache paths, and returns a patch artifact that root must inspect and apply explicitly. A requested DSH permission mode remains a request, not verified effective permission. MCP absence or a short task may use the synchronous wrapper below.

Read the selected `scripts/deepseek_worker.py --help` and implementation before building a command. Resolve the wrapper from the active checkout first, then `<CODEX_HOME>/scripts/deepseek_worker.py` (default `<USERPROFILE>/.codex/scripts/deepseek_worker.py`); resolve it to an absolute path before changing cwd. A fixture or disposable workspace uses its own cwd. Send the task as UTF-8 on stdin; never interpolate task text into shell source. The supported flags are `--permission-mode read-only|workspace-write`, `--timeout-seconds 1..600`, `--session-id`, `--max-stdout-bytes`, and `--max-stderr-bytes`. Read-only is the default. Select workspace-write only for an explicitly authorized implementation contract with exclusive ownership.

The wrapper uses `dsh --profile headless --json -` with a temporary `--patch` for fresh Default and Lean workers selecting `deepseek-official` / `deepseek-flash` (DeepSeek V4.1 Flash 1214 per the [2026-12-14 release](https://api-docs.deepseek.com/updates/)). This is a rolling alias. Report the observed model ID. Resumes preserve the session. The wrapper runs in the caller's current directory and emits one JSON report. An explicit `--session-id ID` adds DSH's `--session-id ID` to resume that persisted session; the continuation task is still sent on stdin. Record the wrapper's exit code separately from the child's `exit_code`. `status=completed` and a final answer indicate session completion, not accepted implementation. `final_reason` preserves a bounded categorical reason from DSH's final event. `failure_layer` distinguishes wrapper timeout/output/I/O, invalid event protocol, DSH failure and cleanup failure. A timeout imposed by the parent Codex runtime may terminate the wrapper before it emits a report; that case has no wrapper evidence and must be recorded as an outer-runtime interruption, not guessed to be a DSH/provider timeout. The wrapper's `effective_permission_mode: null` and `permission_verification: unverified` are intentional: the wrapper report does not observe DSH's composed session permissions. On the tested DSH 0.2.1-rc.3, the public headless JSON stream does not include permission events, so a successful write or the requested `DSH_PERMISSION_MODE` alone cannot verify the active mode.

### Independent worker on Windows

When a task must survive closing Codex, check the stdio registration for
`--independent-service` and verify the admission receipt reports
`execution_host=windows-task-scheduler`. Report the task ID immediately.
An accepted attempt may keep consuming credits after the client exits. Do not
promise survival from the synchronous CLI or default stdio mode. If admission is
uncertain, list existing jobs before retrying. On reconnect use the same user,
workspace and job root. Inspect the result and recheck the current checkout.
Only the accepted attempt runs unattended. No automatic approval, continuation,
reboot recovery, source patch application or final acceptance is delegated.

### Long MCP tasks

For a 30–60 minute task with authorized bounded continuation, inspect the actual MCP tool schema first. Require support for `total_seconds`, `max_attempts` and `expected_attempt`. When absent report the limitation. Never silently split a hard budget into new jobs. Leave ordinary tasks unchanged.

1. Plan reviewable slices with unique short checkpoint labels, outputs and tests. Pick a wall budget of 601–3600 seconds and 2–12 wrapper invocations including the first, within the user's limits. Include time for Root review. These limits do not enforce a currency or token cap. If such a hard cap is required, verify independent enforcement before dispatch.
2. Call `deepseek_task_start` once with explicit input paths, the first narrow task, `checkpoint_id`, `total_seconds`, `max_attempts` and `timeout_seconds` up to 600. Report the task ID. Poll the same ID, never resubmit on a lost reply.
3. At each stop fetch `deepseek_task_result`. Review the cumulative patch against the initial baseline, changed paths, session, cleanup and checks. Retain attempt and evidence pointers. Stop if accepted, blocked, out of budget or lacking new evidence. A completed checkpoint is not final acceptance.
4. Only after review and confirmed stop, for a completed or cleanly timed-out checkpoint, call `deepseek_task_followup` with the same task ID, `expected_attempt` from the reviewed result, `partial_reviewed=true`, a fresh `checkpoint_id` and only remaining work. Never reuse an old review after a stale attempt error. A reviewer must actually inspect partial state before setting the flag. Recheck remaining time and attempts after every response.
5. Do not auto-replay a failed, cancelled or unknown attempt. Report unfinished criteria with the last available artifacts. A new budget needs a separate decision. Continuation requires an active Root. Host shutdown and provider limits still apply.

### Checkpoints and explicit resume

For work likely to exceed one wrapper timeout, split it into checkpoints with a concrete output and acceptance check each. Prefer separate bounded work packets for independently verifiable slices; keep shared integration with root. The worker should report completed checkpoint IDs, changed paths and checks before starting another slice. Root reviews checkpoint evidence and the diff before granting the next write scope.

After a wrapper timeout, use its session ID only when present, the child process tree has stopped, cleanup is clean, and root has inspected partial changes and restored exclusive ownership. Resume explicitly with `--session-id ID` and a narrow continuation prompt that asks DSH to inspect what is already done and complete only the remaining checkpoint. Do not automatically replay the original task or repeat side effects. If the session is unknown, cleanup is unresolved, or partial state cannot be assessed, hand off to root/Codex after reviewing the workspace. A session ID is not proof that DSH persisted resumable state.

Keep permission evidence in distinct fields:

- `requested_permission_mode`: the wrapper argument supplied to the child.
- `session_permission_preset`: `permission/preset` from independently inspected session evidence, when available.
- `effective_sandbox_mode`: `sandbox/mode` from that session evidence, when available.
- `approval_policy`: `approval/policy` from that session evidence, when available.
- `filesystem_enforcement`: `verified` only after a separate, bounded negative-control operation confirms an out-of-scope write is denied; otherwise `unverified`.

Session permission events confirm the mode recorded for that session, not that every OS-level restriction worked. Do not make the wrapper depend on a private, version-specific session-log format without a stable DSH interface. A successful write confirms positive write capability only. Session IDs are correlation evidence, not proof of model identity or filesystem isolation. Do not forward raw stderr or reasoning.

Classify failures separately:

- **Missing credentials:** on `final_reason=missing_credential` or confirmed missing authentication, skip further calls using that configuration. Continue locally when feasible. Never copy keys into tasks or logs.
- **Provider availability:** a confirmed transient such as `server is busy` may receive at most one bounded retry when time remains, the worker has stopped, cleanup is clean, and no unsafe partial diff exists.
- **Workspace or sandbox incompatibility:** a confirmed ACL/path failure is an execution constraint, not a model-quality failure. Do not retry the same known-incompatible workspace. In particular, the observed Windows `grantWrite(...D:\Web\adaptive-agent-orchestrator-kit)` failure must route to Codex fallback or a separately selected workspace whose write capability is already evidenced; a user-profile worktree is a candidate, not automatic infrastructure. Never disable sandbox restrictions.
- **Timeout:** distinguish `failure_layer=wrapper` with `status=timeout` from a missing wrapper report caused by the parent Codex runtime. Preserve any reported session ID; an explicit resume may be considered only under the checkpoint/resume gate above. Never blind-replay the original task.
- **Protocol failure or runtime error:** treat as execution unavailable/unknown. Inspect partial changes and process cleanup; retry only if a bounded attempt is justified by new evidence.
- **Acceptance failure after completed execution:** treat as implementation quality. Root reviews the diff and tests. If the same DSH session can safely accept one focused correction through the supported interface, request one; otherwise hand off to a Codex writer.

When falling back, select an available writable Codex role by its actual configured model/effort, task capability, and permissions. Do not infer model family from a role name or assume root is Astra. Keep the same acceptance bar and pass only context needed to continue; do not repeat completed exploration. Preserve all model configuration.

Before any retry or writer handoff, confirm the prior worker/process tree has stopped, `cleanup_errors` is empty, inspect partial changes, and establish exclusive ownership. If cleanup or ownership is unresolved, do not start another writer on those paths.

## Independent acceptance

Root checks the actual diff, including untracked files, confirms changed paths stay within scope, and runs the requested acceptance checks independently. A completed wrapper status or worker claim does not establish correctness. Report requested permission, session-recorded preset/sandbox/approval, and filesystem enforcement separately. If the wrapper is the only evidence, retain `effective_permission_mode: null` and `permission_verification: unverified`; if session events are independently available, report their exact values as session evidence without claiming OS enforcement. Record model pins separately from runtime-confirmed model identity.


## Routing contract

```json
{
  "default_implementation_worker": "deepseek",
  "routing_order": ["constraints_and_execution_capability", "task_clarity", "risk", "delegation_benefit"],
  "root_direct_when": ["tiny_or_tightly_coupled", "external_sharing_unsuitable", "delegation_has_no_net_benefit"],
  "specialists": {"exploration_or_current_research": "luna_on_demand", "architecture_or_independent_review": "astra_on_demand"},
  "minimum_codex_subagents": 0,
  "provider_availability_retries": 1,
  "retry_timeout_seconds": 60,
  "retry_known_incompatible_workspace": false,
  "handoff_requires": ["owned_processes_stopped", "cleanup_errors_empty", "diff_reviewed"],
  "verification_owner": "codex"
}
```
# Shared HTTP task service

For work that must survive client disconnects, prefer the asynchronous MCP tools.
Return the task ID to the user as soon as admission succeeds. A local supervisor
owns the attempt through MCP restarts. Reconnect via stdio or the shared
`deepseek_mcp_http.py` service with the same workspace and job root. On a lost
reply, list and inspect existing jobs before submitting anything. Wait on the
original ID. Never replay work based on a stale heartbeat. Confirm cancellation
before transferring ownership. Recheck the current checkout before applying a
patch. A synchronous wrapper cannot promise this lifecycle.
The HTTP service is a local pilot bound to loopback with one configured workspace;
it has no authentication or public deployment support. Do not tunnel or expose it.
Use ordinary text tool results when the host does not render the optional dashboard.

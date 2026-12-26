---
name: adaptive-agent-orchestrator
description: "Hybrid coding orchestration: default to DeepSeek-first delegation with Astra/Luna fallback. Coordinate scope, exclusive ownership and independent verification; adapt topology to the task."
---

# Adaptive coding orchestration

For Claude Code, read the [runtime adapter](references/claude-runtime.md) first. Use this skill for coding tasks. Setup and retrospective surveys are separate workflows. Do not change model pins, configuration or external permissions, or run paid benchmarks merely to apply this skill.

## Model routing and delegation

Root owns requirements, scope, planning, integration, diff review, and final acceptance regardless of its configured model. Meet every requirement and hard constraint first. Normally optimize elapsed time next, then cost. When the user wants the lowest cost and timing is flexible, minimize expected cost **through acceptance**. Keep the same tests and risk review. Respect explicit topology and model requests within permissions, runtime and budget.

Decide per outcome. Check constraints and capability, clarity, risk and net delegation benefit in that order. File count, difficulty and available slots alone never require another agent.

| Work | First action | Acceptance |
| --- | --- | --- |
| Tiny edit, lookup, deterministic calculation or coupled chain (L0) | Root uses existing tools. Skip planning helpers, diagrams, role files and worker calls. | Check the changed behavior or exact result and required project gates. |
| Clear, bounded implementation (L1) | Prefer one direct DeepSeek worker when sharing is authorized, execution feasible and handoff worthwhile. Combine related changes and focused tests that need the same context. | Root reviews actual paths, diff and tests independently. |
| Independent deliverables (L2) | Freeze interfaces, then start only useful independent packets with disjoint ownership. Serialize conflicts. | Check each contract and the assembled behavior. |
| Complex dependencies or material risk (L3) | Root resolves the hardest unknown first with a reproduction or small experiment. Establish invariants, interface tests and rollback where relevant. Delegate stable slices in stages. | Review and accept prerequisites before dependents. Verify failure paths, integration and independent review findings. |

Keep uncertain design and consequential decisions with Root. A complex task may stay L0. A one-line change to authorization may require independent review. Use Luna for discovery that can change the solution or current research, Astra for material design advice or independent review, only when useful and available. Read [role bindings](references/roles.md) before selecting a named role. Never infer the effective model from a role name.

## Economy decisions

Compare the **remaining** cost of local completion with worker input, output, repeated context, Root handoff, integration, verification and likely rework. Exclude sunk costs. Use comparable measurements or explicit estimates in one unit. Keep subscription credits, provider tokens, time and money separate. Unknown prices are unknown. Favor local tools on ties. A hard money or token limit needs real enforcement before a paid call. If infeasible, report the conflict and continue independent authorized work.

For a nontrivial choice between competing packets, shared paths or limited calls, use the [offline planner](references/economy.md) when useful. It recommends the next batch only. No plan file is required. Without Python apply these rules directly. Stop adding workers when the remaining work is cheaper locally, evidence stops improving or all checks pass.

Before any DeepSeek call follow [DeepSeek execution and recovery](references/deepseek-first.md). Use the existing wrapper directly or the available async MCP tools. No supervisor is required. Supply only necessary non-sensitive inputs. Prefer lean context only for a fresh single read-only attempt known to need no skills. Keep default for code, uncertainty, skills and continuation. Do not repeat a worker's investigation at Root.

## Keep Codex context small

For large reads and noisy checks prefer [context.py](scripts/context.py) in this skill. Run with Python from the workspace. Use `source PATH --symbol Class.method` for Python or `source PATH --lines 30:75` for UTF-8 text. Reuse evidence within this task only. Add `--seen VIEW_ID` for a repeat if the original view is still in context. Never reuse a truncated excerpt as complete. Inspect missing dependencies, callers and full changes as needed. Save verbose output once outside tracked files, capture the original exit code immediately, then use `log PATH --exit-code N`. Expand failures and check actual acceptance criteria. Digesting logs cannot certify a pass.

Fresh MCP workers already receive shared concise handoff guidance. Put stable constraints before changing details, avoid duplicate boilerplate and send only deltas on a verified same-task continuation. Never assume a cache hit.

Choose effort by risk within the active runtime. Use deterministic local tools for counts, summaries and repeated checks. For long jobs, wait for completion or a meaningful checkpoint. Capture large logs once outside the change set. Return exit status, counts and relevant errors first. Inspect enough detail to explain failures, never suppress a failing command. For numeric JSONL benchmarks use [metrics.py](scripts/metrics.py) with the same metric, groups and sampling conditions before and after.

At a real handoff or resume, keep a short note with the objective, invariants, current diff, accepted checks, unresolved blockers, next action and run/job IDs. Recheck changes since the note. Reuse accepted evidence where still valid. Avoid replaying history, repeating discovery or creating extra model calls to maintain notes.

## Economy defaults

Use the cheapest route that meets the same acceptance checks. Before a model call use a local search, a small deterministic calculation or a targeted diff if sufficient. Inspect signatures and affected hunks first. Expand context for unresolved contracts and risk. Keep verbose logs locally and read failures plus summaries. Never skip checks to meet an output target.

For implementation packets set a soft generation target including code and tool arguments. Start around 4k output tokens for an isolated change or 8k for a module with tests. For larger work choose a verifiable checkpoint first. Split only at stable interfaces. Before generating large graphics, datasets or fixtures, reuse assets, geometry and helpers or use small procedural generators. Avoid inline base64, giant SVG paths, full-file rewrites and repeated code in chat. Ask workers to edit files directly and return at most 100 words of evidence unless more is necessary. These targets cannot bound hidden reasoning, actual billing or enforce a hard cap. Never truncate the event stream to save tokens.

Check what the copied workspace can execute before assigning tests. Give a narrow command with minimal allowed fixtures. If the runner or dependencies are unavailable, have the worker supply the test and let Root execute it in the real project. No automatic dependency downloads or copying caches. Keep broad builds, browser checks and final regression gates at Root.

## Control worker effort

Default to DeepSeek for substantial, separable implementation and focused tests when feasible. Assign one coherent outcome at a time. Reassess remaining independent slices after each handoff. Keep related work together when splitting would duplicate context. Prefer a small first patch over a broad investigation. Do not increase the number of jobs just to increase delegation.

Include this instruction in implementation packets, adjusted to the actual task: "Read only the necessary interfaces. Save a usable patch early. Run the named focused check. If dependencies are absent, report that gap immediately. After one unsuccessful repair or repeated tool failure, stop and return the current diff summary, checks and blocker. Leave broad builds and system testing to Root." This is a guidance limit, not an enforced token cap.

Root prepares independent checks while workers run. Request short summaries and inspect targeted diffs and failing excerpts first. Avoid polling loops and repeated full logs. Root still runs all required gates. After timeout verify shutdown and ownership before salvaging the patch. Never treat partial usage as a full bill or evidence of success.

## Execute bounded work

For nontrivial work map each requirement to outcome, owner, dependencies, checks and status. Include negative cases and requested constraints. Ask only about missing decisions that materially change the outcome. Explain delegated scopes briefly. Each [work packet](assets/delegation-contract.md) gets one objective, requirement IDs, read/write boundaries, minimal context, interfaces, checks and a short return of outcome, paths, results and blockers. Never share the whole chat by default. Reviews and audits remain read-only.

Start independent work before waiting, within runtime capacity. Keep one writer per path. Replan on scope changes, blockers, ownership conflicts, failing checks or deadline risk. Require observed stop and clean handoff with partial diff review before transferring ownership. A stop request alone is insufficient. Never replay unknown attempts. Prefer one focused correction only when safe, supported and cheaper than local repair. Otherwise preserve accepted work and finish locally where authorized. Report unavailable tools and missing evidence. Never simulate dispatch.

Consult [resource policy](references/model-deadline.md) for deadlines or escalation and only the relevant [pattern](references/patterns.md) if needed. Existing model and effort pins apply. Distinguish configured, requested and observed values. Use a [graph record](assets/graph-record.md) only to track coordination, ownership or handoffs, or on requested audit. Track milestones and replans, including disposition of obsolete work. No mandatory graph, contract file or separate report for L0.

## Local usage snapshots

At the start of an orchestrated coding turn run `python <scripts>/agent_usage.py start`
in the active project. Resolve scripts beside the kit skills directory or in
the active Codex home. Keep the run ID. Skip if local tracking is declined,
unavailable or writes are disallowed. Never delay work or call a model to count tokens.
If the start tool advertises `usage_run_id`, pass the current run ID at admission.
When `usage_linked=true` the report discovers that job automatically. Otherwise
include its ID manually. Never resend a job to repair analytics.
Before handoff run `python <scripts>/agent_usage.py report RUN_ID` with repeated
`--child THREAD_ID` for direct Codex children, `--job JOB_ID` for unlinked MCP jobs or
`--dsh SESSION_ID` for single-turn direct DSH sessions. Include only this task's IDs.
Use [cost.py](scripts/cost.py) RUN_ID instead of the raw report when token estimates are requested. Use --compare BASE_RUN_ID after both turns have settled in the same workspace. Inspect the largest output step before attributing waste to repeated calls. Report partial data explicitly.
Use --brief at major checkpoints only when tracking is requested. Snapshots are cumulative. For multi-turn work link IDs to each originating run first, then use RUN_ID --also OTHER_RUN_ID (repeat as needed) from the same cwd. Never add snapshots of the same turn. For delegated work give a compact usage line per provider and run IDs unless more detail is requested. L0 stays quiet
unless requested. State missing sources, unlinked children and pending final response.
Treat these as turn snapshots. Never sum across providers or infer subscription credits.

## Verification gate

Map every requested requirement to evidence or an explicit unresolved item. Passing unit tests is not evidence for untested UI, service integration, long-running behavior, or deployment. Verify at the boundary actually affected: original reproduction, contract, rendered interaction, or live workflow as appropriate. Record pre-existing failures separately.

For material security, auth, migration, concurrency, or cross-subsystem regression risk, use an independent reviewer when available and useful. Give the reviewer requirements, artifacts and tests; request its own assessment before showing the implementer's confidence or optional Jev scores. For large changes with several distinct review risks, use the optional [bounded review fan-out](references/patterns.md#11-optional-review-fan-out--distinct-read-only-lenses); do not make it the default. A review complements executable checks.

Resolve material findings, verify fixes, then stop expanding checks once the affected acceptance criteria and required project gates pass. A deadline never turns failed or unrun checks into a pass. If completion is infeasible, report exactly what is complete, unverified, and blocked; seek an explicit scope change rather than silently dropping requirements.

## Concise handoff

Default to a short outcome, actual checks and material gaps. Aim below 150 tokens for routine tasks and 350 for complex work unless the user needs detail. Avoid recapping every file, transcript or screenshot. Link evidence once. Keep required disclosures, failures, unresolved risks and requested deliverables even if longer.

## Optional inline visualization

Choose the work first. Small, low-risk tasks stay root-only (L0) by default. Skip UI and its supporting files for L0 and routine L1 unless the user requests a visual. A visual request never changes delegation. Honor text-only and machine-readable output requests.

For explicit visual requests, or when parallel dependencies, a blocked handoff or mixed verification results are easier to inspect visually, read [inline snapshots](references/inline-visualization.md). Use the host's `visualize` skill when available. Otherwise give a concise text summary. Never require a graph file, extra worker, MCP server or plugin installation for presentation.

## Evidence and learning

Use [task contract](assets/task-contract.md) and [run record](assets/run-record.md) when substantial coordination needs durable tracking or the user requests those artifacts; their files are not mandatory for every task. Report outcomes first, then verification and limits; include topology/model details when requested or when they explain a tradeoff.

Read [evaluation protocol](references/evaluation.md) only for requested policy comparisons or benchmarks, and [source ledger](references/evidence.md) when assessing external evidence. Do not run a benchmark merely to apply this skill. Do not claim universal optimality, benchmark parity, or cost savings without comparable measured task outcomes. API dollars, subscription credits, token counts, and elapsed time are separate metrics.

## Optional Jev

Read [Jev boundary](references/jev.md) only when requested or when a working authorized integration exists. Jev advice cannot waive requirements, review, permissions, or runtime constraints. This package does not install a model proxy or silently send source code to a classifier.

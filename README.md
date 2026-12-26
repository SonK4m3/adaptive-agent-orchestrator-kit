# Adaptive Agent Orchestrator for Codex

## Version 2.3.0 — Focused context

The runtime skill guides Codex to [select source excerpts and filter logs locally](skills/adaptive-agent-orchestrator/references/economy.md#focused-reads). Fresh bundled MCP workers receive a stable handoff prefix. Actual caching and token usage depend on the provider and task.

For a full v2.2.1 global install, extract the new ZIP and check `python scripts/manage.py doctor` and local changes first. If the receipt matches and replacing kit components with backups is intended, run `python scripts/manage.py install --replace` and restart Codex. Existing global instructions and MCP configuration stay in place.

## Automatic Codex setup on another machine

Run `python scripts/global_setup.py` from the extracted kit to install both skills, roles, the DeepSeek stdio MCP server and [global instructions](guides/GLOBAL-AGENTS.md) for automatic delegation and per-task usage, including Codex-only tasks. Use --preview first if desired. This enables external inference on authorized inputs and may incur charges. Configure Git, DSH and [headless authentication](https://github.com/deepseek-ai/deepseek-harness/blob/master/packages/bundle/headless/README.md#credentials) separately. Use Python 3.14 for DSH v4 counters. Restart Codex. Estimates exclude the final reply. Run `python scripts/global_setup.py --detach` before `python scripts/manage.py uninstall`. Use the same Python and --target for removal. The low-level manager alone leaves global instructions and MCP settings untouched.

An installable Codex skill kit for software engineering. It chooses the smallest useful L0–L3 work topology, routes suitable bounded coding to DeepSeek Harness through an optional wrapper, adapts when evidence changes the plan, and keeps integration and acceptance with Root.

**Priority:** meet the requirements correctly and completely → meet the deadline → use tokens and money efficiently.

For flexible timing, try `$adaptive-agent-orchestrator Minimize cost, fix quoted CSV imports and add regression tests.` Root handles small tasks locally, delegates suitable bounded work to DeepSeek and verifies each prerequisite before dependent work. [Economy mode](skills/adaptive-agent-orchestrator/references/economy.md) includes an optional offline planner for limited calls, conflicting paths and cost estimates through acceptance.

Diagrams in this repository are reference patterns, not executable workflows. Actual behavior comes from the skill instructions, installed agent definitions, and the subagent tools available in the active Codex runtime.

## Run an accepted DeepSeek attempt after closing Codex

The optional [Windows user service](guides/INSTALLATION.md#optional-windows-independent-worker-service) uses an on-demand scheduled task for stdio MCP. Wait for a task ID and `execution_host=windows-task-scheduler` before closing Codex. Reopen the same project to inspect artifacts and decide whether to continue. Billing may continue until the attempt stops. No unattended review or replay.

## Inline status

Ask `$adaptive-agent-orchestrator Show the workstreams and verification evidence inline.`
The [snapshot policy](skills/adaptive-agent-orchestrator/references/inline-visualization.md) uses the host's optional Visualize capability. It falls back to text and keeps small tasks root-only by default. Use “text only” to opt out. Snapshots reflect observed evidence at response time. They do not monitor jobs in the background.

## What is included

- Two kit skills with separate jobs: `adaptive-agent-orchestrator` only for tasks and `adaptive-orchestrator-setup` only for install/update.
- Eleven Mermaid diagrams, including optional bounded review fan-out for large or materially risky changes.
- Nine optional, namespaced agent definitions, including `ao_deepseek_worker` for a bounded external DSH handoff.
- Conditional DeepSeek-first coding policy with root-direct handling for trivial or unsuitable delegation, model-neutral Codex fallback, exclusive writer handoff, and independent acceptance.
- Two resource profiles: `adaptive` (capacity 4) and `adaptive-max-2-subagents` (capacity 2). Both retain adaptive topology and the existing role/model bindings.
- Task, delegation, and run-record templates; model/deadline guidance; evidence and evaluation references; and a small coding fixture.
- Compact [graph snapshots](skills/adaptive-agent-orchestrator/assets/graph-record.md), structural ownership/handoff checks and an isolated experimental harness. [Current runtime gate and coverage](docs/validation/AGENT-GRAPH-IMPLEMENTATION-2026-10-01.md) remain explicit.
- Interactive Windows, macOS, and Linux setup wrappers backed by a Python 3.11+ standard-library installer.
- Package integrity checks, installation doctor, recoverable replacement/uninstall, and a SHA-256 release checksum.

Use `adaptive-agent-orchestrator` only for tasks and `adaptive-orchestrator-setup` only for installing or updating the kit. Agent role files are optional: the runtime skill remains usable with the default Codex subagent types if the named roles are not installed or unavailable.

## Repository layout

```text
profiles/                 # Resource presets and shared namespaced roles
  adaptive/codex/agents/
  adaptive-max-2-subagents/
skills/                   # Runtime task skill and install/update setup skill
guides/                   # Install, profiles, policy and upstream comparison
scripts/                  # Setup, lifecycle, build, validation and live-run tooling
tests/                    # Tooling and extracted-release lifecycle tests
eval/                     # Scenarios, rubrics, fixtures and external oracles
docs/validation/          # Reviewed behavioral evidence
AGENTS.md
setup.ps1
setup.sh
```

This organization follows the upstream profile/guide/tooling separation. Shared skills and role sources avoid duplicating policy across resource profiles. See [what we preserve and change](guides/UPSTREAM-COMPARISON.md) and [profile selection](guides/PROFILES.md).

## Orchestration patterns

The root assesses complexity separately from workstream independence, risk, uncertainty, context load, deadline, and verification needs. It starts with the smallest useful topology and scales only when there is a concrete reason.

```mermaid
flowchart TD
  A[Task and source of truth] --> B[Acceptance ledger and dependencies]
  B --> C{Useful independent work?}
  C -- No --> D[L0: root only]
  C -- One bounded stream --> E[L1: focused delegation]
  C -- Two independent streams --> F[L2: collaborative]
  C -- Several streams or staged risk --> G[L3: full orchestration as needed]
  D --> H[Integrate and verify]
  E --> H
  F --> H
  G --> H
  H --> I{Requirements evidenced?}
  I -- Yes --> J[Deliver results and limits]
  I -- No --> K[Repair, adapt, or report blocker]
  K --> B
```

| Level | Typical organization | Use when |
| --- | --- | --- |
| L0 — Root only | Root analyzes, implements, and verifies | Work is localized or tightly coupled; delegation adds overhead without useful independent output. |
| L1 — Focused | Root plus one relevant agent | One bounded investigation, implementation, or verification stream can proceed independently. |
| L2 — Collaborative | Root plus up to two independent agents | Work has separate outputs and safe ownership; agree shared interfaces first. |
| L3 — Staged | Root coordinates only the necessary specialists | Multiple workstreams, material risk, or independent testing/review justify staged orchestration. No fixed role count is required. |

The skill also includes separate diagrams for common cases, such as tracing competing bug hypotheses with one fix owner, preserving a verification window under a deadline, or adapting after a scope change. See [`skills/adaptive-agent-orchestrator/references/patterns.md`](skills/adaptive-agent-orchestrator/references/patterns.md).

## Install

**Claude Code:** the same kit installs into `~/.claude` with `python scripts/setup.py --runtime claude`. See the [Claude Code guide](guides/CLAUDE-CODE.md). The Codex instructions below remain the default.

### AI-guided project-local setup

For all projects, ask `$adaptive-orchestrator-setup Install user-wide and register DeepSeek Async MCP globally. Preview first.` See [global setup](guides/INSTALLATION.md#global-async-mcp).

Install the setup skill from this repository's published revision using the Skills CLI:

```sh
npx skills add https://github.com/SonK4m3/adaptive-agent-orchestrator-kit --skill adaptive-orchestrator-setup
```

Alternatively, give Codex the complete [setup SKILL.md](skills/adaptive-orchestrator-setup/SKILL.md). Ask:

```text
$adaptive-orchestrator-setup Prepare this existing repository for adaptive orchestration.
Preview changes first. Keep setup project-local, preserve my instructions and root settings,
use the two-subagent capacity profile, and leave JEV off.
```

The skill inspects configuration and conflicts before writes, then waits for approval of
the preview. It installs the `adaptive-agent-orchestrator` runtime skill under project
`.agents/skills/`, optional roles under `.codex/agents/`, and appends portable runtime
routing to `AGENTS.md`. The setup skill is not installed recursively. Applying the
profile cap to project `.codex/config.toml` is an explicit reviewed merge. Project-local mode preserves
global settings. JEV is not required for any orchestration level. New-session runtime
loading still needs verification. The Skills CLI command requires this addition to be
published; it is not a claim that a remote install was tested.

For teammates who need to install and authenticate DSH before using the external
worker, follow the [DeepSeek Harness + Codex onboarding guide](guides/DEEPSEEK-CODEX-ONBOARDING.md).

### Existing Codex-home installer

Download and extract a release ZIP, or clone the kit repository after it has been published. Run setup from the extracted repository directory. Python 3.11 or newer is required; there are no third-party Python dependencies.

### Windows PowerShell

```powershell
.\setup.ps1
```

If script policy blocks the wrapper, invoke it through PowerShell explicitly:

```powershell
powershell -ExecutionPolicy Bypass -File .\setup.ps1
```

PowerShell 7 works as well:

```powershell
pwsh -File .\setup.ps1
```

### macOS and Linux

```sh
sh ./setup.sh
```

Alternatively, run the cross-platform Python setup directly:

```sh
python3 scripts/setup.py
```

### Setup prompts

The installer asks for a resource profile, optional roles, an optional named runtime preset, the Codex home, and a project directory for skill routing. It installs both kit skills by default; use `manage.py install --skill adaptive-agent-orchestrator` for the runtime skill only. Named preset installation defaults to No. Press Enter at the Codex-home prompt to use `$CODEX_HOME`, if set, or `~/.codex` otherwise. At the separate project prompt, Enter skips registration. The installer validates the package, checks for conflicts, and runs an offline integrity check after installation.

On a different existing component, setup asks before replacing it. Replacement creates a recoverable backup. The installer does not edit base `config.toml`, another skill/agent, or project configuration. If a project is selected, setup appends a clearly marked routing block to its `AGENTS.md`, preserving existing content; identical reruns do nothing and changed blocks are never overwritten. An optional named preset is installed as a separate file and only activated in a new CLI session via `codex -p NAME`.

To install non-interactively, for example:

```sh
python3 scripts/manage.py install --parts all
python3 scripts/manage.py doctor
python3 scripts/register_project.py --project /path/to/project
```

`manage.py install` defaults to both kit skills (`adaptive-agent-orchestrator` and `adaptive-orchestrator-setup`); pass `--skill adaptive-agent-orchestrator` to install only the runtime skill. `register_project.py` routes only `adaptive-agent-orchestrator` and never routes the setup skill. Useful options include `--parts skills` and `--target PATH`. See [`guides/INSTALLATION.md`](guides/INSTALLATION.md) for details.

To opt into the lower-capacity preset:

```sh
python3 scripts/manage.py install --profile adaptive-max-2-subagents --with-profile-config
codex -p adaptive-max-2-subagents
```

Profile capacity is an upper limit; a bounded task can still use zero agents. Root model and approvals remain your settings. Named roles retain their configured model/effort. Model availability and actual serving must be checked in your runtime.

## Installed files

By default, the kit installs into the Codex home, not into a target project:

```text
<CODEX_HOME>/
├── skills/
│   ├── adaptive-agent-orchestrator/
│   └── adaptive-orchestrator-setup/
├── agents/
│   ├── ao_explorer.toml
│   ├── ao_researcher.toml
│   ├── ao_worker.toml
│   ├── ao_worker_complex.toml
│   ├── ao_worker_critical.toml
│   ├── ao_tester.toml
│   ├── ao_reviewer.toml
│   ├── ao_design_advisor.toml
│   └── ao_deepseek_worker.toml
├── scripts/
│   ├── deepseek_jobs.py
│   ├── deepseek_mcp.py
│   ├── deepseek_mcp_http.py
│   ├── deepseek_worker.py
│   └── process_guard.py
├── mcp_apps/
│   └── deepseek_dashboard.html
└── .adaptive-agent-orchestrator/
    └── install.json
```

`<CODEX_HOME>` is `$CODEX_HOME` when configured, otherwise `~/.codex`. `--target PATH` overrides it. The receipt tracks only components managed by this installer; unrelated files and Codex settings are left alone. The optional `ao_deepseek_worker` role can use the synchronous CLI wrapper or, when explicitly configured, the async MCP bridge. Accepted MCP jobs run under per-attempt supervisors. Reconnect after a client disconnect or MCP restart with the same workspace and job root. Closing the client does not cancel work or stop billing. The bridge returns a durable task ID and a reviewable patch from an isolated job workspace; it never applies changes to the source checkout. Select `--parts roles` (or all) to install the role and helper scripts. DeepSeek sees the task and selected repository inputs, so do not delegate secrets. DSH permission enforcement remains unverified, and the isolated workspace is not an OS sandbox. The optional Streamable HTTP pilot adds a shared job manager and MCP Apps dashboard for clients connected to the same local server; it has no authentication and must not be exposed remotely. See [installation details](guides/INSTALLATION.md#optional-asynchronous-deepseek-mcp-bridge) and the [team onboarding guide](guides/DEEPSEEK-CODEX-ONBOARDING.md).

## Use the skill

After installation, start a new Codex session so it can discover the installed skills and agent definitions. Use `adaptive-orchestrator-setup` only for installation and updates. In a coding request, invoke the runtime skill explicitly:

```text
$adaptive-agent-orchestrator

Implement the invoice export endpoint. First map the existing route and acceptance criteria.
Choose the smallest useful subagent topology, keep file ownership clear, implement the change,
and run the relevant tests. Report any requirement that remains unverified.
```

Include the real deadline, budget limit, target behavior, and acceptance criteria when they matter. The orchestrator must not invent them. It keeps architecture and integration ownership at the root, and can add, reuse, or stop workstreams as the task evolves.

## Agent roles and model settings

The bundled roles have namespaced IDs to reduce collisions with existing agents. Their model and reasoning-effort fields are initial configuration choices, not benchmark results or guarantees of availability, speed, or quality. The named role definitions pin their configured model/effort; a conflicting spawn override must not be assumed to take precedence.

| Agent | Intended work | Default boundary |
| --- | --- | --- |
| `ao_explorer` | Locate files and trace a bounded code path | Read-only investigation |
| `ao_researcher` | Check current API, version, or primary-source facts | Read-only research |
| `ao_worker` | Implement a clear, bounded change | Assigned files only |
| `ao_worker_complex` | Implement multi-step or cross-file work | Agreed interfaces and exclusive ownership |
| `ao_worker_critical` | Handle a difficult critical-path fix | Explicit scope; no speed guarantee |
| `ao_tester` | Reproduce behavior and gather test evidence | Test artifacts only unless given a specific assignment |
| `ao_reviewer` | Independently inspect a material change | Read-only review |
| `ao_design_advisor` | Analyze a bounded architecture trade-off | Read-only advice; root makes the decision |
| `ao_deepseek_worker` | Delegate one task through DeepSeek Harness | Optional async MCP task IDs and isolated patches, with synchronous CLI fallback; root verifies evidence |

The configured models can be inspected in [`profiles/adaptive/codex/agents/`](profiles/adaptive/codex/agents/). Confirm model and subagent availability in the actual Codex account/runtime. Activating an optional resource preset requests its concurrency cap in a new session; it does not change the current session, root model, permissions, or billing limits. No measured token or latency savings are claimed.

## Verify and test

For topology and delegation reliability, use [the scenario rubric](eval/scenarios/orchestration.md). Run `python scripts/run_orchestration.py --model MODEL --effort EFFORT` to capture four real CLI runs with a 600-second cap per run. The runner uses local scratch workspaces and unrestricted shell execution with no interactive approvals; run only where that execution is authorized. Raw evidence goes to ignored `dist/`. Scope and behavioral checks are automated; contracts, actual dispatch, adaptation and claim accuracy require trace review. One run per scenario is initial evidence, not a reliability estimate.

Check the package structure and run the installer tests:

```sh
python3 scripts/validate_package.py
python3 -m unittest discover -s tests -v
```

To exercise the coding fixture, copy `eval/fixtures/independent` into a scratch project, ask Codex to implement its `TASK.md` using the skill, set `ORCHESTRATOR_FIXTURE` to that copy, and run:

```sh
node --test eval/oracles/independent.test.mjs
```

The installer `doctor` checks package and installed-file integrity offline. It cannot prove that a running Codex session discovered the skills, selected a particular role, or executed a configured model. Restart Codex and verify those runtime behaviors separately.

## Update, uninstall, and restore

Setup checks GitHub's latest stable release before local installation. A newer version
is shown with its release-notes link; downloading and running its installer each require
confirmation (default No). Automatic check failures warn and continue local setup.
Use `sh ./setup.sh --offline` or `.\setup.ps1 -Offline` to skip the check.

Explicit check/update commands:

```sh
sh ./update.sh --check
sh ./update.sh
# Equivalent Python CLI, also usable by Codex:
python scripts/update.py --check --json
python scripts/update.py --stage-dir /existing/temp-parent/new-source
```

```powershell
.\update.ps1 -CheckOnly
.\update.ps1
```

Checks compare the **setup source VERSION**, not project installation receipts.
Explicit check/update failures return nonzero. `--stage-dir` downloads validated source
for AI review without running it; the setup skill then previews a project-local update.
The default script handoff retains the existing Codex-home installer and its target,
profile and replacement prompts. Neither mode changes global configuration or installs
a background service. See [update safety and release requirements](guides/UPDATES.md).

To update, run setup again from a newer release. If a different kit component exists, confirm replacement when prompted; the previous content is backed up under `<CODEX_HOME>/.adaptive-agent-orchestrator-backups/`. An older installed `astra-orchestrator` alias is left untouched and is no longer used for new tasks; manually review any legacy `AGENTS.md` skill-routing block that references it.

Uninstall only receipt-managed components and preserve a backup:

```sh
python3 scripts/manage.py uninstall
```

Restore using the backup ID printed by the command:

```sh
python3 scripts/manage.py restore BACKUP_ID
```

Uninstall refuses to remove modified managed files unless `--force` is explicitly passed; it still backs them up first. Do not remove the backup directory if you may need recovery.

## Jev and external routing

Jev-assisted routing is documented as an optional architecture pattern only. This kit does not install or run Jev, send repository source to an external classifier, or use a diagram as an execution engine. Only connect a router with explicit authorization and a working integration; Codex remains responsible for requirements, delegation, permissions, and final verification.

## Repository guides

For team measurement before/during/after tasks, the standalone `task-retro-survey` skill is available in the source checkout at `.agents/skills/task-retro-survey/`. It stores ignored local run records and proposes evidence-backed environment improvements. Copy it separately for teammates; it is independent of the orchestrator installer. See [survey usage and sharing](guides/TASK-RETRO-SURVEY.md).

- [Vietnamese README](README.vi.md)
- [Installation details](guides/INSTALLATION.md)
- [Claude Code runtime](guides/CLAUDE-CODE.md)
- [Patterns and diagrams](skills/adaptive-agent-orchestrator/references/patterns.md)
- [Roles and assignment boundaries](skills/adaptive-agent-orchestrator/references/roles.md)
- [Model and deadline policy](skills/adaptive-agent-orchestrator/references/model-deadline.md)
- [Optional JEV workflow advisory and explicit live smoke](guides/JEV-ADVISORY.md)
- [Validation results and limitations](VALIDATION.md)
- [Scenario checklist](eval/scenarios/catalog.md)
- [Attribution](ATTRIBUTION.md)
- [Release process](guides/RELEASING.md)

## License

The kit is MIT-licensed. Bundled role definitions adapted from `donvito/codex-astra-luna-orchestrator` retain the upstream Apache-2.0 attribution and notices; see [`ATTRIBUTION.md`](ATTRIBUTION.md) and [`UPSTREAM-LICENSE.txt`](UPSTREAM-LICENSE.txt).

[Per-agent token usage](guides/AGENT-USAGE.md)

# Economy mode

Use this when the user asks to minimize spend with flexible timing. First keep only routes that meet acceptance, permissions, deadlines and hard budgets. Compare remaining cost through a verified result. A cheap first pass can lose its advantage after integration or a second investigation. Prefer direct Root work when local tools can finish the job. Reuse a worker for related context. Spend extra on independent verification where failure would matter.

## Optional offline planner

For competing packets, use [route.py](../scripts/route.py) with Python 3.11+ from this skill. Pipe one UTF-8 JSON object to stdin. The script has no provider, filesystem inspection, model call or persistent state. It recommends work for the next batch. It cannot verify permissions, start workers, enforce spending or certify acceptance.

```json
{
  "calls": 1,
  "accepted": ["contract"],
  "items": [
    {"id": "parser", "kind": "bounded", "after": ["contract"],
     "reads": ["spec.md"], "writes": ["parser.py", "test_parser.py"],
     "authorized": true, "feasible": true, "useful": true,
     "estimate": {"local": 90, "worker": 20, "overhead": 30}},
    {"id": "docs", "kind": "tiny", "writes": ["README.md"]},
    {"id": "integration", "kind": "coupled", "after": ["parser"], "high_risk": true}
  ]
}
```

Here DeepSeek gets the parser. Root handles docs. Integration waits until Root accepts the parser. The example uses fictional cost units. For the next batch remove completed items and list their IDs in `accepted` only after reviewing changes and executing checks. Keep failed prerequisites pending. Never treat a worker's completion event as acceptance.

- Use `tiny`, `coupled` or `design` for Root work. Use `bounded` only for clear, testable work. Set all three gates explicitly for delegation. `authorized` covers external sharing and requested scope. `feasible` covers worker availability, permissions, budget and safe ownership. `useful` means there is an independent benefit after coordination. Missing gates keep work local. A Root result still requires local authority and capacity.
- Use concrete repository-relative paths, including all known reads and writes. A missing or empty write list requests read-only. Set `lean_safe` only for fresh, single-attempt read-only tasks without skill requirements. Use `high_risk` for material risk requiring independent review. Review-only tasks stay read-only.
- Include sequencing, shared state, generated files and aliases via `after`. The planner detects lexical conflicts including parents and case variants. Check physical paths, runtime limits and existing writers separately. Never schedule dependent work against a pending or unreviewed result.
- `calls` is the remaining number of new DeepSeek attempts allowed **in this batch** (default one). Include prior attempts and reserve any recovery capacity when choosing it. No automatic retries. When capacity runs out, Root can finish eligible work locally or defer it for a later batch. Recheck real limits before dispatch.
- Optionally provide estimates in one comparable unit as nonnegative integers. Include local verification in `local`, the worker's full estimated input and output in `worker`, and remaining handoff, integration, verification and expected repair cost in `overhead`. Omit the entire estimate when unknown. Never combine tokens from different providers, infer subscription credits or invent prices. Only positive estimated savings outrank unpriced work. The planner uses descending estimated savings then input order, a greedy choice with no global optimality guarantee.

## Resolve failures without multiplying calls

On a failed check, retain the useful diff and isolate the smallest failed criterion. Compare the remaining local fix with a focused correction including its new review. Follow the [recovery rules](deepseek-first.md) before any retry or handoff. No extra attempt for missing credentials, incompatible permissions, exhausted budget or a repeated failure without new evidence. Never reset an attempt limit by creating another job. Check every required gate again after integration.

## Focused reads

Run these examples from the workspace, replacing HELPER with the installed skill's scripts/context.py path.

```sh
python HELPER source src/api.py --symbol Client.fetch
python HELPER source src/api.py --symbol Client.fetch --seen VIEW_ID
python HELPER source src/view.ts --lines 90:140
python HELPER log build.log --exit-code 1 --limit 12
```

The source view includes line numbers, Python decorators, selected imports, simple module assignments and locations of referenced module definitions. This is a syntactic preview. Check callers, inherited methods, dynamic dependencies and surrounding control flow separately. Use UTF-8 files up to 4 MiB. A truncated view returns 2 with the first missing line. Expand with --lines, --limit or --chars. Reuse only a complete view still available in this task. Its ID includes the path, full file bytes, scope and limits. No source is stored by the helper.

Save tool output locally only where authorized. Pass the actual command exit code captured before any other command. The helper reports it and returns the same code for 0–255, otherwise 1. It scans up to 8192 characters per line of UTF-8 or BOM-marked UTF-16, returns up to 300 characters per excerpt and a maximum of 1000 excerpts. Omitted counts refer to matched diagnostics and summaries. If the digest lacks a cause or hides important detail, open the original log around the numbered lines. Inspect for sensitive data before sharing. Filtering does not redact secrets.

The shared guidance for a fresh bundled MCP worker is independent of timestamps, job identifiers and task content. Direct worker callers may opt in with --compact-handoff. Resumes keep the existing session. Check provider usage counters for actual cache hits.

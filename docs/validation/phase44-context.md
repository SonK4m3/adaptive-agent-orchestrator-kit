# DSH context pilot, Windows, 2026-12-17

Two earlier isolated CSV jobs each received 177 skill catalog entries (53,043
characters), 24 tool definitions and 9,167 instruction characters. Their first
inputs were 21,994 and 22,005 tokens. On the next call for A, 22,016 tokens
were cache reads and 171 were new input. Count assistant/message usage once.

In a direct wrapper pair with identical 123-character task, working directory,
24 tools and 11,467 instruction characters, disabling skill-filesystem and
upstream-skills changed catalog size from 178 to 1 and first input from
22,493 to 10,615. Both returned count 6 and sum 36. This estimates the
marginal effect of the overlay, not the exact tokens of each section.

## Isolated MCP pilot

Use a single CSV row 12,7,12,-3,0,8. Require JSON with count 6, sum 36,
unique [-3,0,7,8,12] and median 7.5. Root computed the oracle locally with
Python. No separate Codex-only model turn was metered. Run one default
worker, one lean worker with the same prompt, then two parallel lean
workers dividing the keys. All four read-only jobs used deepseek-flash
and passed. The report found all jobs via usage_run_id without --job.

| Mode | First input | Steps | Cache reads | Uncached | Output | Total | Wall seconds |
|---|---:|---:|---:|---:|---:|---:|---:|
| Default | 22,007 | 2 | 28,160 | 16,103 | 306 | 44,569 | 7.86 |
| Lean | 10,182 | 3 | 30,080 | 959 | 350 | 31,389 | 16.87 |
| Two lean | 10,178 + 10,177 | 3 + 3 | 52,864 | 8,904 | 422 | 62,190 | 27.91 |

Default and single lean had identical instruction, system, runtime and task
character counts and 24 tools. Catalog changed from 177 to 1. First input
fell 53.7%. Cache warmth, request latency and step counts varied. One sample
per mode cannot establish typical latency, cost savings or code quality.
For this deterministic task prefer a local calculation.

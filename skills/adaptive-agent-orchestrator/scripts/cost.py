"""Local view of one or more Codex turns. Never dispatches models or reads credentials."""
import argparse
from decimal import Decimal
import json
import os
from pathlib import Path
import subprocess
import sys

# USD per million tokens, public API list prices checked 2026-12-25.
# https://api-docs.deepseek.com/quick_start/pricing/
RATES = {
    "deepseek-flash": ("0.003", "0.15", "0.60"),
    "deepseek-v4-pro": ("0.022", "0.66", "1.98"),
}
DSH_ROLES = {"direct-dsh", "deepseek"}


def estimate(row):
    rates = RATES.get(row.get("model"))
    values = [row.get(k) for k in ("cached", "uncached", "output")]
    if not rates or row.get("source") != "dsh-v4":
        return None
    if any(type(n) is not int or n < 0 for n in values):
        return None
    if sum(values[:2]) != row.get("input") or sum(values) != row.get("total"):
        return None
    low = sum(Decimal(rate) * n for rate, n in zip(rates, values)) / 1_000_000
    return low, low * 2


def show(report):
    print("Run", report["run"])
    print("Agent | Model | Input | Cached | Uncached | Output | DeepSeek USD (low..high)")
    subtotal = Decimal(0)
    seen = set()
    measured = missing = 0
    for row in report["rows"]:
        is_dsh = row.get("role") in DSH_ROLES or row.get("source") == "dsh-v4"
        agent = row["role"] + "/" + row["agent"].removeprefix("session-")[:8]
        cost = "-"
        if is_dsh:
            key = (row["agent"], row.get("attempt"))
            if key in seen:
                raise SystemExit("Duplicate DeepSeek attempt. Check the source report.")
            seen.add(key)
            agent += "#" + str(row.get("attempt", 1))
            if row.get("partial"):
                agent += " (PARTIAL)"
            steps = [s for s in row.get("steps", []) if type(s.get("output")) is int]
            if steps:
                peak = max(steps, key=lambda s: s["output"])
                agent += f" [{len(steps)} steps, max #{peak.get('step')}={peak['output']}]"
            pair = estimate(row)
            if pair is None:
                missing += 1
                cost = "unknown"
            else:
                measured += 1
                subtotal += pair[0]
                cost = f"{pair[0]:.9f}..{pair[1]:.9f}"
        cells = [row.get(k) for k in ("model", "input", "cached", "uncached", "output")]
        print(" | ".join([agent, *("?" if x is None else str(x) for x in cells), cost]))
    if any(r.get("partial") for r in report["rows"]):
        print("INCOMPLETE: interrupted turns include observed steps only. Final charges unknown.")
    if measured:
        print(f"Measured DeepSeek token subtotal only: USD {subtotal:.9f}..{subtotal*2:.9f}")
    if missing:
        print(f"INCOMPLETE: {missing} unpriced DeepSeek row(s).")
    if not seen:
        print("No DeepSeek rows linked. Check delegation and job IDs.")
    print("List rates 2026-12-25. Excludes Codex, unlinked usage, other fees and discounts.")
    print("Input includes cache. Output includes reasoning. Estimates are not an invoice.")


def compare(previous, current):
    print("Observed token change by provider. Different scopes are not a savings test.")
    for dsh, name in ((False, "Codex"), (True, "DeepSeek")):
        groups = [[r for r in report["rows"]
                   if (r.get("role") in DSH_ROLES or r.get("source") == "dsh-v4") == dsh]
                  for report in (previous, current)]
        if not all(groups) or any(r.get("partial") or r.get("source") !=
                                  ("dsh-v4" if dsh else "codex-response")
                                  for group in groups for r in group):
            print(name, "comparison unavailable (missing or partial rows)")
            continue
        for key in ("cached", "uncached", "output"):
            if any(type(r.get(key)) is not int for group in groups for r in group):
                print(name, key, "unknown")
                continue
            a, b = (sum(r[key] for r in group) for group in groups)
            change = f"{100*(b-a)/a:+.1f}%" if a else "no positive baseline"
            print(f"{name} {key}: {a} -> {b} ({change})")


def combine(reports):
    """Combine distinct turns from the same project. Never sum overlapping workers."""
    seen = set()
    combined = {"rows": [], "jobs": [], "sessions": [], "children": []}
    for report in reports:
        if report["turn"] in seen:
            raise SystemExit("Repeated turn. Use only the latest snapshot.")
        seen.add(report["turn"])
        for field in ("jobs", "sessions", "children"):
            ids = report.get(field, [])
            if set(ids).intersection(combined[field]):
                raise SystemExit(f"Overlapping {field}. Inspect individual reports instead.")
            combined[field].extend(ids)
        combined["rows"].extend(report["rows"])
    combined["run"] = " + ".join(r["run"] for r in reports)
    return combined


def summary(report):
    for external, name in ((False, "Codex"), (True, "DeepSeek")):
        rows = [r for r in report["rows"] if
                (r.get("role") in DSH_ROLES or r.get("source") == "dsh-v4") == external]
        if not rows:
            print(name, "no linked rows")
            continue
        partial = any(r.get("partial") or r.get("total") is None for r in rows)
        values = []
        for key in ("cached", "uncached", "output", "responses"):
            value = sum(r[key] for r in rows) if all(type(r.get(key)) is int for r in rows) else "?"
            values.append(f"{key}={value}")
        print(name, "PARTIAL" if partial else "observed", *values)
        if external:
            costs = [estimate(r) for r in rows]
            if all(costs):
                low = sum(pair[0] for pair in costs)
                print(f"Observed DeepSeek tokens only, USD estimate {low:.9f}..{low*2:.9f} (2026-12-25 rates)")
            else:
                print("DeepSeek price incomplete")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", help="Run ID from agent_usage.py start, or demo")
    for option in ("job", "child", "dsh"):
        parser.add_argument("--" + option, action="append", default=[])
    parser.add_argument("--compare", metavar="BASE_RUN_ID")
    parser.add_argument("--also", action="append", default=[], metavar="RUN_ID",
                        help="Include another already linked turn in this project")
    parser.add_argument("--brief", action="store_true", help="Only show provider totals and comparison")
    args = parser.parse_args()
    if args.compare in [args.run, *args.also]:
        parser.error("The baseline must be separate from the candidate runs.")
    if args.run == "demo":
        print("DEMO: two example Flash rows. No live lookup.")
        show(dict(run="demo", rows=[
            dict(role="deepseek", agent=f"example{i}", source="dsh-v4",
                 model="deepseek-flash", input=c+u, cached=c, uncached=u,
                 output=o, total=c+u+o)
            for i, (c,u,o) in enumerate([(99840,5457,3315),(12928,1091,283)], 1)
        ]))
        return
    home = Path(os.getenv("CODEX_HOME", Path.home()/".codex"))
    helper = home/"scripts"/"agent_usage.py"
    if not helper.is_file():
        parser.error("Global agent_usage.py missing. Check CODEX_HOME.")
    cmd = [sys.executable, str(helper), "report", args.run, "--json"]
    for option in ("job", "child", "dsh"):
        for value in getattr(args, option):
            cmd.extend(["--" + option, value])
    proc = subprocess.run(cmd, stdout=subprocess.PIPE)
    if proc.returncode:
        parser.error("Use the original working directory, Codex home and run ID.")
    reports = [json.loads(proc.stdout)]
    for run in args.also:
        extra = subprocess.run([sys.executable, str(helper), "report", run, "--json"],
                               stdout=subprocess.PIPE)
        if extra.returncode:
            parser.error("Additional run unavailable in this project.")
        reports.append(json.loads(extra.stdout))
    current = combine(reports)
    if not args.brief:
        show(current)
    summary(current)
    if args.compare:
        if args.compare == args.run:
            parser.error("Choose two distinct turns.")
        # Never attach the candidate's children or jobs to the baseline.
        old = subprocess.run([sys.executable, str(helper), "report", args.compare, "--json"],
                             stdout=subprocess.PIPE)
        if old.returncode:
            parser.error("Baseline unavailable in this project.")
        previous = json.loads(old.stdout)
        for key in ("jobs", "sessions", "children"):
            if set(previous.get(key, [])) & set(current.get(key, [])):
                parser.error("Overlapping DeepSeek work. Compare independent runs.")
        compare(previous, current)


if __name__ == "__main__":
    main()

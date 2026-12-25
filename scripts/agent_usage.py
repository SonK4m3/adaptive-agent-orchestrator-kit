"""Local, read-only source adapters and per-turn usage snapshots."""
import argparse
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import time
import uuid

FIELDS = ("input", "cached", "output", "reasoning", "total")


def label(value):
    return value if isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9_:/.-]{1,160}", value) else None


def number(value):
    return value if type(value) is int and 0 <= value < 2**53 else None


def counters(raw, dsh=False):
    keys = (("inputTokens", "cacheReadTokens", "outputTokens", "reasoningTokens", "totalTokens")
            if dsh else ("input_tokens", "cached_input_tokens", "output_tokens",
                         "reasoning_output_tokens", "total_tokens"))
    i, c, o, r, t = (number(raw.get(k)) for k in keys)
    if any(raw.get(k) is not None and number(raw[k]) is None for k in keys):
        raise ValueError("invalid counter")
    if None in (i, o, t):
        raise ValueError("missing counters")
    if dsh:
        w = number(raw.get("cacheWriteTokens"))
        if c is None or w is None:
            raise ValueError("missing cache counters")
        i += c + w
    if i + o != t or (c is not None and c > i) or (r is not None and r > o):
        raise ValueError("inconsistent counters")
    return dict(zip(FIELDS, (i, c, o, r, t)))


def aggregate(events):
    if not events:
        raise ValueError("no measured responses")
    return {k: sum(e[k] for e in events) if all(e[k] is not None for e in events)
            else None for k in FIELDS}


def dsh_events(lines, sid, cwd, start, end, *, allow_partial=False):
    header = json.loads(next(lines))
    if (header["type"] != "session" or header["version"] != 4 or header["id"] != sid
            or Path(header["cwd"]).resolve() != cwd.resolve()):
        raise ValueError("session mismatch")
    active = finished = False
    turn = model = None
    events = {}
    models = set()
    skills = tools = None
    prompt_chars = {}
    steps = []
    for line in lines:
        event = json.loads(line)
        kind, data = event["type"], event["data"]
        if kind == "request/header":
            tools = len(data["header"].get("tools", []))
            model = label(data["header"]["config"].get("model"))
        if not start <= event["time"] <= end:
            continue
        if kind == "turn/start":
            if active or finished:
                raise ValueError("ambiguous attempt")
            active, turn = True, data["turn"]
        elif active and not events and kind in ("user/message", "system/message"):
            message = data.get("message", data)
            source = message.get("source", {})
            name = source.get("kind")
            if name in ("user", "system-prompt", "agent-instructions", "runtime-context", "skill-catalog"):
                content = message.get("content", [])
                size = len(content) if isinstance(content, str) else sum(
                    len(part.get("text", "")) for part in content if isinstance(part, dict))
                prompt_chars[name] = prompt_chars.get(name, 0) + size
                if name == "skill-catalog" and isinstance(source.get("entries"), list):
                    skills = len(source["entries"])
        elif kind == "assistant/message":
            if not active or data["turn"] != turn or data["step"] in events:
                raise ValueError("unscoped or duplicate step")
            events[data["step"]] = counters(data["usage"], True)
            row = events[data["step"]]
            steps.append(dict(step=data["step"], input=row["input"], cached=row["cached"],
                              uncached=row["input"] - row["cached"], output=row["output"]))
            models.add(model)
        elif kind == "turn/end":
            if not active or data["turn"] != turn:
                raise ValueError("unscoped turn end")
            active, finished = False, True
    # Only an explicitly interrupted attempt can lack its end marker.
    if not finished and not (allow_partial and active):
        raise ValueError("incomplete turn")
    if set(events) != set(range(1, len(events) + 1)):
        raise ValueError("incomplete turn")
    if not events:
        raise ValueError("no measured steps")
    return dict(aggregate(events.values()), model=next(iter(models)) if len(models) == 1 else None,
                responses=len(events), turn=turn, source="dsh-v4", partial=not finished, first_input=events[1]["input"],
                skills=skills, tools=tools, prompt_chars=prompt_chars, steps=steps)


def bounded_lines(stream):
    remaining = 128 << 20
    while remaining:
        line = stream.readline(min(remaining, 8 << 20))
        if not line:
            return
        if not line.endswith(b"\n"):
            raise ValueError("incomplete or oversized record")
        remaining -= len(line)
        yield line
    raise ValueError("oversized session")


def dsh_usage(sid, cwd, start, end, *, allow_partial=False):
    try:
        from compression import zstd
        if not isinstance(sid, str) or not re.fullmatch(r"session-[a-f0-9-]{36}", sid):
            return None
        root = Path.home() / ".dsh/sessions"
        path, = root.glob(f"*/{sid}/session.v4.jsonl.zstd")
        if path.resolve() != path.absolute():
            return None
        with zstd.open(path) as stream:
            return dsh_events(bounded_lines(stream), sid, cwd, start, end, allow_partial=allow_partial)
    except Exception:
        # Optional telemetry must never change worker success or expose raw logs.
        return None


def rollout(home, thread):
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,100}", thread):
        raise ValueError("invalid thread")
    path, = (home / "sessions").glob(f"*/*/*/*-{thread}.jsonl")
    if path.resolve() != path.absolute():
        raise ValueError("redirected rollout")
    with path.open("rb") as stream:
        for line in stream:
            if not line.endswith(b"\n"):
                break
            if any(k in line[:180] for k in (b'session_meta', b'turn_context', b'token_usage_record')):
                event = json.loads(line)
                yield event["type"], event["payload"]


def codex(home, thread, cwd, turn=None, parent=None):
    starting = turn is None
    role = None
    efforts = {}
    meta = False
    seen = {}
    groups = {}
    for kind, p in rollout(home, thread):
        if kind == "session_meta":
            if meta or p["id"] != thread or Path(p["cwd"]).resolve() != cwd:
                raise ValueError("wrong project")
            meta = True
            source = p.get("source")
            spawn = source.get("subagent", {}).get("thread_spawn", {}) if isinstance(source, dict) else {}
            if parent and (p.get("parent_thread_id") or spawn.get("parent_thread_id")) != parent:
                raise ValueError("wrong parent")
            role = label(spawn.get("agent_role") or spawn.get("agent_nickname"))
        elif kind == "turn_context":
            if starting:
                turn = p["turn_id"]
            efforts[p["turn_id"]] = label(p.get("effort") or p.get("model_reasoning_effort"))
        elif kind == "token_usage_record" and not starting:
            if p.get("root_turn_id" if parent else "turn_id") != turn:
                continue
            rid = label(p.get("response_id"))
            if not rid or p["thread_id"] != thread:
                raise ValueError("missing response identity")
            row = counters(p["usage"])
            local_turn = label(p.get("turn_id"))
            if not local_turn:
                raise ValueError("missing turn identity")
            key = (label(p.get("model")), efforts.get(local_turn), local_turn)
            if rid in seen:
                if seen[rid] != (key, row):
                    raise ValueError("conflicting replay")
                continue
            seen[rid] = key, row
            groups.setdefault(key, []).append(row)
    if not meta or not turn:
        raise ValueError("missing turn metadata")
    if starting:
        return turn
    return [dict(aggregate(rows), model=model, effort=eff, turn=local_turn, role=role or ("child" if parent else "root"),
                 agent=thread, responses=len(rows), source="codex-response")
            for (model, eff, local_turn), rows in groups.items()]


def jobs(home, job, cwd):
    base = home / "deepseek-worker/jobs"
    if not base.is_dir() or base.resolve() != base:
        raise ValueError("no local jobs")
    from deepseek_jobs import JobStore
    record = JobStore(base).get(job)
    if Path(record["source_workspace"]).resolve() != cwd:
        raise ValueError("wrong workspace")
    rows = []
    for i in range(1, record["attempt"] + 1):
        path = base / job / "artifacts" / f"attempt-{i}" / "result.json"
        row = dict(agent=job, attempt=i, role="deepseek", total=None)
        if path.is_file() and path.resolve() == path and path.stat().st_size < 4 << 20:
            report = json.loads(path.read_bytes())
            usage = report.get("usage")
            if usage and usage.get("source") == "dsh-v4" and report.get("attempt", i) == i:
                row.update({k: number(usage.get(k)) for k in (*FIELDS, "responses", "turn")})
                row.update(model=label(usage.get("model")), source="dsh-v4", partial=usage.get("partial") is True,
                           context_mode=label(report.get("context_mode")))
                for key in ("first_input", "skills", "tools"):
                    row[key] = number(usage.get(key))
                row["steps"] = [{k: number(step.get(k)) for k in
                                 ("step", "input", "cached", "uncached", "output")}
                                for step in usage.get("steps", []) if isinstance(step, dict)]
                row["prompt_chars"] = {k: number(v) for k, v in usage.get("prompt_chars", {}).items()
                                       if k in ("user", "system-prompt", "agent-instructions",
                                                "runtime-context", "skill-catalog")}
        rows.append(row)
    return rows


def link_job(base, cwd, run, job):
    """Only bind a new job to an explicit run in this project's default ledger."""
    home = Path(os.getenv("CODEX_HOME", Path.home() / ".codex")).resolve()
    path = home / "adaptive-orchestrator/analytics/usage.sqlite3"
    if (base != home / "deepseek-worker/jobs" or not path.is_file()
            or path.resolve() != path or not re.fullmatch("[a-f0-9]{32}", job)):
        return False
    with closing(sqlite3.connect(path.as_uri() + "?mode=rw", uri=True, timeout=1)) as db, db:
        project = hashlib.sha256(os.fsencode(str(cwd))).hexdigest()
        cursor = db.execute("INSERT INTO job_links SELECT id, ? FROM runs WHERE id=? AND project=?",
                            (job, run, project))
        return cursor.rowcount == 1


def snapshot(db, home, cwd, args):
    project = hashlib.sha256(os.fsencode(str(cwd))).hexdigest()
    db.execute("""CREATE TABLE IF NOT EXISTS runs (
        id TEXT PRIMARY KEY, project TEXT, root TEXT, turn TEXT,
        started INTEGER, updated INTEGER, snapshot TEXT, UNIQUE(project,root,turn))""")
    db.execute("CREATE TABLE IF NOT EXISTS job_links (run TEXT, job TEXT PRIMARY KEY)")
    if args.command == "start":
        root = args.root
        turn = codex(home, root, cwd)
        db.execute("INSERT OR IGNORE INTO runs VALUES (?,?,?,?,?,NULL,NULL)",
                   (uuid.uuid4().hex, project, root, turn, int(time.time())))
        return db.execute("SELECT id FROM runs WHERE project=? AND root=? AND turn=?",
                          (project, root, turn)).fetchone()[0]
    run = db.execute("SELECT root,turn,snapshot,started FROM runs WHERE id=? AND project=?",
                     (args.run, project)).fetchone()
    if not run:
        raise ValueError("unknown run")
    root, turn, previous, started = run
    old = json.loads(previous) if previous else {}
    children = sorted(set(args.child + old.get("children", [])) - {root})
    linked = [r[0] for r in db.execute("SELECT job FROM job_links WHERE run=?", (args.run,))]
    tasks = sorted(set(args.job + old.get("jobs", []) + linked))
    rows = []
    for agent, role in [(root, "root"), *((c, "child") for c in children),
                        *((j, "deepseek") for j in tasks)]:
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,100}", agent):
            raise ValueError("invalid identifier")
        try:
            group = (jobs(home, agent, cwd) if role == "deepseek" else
                     codex(home, agent, cwd, turn, root if role == "child" else None))
        except (OSError, ValueError, TypeError, KeyError, AttributeError, RuntimeError, ImportError):
            group = []
        rows.extend(group or [dict(agent=agent, role=role, total=None)])
    sessions = sorted(set(args.dsh + old.get("sessions", [])))
    for sid in sessions:
        if not re.fullmatch(r"session-[a-f0-9-]{36}", sid):
            raise ValueError("invalid session")
        usage = dsh_usage(sid, cwd, started * 1000, int(time.time() * 1000))
        rows.append(dict(agent=sid, role="direct-dsh", **(usage or {"total": None})))
    for row in rows:
        i, c = row.get("input"), row.get("cached")
        row["uncached"] = i - c if i is not None and c is not None and i >= c else None
    result = dict(sessions=sessions, run=args.run, turn=turn, children=children, jobs=tasks,
                  measured_at=int(time.time()), rows=rows, combined_total=None)
    db.execute("UPDATE runs SET updated=?,snapshot=? WHERE id=?",
               (result["measured_at"], json.dumps(result), args.run))
    return result


def render(report):
    print("Usage snapshot", report["run"])
    print("| Agent | Model | Input | Cached | Uncached | Output | Reasoning | Total |")
    print("|---|---|---:|---:|---:|---:|---:|---:|")
    for row in report["rows"]:
        agent = row["role"] + "/" + row["agent"].removeprefix("session-")[:8]
        if row.get("source") == "codex-response":
            agent += "@" + row["turn"][-8:]
        if "attempt" in row:
            agent += "#" + str(row["attempt"])
        if row.get("partial"):
            agent += " (partial)"
        values = [agent, row.get("model"), *(row.get(k) for k in ("input", "cached", "uncached", "output", "reasoning", "total"))]
        print("| " + " | ".join(str(v) if v is not None else "?" for v in values) + " |")
    for row in report["rows"]:
        if row.get("first_input") is not None:
            print(f'{row["agent"][:8]} #{row.get("attempt", 1)} '
                  f'first input {row["first_input"]}, responses {row["responses"]}, '
                  f'skills {row.get("skills")}, tools {row.get("tools")}')
    print("Listed agents only. ? = unknown. Cache included in input. No billing total.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("start").add_argument("--root", default=os.getenv("CODEX_THREAD_ID"))
    report = sub.add_parser("report")
    report.add_argument("run")
    report.add_argument("--child", action="append", default=[])
    report.add_argument("--job", action="append", default=[])
    report.add_argument("--dsh", action="append", default=[])
    report.add_argument("--json", action="store_true")
    args = parser.parse_args()
    home = Path(os.getenv("CODEX_HOME", Path.home() / ".codex")).resolve()
    folder = home / "adaptive-orchestrator/analytics"
    try:
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        with closing(sqlite3.connect(folder / "usage.sqlite3")) as db, db:
            result = snapshot(db, home, Path.cwd(), args)
        if args.command == "start":
            print(result)
        elif args.json:
            print(json.dumps(result))
        else:
            render(result)
    except (ValueError, OSError, sqlite3.Error, TypeError, KeyError, AttributeError):
        parser.error("usage unavailable; check project, thread, run and log access")


if __name__ == "__main__":
    main()

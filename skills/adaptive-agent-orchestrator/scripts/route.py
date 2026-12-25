"""Recommend one batch of coding work from JSON on stdin. Never dispatch."""
from graphlib import TopologicalSorter
import json
from pathlib import PurePosixPath
import sys


def require(condition, message):
    if not condition:
        raise ValueError(message)


def strings(values):
    require(isinstance(values, list) and all(isinstance(v, str) and v.strip() for v in values),
            "expected a list of nonempty strings")
    return values


def paths(values):
    result = set()
    for name in strings(values):
        path = PurePosixPath(name.replace("\\", "/").casefold())
        require(path.parts and not path.is_absolute() and ":" not in name
                and all(p.rstrip(" .") == p and not set(p) & set("*?[]") for p in path.parts),
                "use concrete repository-relative paths")
        result.add(path)
    return result


def overlap(left, right):
    return any(a.is_relative_to(b) or b.is_relative_to(a) for a in left for b in right)


def candidate(item):
    kind = item.get("kind")
    require(kind in ("tiny", "coupled", "design", "bounded"), "unknown work kind")
    for field in ("authorized", "feasible", "useful", "high_risk", "lean_safe"):
        require(type(item.get(field, False)) is bool, "expected boolean flags")
    savings = None
    if "estimate" in item:
        costs = item["estimate"]
        require(isinstance(costs, dict) and set(costs) == {"local", "worker", "overhead"}
                and all(type(n) is int and n >= 0 for n in costs.values()),
                "estimate needs nonnegative integer local, worker and overhead costs")
        savings = costs["local"] - costs["worker"] - costs["overhead"]
    if kind != "bounded":
        return kind, None
    for gate in ("authorized", "feasible", "useful"):
        if not item.get(gate):
            return "missing_" + gate, None
    if savings is not None and savings <= 0:
        return "local_cost", None
    return "bounded", savings


def plan(request):
    """Plan pending work only. Caller attests previously accepted prerequisites."""
    require(isinstance(request, dict) and set(request) <= {"items", "accepted", "calls"},
            "expected items, optional accepted and calls")
    items = request.get("items")
    require(isinstance(items, list) and items, "provide pending items")
    calls = request.get("calls", 1)
    require(type(calls) is int and calls >= 0, "calls must be a nonnegative integer")
    accepted = set(strings(request.get("accepted", [])))
    pending = {}
    deps = {}
    allowed = {"id", "kind", "after", "reads", "writes", "authorized", "feasible",
               "useful", "high_risk", "lean_safe", "estimate"}
    for item in items:
        require(isinstance(item, dict) and set(item) <= allowed, "invalid item fields")
        key, = strings([item.get("id")])
        require(key not in accepted and key not in pending, "duplicate or already accepted id")
        pending[key] = item
        deps[key] = set(strings(item.get("after", []))) - accepted
    require(all(d <= pending.keys() for d in deps.values()), "unknown prerequisite")
    TopologicalSorter(deps).prepare()

    results, ready = {}, []
    for key, item in pending.items():
        reason, savings = candidate(item)
        reads, writes = paths(item.get("reads", [])), paths(item.get("writes", []))
        result = results[key] = dict(route="wait", reason="dependency",
                                     independent_review=item.get("high_risk", False))
        if not deps[key]:
            ready.append((key, reason, savings, reads, writes))

    # Stable order within equal estimates. Reserve scarce calls for measured benefit.
    ready.sort(key=lambda row: row[2] or 0, reverse=True)
    reading, writing = set(), set()
    for key, reason, savings, reads, writes in ready:
        result = results[key]
        if overlap(writing, reads | writes) or overlap(reading, writes):
            result.update(reason="path_conflict")
            continue
        if reason == "bounded" and calls == 0:
            reason = "call_limit"
        if reason == "bounded":
            calls -= 1
            lean = pending[key].get("lean_safe") and not writes
            result.update(route="deepseek", reason=reason,
                          permission_mode="workspace-write" if writes else "read-only",
                          context_mode="lean" if lean else "default", estimated_savings=savings)
        else:
            result.update(route="root", reason=reason)
        reading.update(reads)
        writing.update(writes)
    return results


def unique(pairs):
    obj = dict(pairs)
    require(len(obj) == len(pairs), "duplicate field")
    return obj


if __name__ == "__main__":
    try:
        print(json.dumps(plan(json.loads(sys.stdin.buffer.read(), object_pairs_hook=unique))))
    except (ValueError, RecursionError) as exc:
        sys.exit(f"Invalid routing request: {exc}")

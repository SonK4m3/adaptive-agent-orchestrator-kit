"""Offline routing decisions and the example shipped with the runtime."""
import json
from pathlib import Path
import runpy
import subprocess
import sys
import unittest

SKILL = Path(__file__).resolve().parents[1] / "skills/adaptive-agent-orchestrator"
SCRIPT = SKILL / "scripts/route.py"
plan = runpy.run_path(str(SCRIPT))["plan"]


def packet(key, **fields):
    return dict({"id": key, "kind": "bounded", "authorized": True, "feasible": True,
                 "useful": True}, **fields)


class EconomyTests(unittest.TestCase):
    def test_local_first_and_sensitive_inputs(self):
        for kind in ("tiny", "coupled", "design"):
            item = packet("x", kind=kind, high_risk=True)
            row = plan({"items": [item]})["x"]
            self.assertEqual(row["route"], "root")
            self.assertTrue(row["independent_review"])
        for gate in ("authorized", "feasible", "useful"):
            item = packet("x")
            del item[gate]
            self.assertEqual(plan({"items": [item]})["x"]["reason"], "missing_" + gate)
            item[gate] = "false"
            with self.assertRaises(ValueError):
                plan({"items": [item]})

    def test_context_is_conservative_and_unknown_price_is_not_zero(self):
        items = [packet("read"), packet("lean", lean_safe=True),
                 packet("edit", writes=["main.py"], lean_safe=True)]
        result = plan(dict(items=items, calls=3))
        self.assertEqual([r["context_mode"] for r in result.values()], ["default", "lean", "default"])
        self.assertEqual(result["edit"]["permission_mode"], "workspace-write")
        self.assertEqual(result["lean"]["permission_mode"], "read-only")
        self.assertIsNone(result["lean"]["estimated_savings"])

    def test_use_limited_calls_for_net_savings(self):
        def estimate(local):
            return dict(local=local, worker=10, overhead=15)
        items = [packet("unpriced"), packet("loss", estimate=estimate(20)),
                 packet("tie", estimate=estimate(25)), packet("low", estimate=estimate(30)),
                 packet("high", estimate=estimate(90))]
        rows = plan(dict(items=items))
        self.assertEqual(rows["loss"]["reason"], "local_cost")
        self.assertEqual(rows["tie"]["reason"], "local_cost")
        self.assertEqual(rows["high"]["estimated_savings"], 65)
        self.assertEqual(rows["low"]["reason"], "call_limit")
        self.assertEqual(rows["unpriced"]["route"], "root")
        self.assertTrue(all(r["route"] == "root" for r in plan(dict(items=items, calls=0)).values()))

    def test_independent_reads_can_share_and_writers_wait_in_either_order(self):
        a = packet("a", reads=["src/test.py"])
        b = packet("b", reads=[r"SRC\test.py"])
        c = packet("c", writes=["./src"])
        d = packet("d", writes=["src/test.py"])
        rows = plan(dict(items=[a, b, c, d], calls=4))
        self.assertEqual([r["route"] for r in rows.values()], ["deepseek", "deepseek", "wait", "wait"])
        rows = plan(dict(items=[c, a, b, d], calls=4))
        for key in "abd":
            self.assertEqual(rows[key]["reason"], "path_conflict")

    def test_documented_example_and_next_stage(self):
        example = (SKILL / "references/economy.md").read_text(encoding="utf-8").split("```json")[1].split("```")[0]
        proc = subprocess.run([sys.executable, str(SCRIPT)], input=example.encode(), capture_output=True, check=True)
        rows = json.loads(proc.stdout)
        self.assertEqual([r["route"] for r in rows.values()], ["deepseek", "root", "wait"])
        item = json.loads(example)["items"][-1]
        row = plan(dict(items=[item], accepted=["parser"]))["integration"]
        self.assertEqual(row["route"], "root")
        self.assertTrue(row["independent_review"])

    def test_invalid_plan_never_dispatches(self):
        for item in (packet("x", after=["x"]), packet("x", after=["absent"]),
                     packet("x", estimate={"local": 3}), packet("x", writes=["../etc"]),
                     packet("x", writes=["C:/temp"]), packet("x", reads=["*"]),
                     packet("x", write=["src"]), packet("x", kind="auto")):
            with self.subTest(item=item), self.assertRaises(ValueError):
                plan(dict(items=[item]))
        for req in (dict(items=[packet("a")] * 2), dict(items=[packet("a")], accepted=["a"]),
                    dict(items=[packet("a")], calls=-1)):
            with self.assertRaises(ValueError):
                plan(req)

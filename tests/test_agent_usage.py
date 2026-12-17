import json
import os
from unittest.mock import patch
from pathlib import Path
import sqlite3
import sys
import tempfile
from types import SimpleNamespace
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import agent_usage as usage


class UsageTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.logs = self.home / "sessions/2026/12/17"
        self.logs.mkdir(parents=True)
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)

    def fixture(self, thread, parent=None):
        path = self.logs / ("rollout-" + thread + ".jsonl")
        meta = dict(id=thread, cwd=str(self.home), parent_thread_id=parent)
        record = dict(response_id="r", thread_id=thread, model="example",
                      turn_id="a", root_turn_id="a",
                      usage=dict(input_tokens=30, cached_input_tokens=20, output_tokens=5,
                                 reasoning_output_tokens=3, total_tokens=35))
        rows = [("session_meta", meta), ("turn_context", dict(turn_id="a", effort="high")),
                ("token_usage_record", record), ("token_usage_record", record),
                ("token_usage_record", dict(record, turn_id="other", root_turn_id="other"))]
        path.write_text("".join(json.dumps(dict(type=k, payload=v)) + "\n" for k, v in rows))

    def test_turn_scope_child_replay_missing_and_refresh(self):
        self.fixture("root")
        self.fixture("child", "root")
        self.fixture("foreign", "another")
        def call(**kw):
            return usage.snapshot(self.db, self.home, self.home, SimpleNamespace(**kw))
        run = call(command="start", root="root")
        self.assertEqual(run, call(command="start", root="root"))
        for children in (["child", "foreign", "child"], []):
            result = call(command="report", run=run, child=children, job=[], dsh=[])
            self.assertEqual([r["total"] for r in result["rows"]], [35, 35, None])
            self.assertIsNone(result["combined_total"])
            self.assertNotIn(str(self.home), json.dumps(result))
        with self.assertRaises(ValueError):
            usage.snapshot(self.db, self.home, self.logs, SimpleNamespace(command="report", run=run))

    def test_interleaved_child_turns_keep_effort(self):
        self.fixture("child", "root")
        path = self.logs / "rollout-child.jsonl"
        lines = path.read_text().splitlines()
        second = json.loads(lines[2])
        second["payload"].update(turn_id="b", response_id="second")
        lines.insert(2, json.dumps(dict(type="turn_context", payload=dict(turn_id="b", effort="low"))))
        lines.append(json.dumps(second))
        path.write_text("\n".join(lines) + "\n")
        rows = usage.codex(self.home, "child", self.home, "a", "root")
        self.assertEqual([(r["turn"], r["effort"]) for r in rows], [("a", "high"), ("b", "low")])

    def test_dsh_per_attempt_and_nested_cache(self):
        h = dict(type="session", version=4, id="s", cwd=str(self.home))
        u = dict(inputTokens=10, outputTokens=4, cacheReadTokens=30, cacheWriteTokens=2, totalTokens=46)
        a = dict(type="assistant/message", time=11, data=dict(turn=2, step=1, usage=u, stream=[u]))
        first = dict(type="turn/start", time=10, data=dict(turn=2))
        last = dict(type="turn/end", time=12, data=dict(turn=2))
        def measure(*events):
            return usage.dsh_events(map(json.dumps, [h, dict(a, time=1), *events]), "s", self.home, 9, 14)
        catalog = dict(type="user/message", time=10, data=dict(
            source=dict(kind="skill-catalog", entries=[{"name": "PRIVATE"}]),
            content=[dict(text="PRIVATE")]))
        row = measure(first, catalog, a, last)
        self.assertEqual((row["first_input"], row["skills"], row["steps"][0]["uncached"]), (42, 1, 12))
        self.assertNotIn("PRIVATE", json.dumps(row))
        self.assertEqual((row["total"], row["input"], row["cached"]), (46, 42, 30))
        self.assertIsNone(row["reasoning"])
        for seq in ((first, a), (first, a, a, last), (first, a, last, first)):
            with self.assertRaises(ValueError):
                measure(*seq)

    def test_explicit_link_is_project_scoped_and_survives_reopen(self):
        self.fixture("root")
        folder = self.home / "adaptive-orchestrator/analytics"
        folder.mkdir(parents=True)
        db = sqlite3.connect(folder / "usage.sqlite3")
        self.addCleanup(db.close)
        base = self.home / "deepseek-worker/jobs"
        base.mkdir(parents=True)
        with db:
            run = usage.snapshot(db, self.home, self.home, SimpleNamespace(command="start", root="root"))
        job = "f" * 32
        with patch.dict(os.environ, CODEX_HOME=str(self.home)):
            self.assertFalse(usage.link_job(base, self.logs, run, job))
            self.assertFalse(usage.link_job(base, self.home, "a" * 32, job))
            self.assertFalse(usage.link_job(self.logs, self.home, run, job))
            self.assertTrue(usage.link_job(base, self.home, run, job))
        args = SimpleNamespace(command="report", run=run, child=[], job=[], dsh=[])
        result = usage.snapshot(db, self.home, self.home, args)
        self.assertEqual(result["jobs"], [job])
        self.assertEqual(result["rows"][0]["uncached"], 10)
        self.assertIsNone(result["rows"][1]["total"])

    def test_bad_counters_fail_closed(self):
        row = usage.counters(dict(input_tokens=10, output_tokens=2, total_tokens=12))
        self.assertIsNone(row["cached"])
        for value in (True, -1, 11):
            with self.assertRaises(ValueError):
                usage.counters(dict(input_tokens=10, cached_input_tokens=value, output_tokens=2, total_tokens=12))

    def test_unknown_or_unsafe_dsh_sessions(self):
        self.assertIsNone(usage.dsh_usage("../escape", self.home, 0, 100))

"""Offline end-to-end tests of the installed helper's CLI contract."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

CLI = Path(__file__).resolve().parents[1] / "skills/adaptive-agent-orchestrator/scripts/context.py"


class ContextTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "sample code.py"
        self.data = ("import os\nimport math\nX = 3\nclass A:\n    @staticmethod\n"
                     "    async def total(x):\n        return math.sqrt(x + X)\n"
                     "def secret():\n    return 'unrelated'\n")
        self.path.write_text(self.data, encoding="utf-8")

    def call(self, *args, expected=0, mode="source"):
        result = subprocess.run([sys.executable, str(CLI), mode, str(self.path), *args],
                                capture_output=True, encoding="utf-8", errors="replace")
        self.assertEqual(result.returncode, expected, result.stderr)
        return result.stdout

    def test_symbol_and_view_identity(self):
        args = ("--symbol", "A.total")
        text = self.call(*args)
        for fragment in ("import math", "X = 3", "class A", "@staticmethod", "async def", "return math"):
            self.assertIn(fragment, text)
        self.assertNotIn("unrelated", text)
        self.assertNotIn("import os", text)
        key = text.split()[0].split("=")[1]
        self.assertEqual(self.call(*args, "--seen", key).strip(), "unchanged " + key)
        self.assertIn("import os", self.call("--lines", "1:1", "--seen", key))
        self.path.write_text(self.data.replace("X = 3", "X = 4"), encoding="utf-8")
        self.assertIn("X = 4", self.call(*args, "--seen", key))

    def test_limits_and_ambiguity(self):
        for opt in ("--limit", "--chars"):
            partial = self.call("--lines", "1:6", opt, "2", expected=2)
            self.assertIn("TRUNCATED", partial)
            self.assertNotIn("view=", partial)
        self.call("--lines", "0:12", expected=2)
        self.call("--symbol", "missing", expected=2)
        self.path.write_text(self.data * 2, encoding="utf-8")
        self.call("--symbol", "A.total", expected=2)
        self.path.write_text("def bad(:\n", encoding="utf-8")
        self.call("--symbol", "bad", expected=2)
        self.assertIn("def bad", self.call("--lines", "1:1"))

    def test_log_failure_survives_even_when_text_says_pass(self):
        self.path.write_text("all passed\n" * 100 + "ERROR: mismatch\n", encoding="utf-16")
        text = self.call("--exit-code", "7", "--limit", "4", mode="log", expected=7)
        result = json.loads(text)
        self.assertEqual(result["exit_code"], 7)
        self.assertEqual(result["lines"], 101)
        self.assertIn("mismatch", text)
        self.assertLessEqual(len(result["excerpts"]), 4)
        self.call(mode="log", expected=2)

"""Focused tests for the bounded log digest helper."""
import runpy
import json
from pathlib import Path
import unittest

MODULE_PATH = (
    Path(__file__).resolve().parents[1]
    / "skills/adaptive-agent-orchestrator/scripts/log_digest.py"
)
digest = runpy.run_path(str(MODULE_PATH))["digest"]


class LogDigestTests(unittest.TestCase):
    def test_error_with_progress_prefix(self):
        result = digest(["99% downloading failed: broken pipe", "build successful"], 1)
        self.assertIn("broken pipe", result["excerpts"][0])

    def test_empty_input_and_limit_zero(self):
        self.assertEqual(
            digest([], 5),
            {"lines": 0, "matched": 0, "excerpts": [], "omitted": 0},
        )
        result = digest(["error: boom\n", "still running\n"], 0)
        self.assertEqual(result, {"lines": 2, "matched": 1, "excerpts": [], "omitted": 1})

    def test_rejects_invalid_limit(self):
        with self.assertRaises(ValueError):
            digest([], -1)
        with self.assertRaises(TypeError):
            digest([], "3")
        with self.assertRaises(TypeError):
            digest([], True)

    def test_prioritizes_failures_and_keeps_first_and_last(self):
        lines = [
            "Downloading package foo\n",
            "test_alpha ... ok\n",
            "ERROR: first failure\n",
        ]
        for index in range(2, 12):
            lines.append(f"error: middle failure {index}\n")
        lines += [
            "ERROR: final failure\n",
            "Ran 12 tests in 0.10s\n",
            "FAILED (failures=12)\n",
            "100% [==========]\n",
            "test_beta ... ok\n",
        ]
        result = digest(iter(lines), 4)
        self.assertEqual(result["lines"], len(lines))
        self.assertEqual(result["matched"], 14)  # 12 failures + 2 summary lines
        self.assertLessEqual(len(result["excerpts"]), 4)
        self.assertEqual(result["omitted"], result["matched"] - len(result["excerpts"]))
        combined = "\n".join(result["excerpts"])
        self.assertIn("first failure", combined)
        self.assertIn("final failure", combined)
        self.assertIn("Ran 12 tests", combined)
        self.assertNotIn("test_alpha", combined)
        self.assertNotIn("test_beta", combined)
        self.assertNotIn("Downloading", combined)
        self.assertNotIn("[==========]", combined)
        numbers = [int(line.split(":", 1)[0]) for line in result["excerpts"]]
        self.assertEqual(numbers, sorted(numbers))

    def test_limit_one_keeps_first_failure(self):
        result = digest(["error: one\n", "error: two\n", "error: three\n"], 1)
        self.assertEqual(result["matched"], 3)
        self.assertEqual(result["omitted"], 2)
        self.assertEqual(len(result["excerpts"]), 1)
        self.assertIn("error: one", result["excerpts"][0])

    def test_cleans_ansi_preserves_unicode_and_truncates(self):
        long_message = "é" * 600
        lines = [
            "\x1b[31mERROR\x1b[0m: café \u65e5\u672c\u8a9e\n",
            "\x1b]8;;https://example.com\x1b\\link\x1b]8;;\x1b\\ error: "
            + long_message
            + "\n",
        ]
        result = digest(lines, 5)
        self.assertEqual(result["matched"], 2)
        self.assertEqual(len(result["excerpts"]), 2)
        first = result["excerpts"][0]
        self.assertTrue(first.startswith("1: ERROR: café \u65e5\u672c\u8a9e"))
        self.assertNotIn("\x1b", first)
        second = result["excerpts"][1]
        self.assertNotIn("\x1b", second)
        self.assertNotIn("https://example.com", second)
        self.assertTrue(second.startswith("2: link error: "))
        for excerpt in result["excerpts"]:
            self.assertLessEqual(len(excerpt), 300)
            self.assertIsInstance(excerpt, str)
        json.dumps(result)

    def test_blank_lines_keep_original_line_numbers(self):
        lines = ["\n", "error: one\n", "\n", "ERROR: two\n"]
        result = digest(lines, 5)
        self.assertEqual(result["lines"], 4)
        self.assertEqual(result["matched"], 2)
        self.assertEqual(result["excerpts"], ["2: error: one", "4: ERROR: two"])
        self.assertEqual(result["omitted"], 0)

    def test_tail_fallback_without_diagnostics(self):
        lines = ["step one\n", "step two\n", "\n", "step three\n", "step four\r\n"]
        result = digest(lines, 2)
        self.assertEqual(result["lines"], 5)
        self.assertEqual(result["matched"], 0)
        self.assertEqual(result["omitted"], 0)
        self.assertEqual(result["excerpts"], ["4: step three", "5: step four"])

    def test_passing_run_summary_without_failures(self):
        lines = [
            "Collecting dependencies...\n",
            "test_a ... ok\n",
            "test_b ... ok\n",
            "Ran 2 tests in 0.01s\n",
            "\x1b[32mOK\x1b[0m\n",
        ]
        result = digest(lines, 5)
        self.assertEqual(result["lines"], 5)
        self.assertEqual(result["matched"], 2)
        self.assertEqual(result["excerpts"], ["4: Ran 2 tests in 0.01s", "5: OK"])
        self.assertEqual(result["omitted"], 0)
        self.assertNotIn("Collecting", "\n".join(result["excerpts"]))
        self.assertNotIn("test_a", "\n".join(result["excerpts"]))

    def test_progress_carriage_return_uses_last_segment(self):
        result = digest(["downloading 10%\rdownloading 100%\n", "fatal: bad input\n"], 5)
        self.assertEqual(result["matched"], 1)
        self.assertEqual(result["excerpts"], ["2: fatal: bad input"])

    def test_exception_names_count_as_diagnostics(self):
        result = digest(
            ["ValueError: bad value\n", "ModuleNotFoundError: missing\n", "all good\n"],
            5,
        )
        self.assertEqual(result["matched"], 2)
        self.assertEqual(
            result["excerpts"],
            ["1: ValueError: bad value", "2: ModuleNotFoundError: missing"],
        )

    def test_streaming_large_input_is_compact_and_valid_json(self):
        def lines():
            for index in range(40000):
                yield f"Downloading chunk {index} [###] 50%\n"
            yield "test_sample ... ok\n"
            yield "ERROR: disk full\n"
            yield "FAILED (errors=1)\n"

        result = digest(lines(), 3)
        self.assertEqual(result["lines"], 40003)
        self.assertEqual(result["matched"], 2)
        self.assertEqual(len(result["excerpts"]), 2)
        self.assertEqual(result["omitted"], 0)
        self.assertTrue(result["excerpts"][0].startswith("40002: ERROR: disk full"))
        self.assertTrue(result["excerpts"][1].startswith("40003: FAILED"))
        encoded = json.dumps(result, ensure_ascii=False)
        self.assertIn("ERROR: disk full", encoded)


if __name__ == "__main__":
    unittest.main()

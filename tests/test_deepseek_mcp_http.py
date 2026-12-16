from __future__ import annotations

import asyncio
import contextlib
import importlib.util
import io
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))


class PortConfigurationTests(unittest.TestCase):
    def test_invalid_ports_rejected_before_server_creation(self):
        from deepseek_mcp_http import create_server

        for port in (0, -1, 65536, True, "8765"):
            with self.subTest(port=port):
                with self.assertRaisesRegex(ValueError, r"port must be an integer in range 1\.\.65535"):
                    create_server(Path("."), port=port)

    def test_main_rejects_invalid_port_before_starting_server(self):
        import deepseek_mcp_http

        for value in ("0", "65536", "-1", "not-a-number"):
            with self.subTest(value=value):
                stderr = io.StringIO()
                with mock.patch.object(deepseek_mcp_http, "create_server") as create_server:
                    with contextlib.redirect_stderr(stderr):
                        with self.assertRaises(SystemExit) as raised:
                            deepseek_mcp_http.main(["--port", value])
                self.assertEqual(raised.exception.code, 2)
                self.assertNotIn("startup failed", stderr.getvalue())
                self.assertIn("port must be an integer in range 1..65535", stderr.getvalue())
                create_server.assert_not_called()

    def test_main_threads_parsed_port_to_create_server(self):
        import deepseek_mcp_http

        fake_app = mock.Mock()
        with mock.patch.object(deepseek_mcp_http, "create_server", return_value=(fake_app, mock.Mock())) as create_server:
            with mock.patch.object(deepseek_mcp_http, "default_job_root", return_value=Path("jobs")):
                self.assertEqual(deepseek_mcp_http.main(["--port", "9001"]), 0)
        self.assertEqual(create_server.call_args.kwargs["port"], 9001)
        fake_app.run.assert_called_once_with(transport="streamable-http")


@unittest.skipUnless(importlib.util.find_spec("mcp"), "optional MCP SDK is not installed")
class SharedHttpServerTests(unittest.TestCase):
    def test_http_server_is_loopback_and_pins_workspace_for_start_tool(self):
        from deepseek_mcp_http import UI_URI, create_server

        with tempfile.TemporaryDirectory() as temp:
            app, close = create_server(Path(temp))
            try:
                self.assertEqual(app.settings.host, "127.0.0.1")
                self.assertEqual(app.settings.port, 8765)
                self.assertEqual(app.settings.streamable_http_path, "/mcp")
                tools = asyncio.run(app.list_tools())
                start = next(tool for tool in tools if tool.name == "deepseek_task_start")
                self.assertNotIn("workspace", start.inputSchema.get("properties", {}))
                self.assertTrue({"total_seconds", "max_attempts", "checkpoint_id"}
                                <= start.inputSchema["properties"].keys())
                follow = next(tool for tool in tools if tool.name == "deepseek_task_followup")
                self.assertTrue({"expected_attempt", "partial_reviewed", "checkpoint_id"}
                                <= follow.inputSchema["properties"].keys())
                self.assertEqual(start.meta["ui"]["resourceUri"], UI_URI)
                resources = asyncio.run(app.list_resources())
                self.assertIn(UI_URI, [str(resource.uri) for resource in resources])
            finally:
                close()

    def test_custom_port_boundaries_keep_host_and_path_fixed(self):
        from deepseek_mcp_http import create_server

        with tempfile.TemporaryDirectory() as temp:
            for port in (1, 9001, 65535):
                with self.subTest(port=port):
                    app, close = create_server(Path(temp), port=port)
                    try:
                        self.assertEqual(app.settings.host, "127.0.0.1")
                        self.assertEqual(app.settings.port, port)
                        self.assertEqual(app.settings.streamable_http_path, "/mcp")
                    finally:
                        close()


if __name__ == "__main__":
    unittest.main()

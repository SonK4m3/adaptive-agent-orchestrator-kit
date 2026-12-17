"""Independent worker admission tests. No registered task or provider required."""
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import deepseek_service as service
from deepseek_mcp import BridgeError, PersistentManager


class ServiceTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.ticket = "a" * 32
        if os.name != "nt":
            self.enterContext(patch.object(service, "protect", lambda data, **kw: data))

    def test_single_use_and_private_payload(self):
        def dispatch(root, operation, ticket):
            self.assertEqual(operation, "dispatch")
            self.assertRegex(ticket, "^[a-f0-9]{32}$")
            if os.name == "nt":
                self.assertNotIn(b"private prompt", (root / (ticket + ".pending")).read_bytes())
            data = service.consume(root, ticket)
            self.assertEqual(data["request"]["task"], "private prompt")
            with self.assertRaises(FileNotFoundError):
                service.consume(root, ticket)
            service.publish(root / (ticket + ".receipt"), {"attempt": 1})

        with patch.object(service, "scheduler", dispatch):
            result = service.submit(self.root, self.root, {"task": "private prompt"}, 1)
        self.assertEqual(result, {"attempt": 1})
        self.assertFalse(list(self.root.iterdir()))

    def test_invalid_expired_or_swapped_ticket(self):
        with self.assertRaises(BridgeError):
            service.consume(self.root, "../bad")
        for ticket, seconds in [(self.ticket, -1), ("b" * 32, 20)]:
            service.publish(self.root / (self.ticket + ".pending"),
                            dict(ticket=ticket, expires=time.time() + seconds))
            with self.assertRaises(BridgeError):
                service.consume(self.root, self.ticket)
            self.assertFalse(list(self.root.iterdir()))

    def test_no_local_fallback_or_workspace_override(self):
        manager = PersistentManager(service.JobStore(self.root / "jobs"),
                                    Path(service.__file__).with_name("deepseek_worker.py"),
                                    1, workspace_root=self.root)
        self.addCleanup(manager.close)
        manager.independent_service = True
        with patch.object(service, "scheduler", side_effect=BridgeError("offline")) as scheduler:
            with self.assertRaisesRegex(BridgeError, "workspace"):
                manager.start(task="x", input_paths=["src"], workspace=str(self.root.parent))
            scheduler.assert_not_called()
            with self.assertRaisesRegex(BridgeError, "offline"):
                manager.start(task="x", input_paths=["src"])
            scheduler.assert_called_once()
        self.assertFalse(list(manager.store.root.glob("*.pending")))

    def test_cleanup_preserves_evidence_and_recent_tickets(self):
        for suffix in ("receipt", "json", "tmp", "pending"):
            path = self.root / (self.ticket + "." + suffix)
            path.touch()
            if suffix != "pending":
                os.utime(path, (1, 1))
        service.prune_handoffs(self.root)
        self.assertEqual({p.suffix for p in self.root.iterdir()}, {".json", ".tmp", ".pending"})

import argparse
import contextlib
import io
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
import claude_runtime
import manage
import register_project

ROOT = SCRIPTS.parent
ROLES = sorted((ROOT / "profiles/adaptive/codex/agents").glob("ao_*.toml"))


def frontmatter(text: str) -> dict:
    head = text.split("---\n")[1]
    return dict(line.split(": ", 1) for line in head.splitlines())


class RenderTests(unittest.TestCase):
    def setUp(self):
        self.mapping = claude_runtime.load_mapping(ROOT / manage.CLAUDE_MAPPING)

    def test_all_nine_roles_render_with_valid_frontmatter(self):
        self.assertEqual(len(ROLES), 9)
        for path in ROLES:
            meta = frontmatter(claude_runtime.render_agent(path, self.mapping))
            self.assertEqual(meta["name"], path.stem)
            self.assertIn(meta["model"], {"opus", "sonnet", "haiku"})
            self.assertIn(meta["effort"], claude_runtime.EFFORTS)

    def test_read_only_roles_cannot_write(self):
        for name in ("ao_design_advisor", "ao_explorer", "ao_researcher", "ao_reviewer"):
            tools = frontmatter(claude_runtime.render_agent(ROOT / f"profiles/adaptive/codex/agents/{name}.toml", self.mapping))["tools"]
            self.assertFalse({"Edit", "Write"} & set(tools.split(", ")), name)

    def test_writers_get_edit_tools_and_deepseek_inherits_all(self):
        worker = frontmatter(claude_runtime.render_agent(ROOT / "profiles/adaptive/codex/agents/ao_worker.toml", self.mapping))
        self.assertIn("Edit", worker["tools"])
        bridge = frontmatter(claude_runtime.render_agent(ROOT / "profiles/adaptive/codex/agents/ao_deepseek_worker.toml", self.mapping))
        self.assertNotIn("tools", bridge)

    def test_codex_paths_are_rewritten_for_claude(self):
        text = claude_runtime.render_agent(ROOT / "profiles/adaptive/codex/agents/ao_deepseek_worker.toml", self.mapping)
        self.assertNotIn("CODEX_HOME", text)
        self.assertNotIn("Codex", text)
        self.assertIn("CLAUDE_CONFIG_DIR", text)
        self.assertIn(".claude/scripts/", text)

    def test_unmapped_model_is_rejected(self):
        mapping = {**self.mapping, "models": {}}
        with self.assertRaises(RuntimeError):
            claude_runtime.render_agent(ROLES[0], mapping)

    def test_role_name_must_match_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "ao_other.toml"
            bad.write_text(ROLES[0].read_text(encoding="utf-8"), encoding="utf-8")
            with self.assertRaises(RuntimeError):
                claude_runtime.render_agent(bad, self.mapping)


class InstallTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.target = Path(self.tmp.name) / "claude-home"
        patcher = patch.object(manage, "validate_release", lambda: None)
        patcher.start()
        self.addCleanup(patcher.stop)

    def args(self, **extra):
        base = dict(target=str(self.target), runtime="claude", profile="adaptive", skill="both",
                    parts="all", role=None, replace=False, with_profile_config=False, force=False)
        return argparse.Namespace(**{**base, **extra})

    def run_quiet(self, fn, args):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            fn(args)
        return out.getvalue()

    def test_install_doctor_uninstall_lifecycle(self):
        self.run_quiet(manage.install, self.args())
        agents = sorted(p.name for p in (self.target / "agents").glob("ao_*.md"))
        self.assertEqual(len(agents), 9)
        self.assertFalse(list((self.target / "agents").glob("*.toml")))
        self.assertTrue((self.target / "skills/adaptive-agent-orchestrator/references/claude-runtime.md").is_file())
        self.assertIn("Claude Code", self.run_quiet(manage.doctor, self.args()))
        self.run_quiet(manage.uninstall, self.args())
        self.assertFalse(list((self.target / "agents").glob("ao_*.md")))

    def test_doctor_detects_modified_agent(self):
        self.run_quiet(manage.install, self.args())
        (self.target / "agents/ao_worker.md").write_text("tampered", encoding="utf-8")
        with self.assertRaises(SystemExit):
            self.run_quiet(manage.doctor, self.args())

    def test_profile_config_is_rejected_for_claude(self):
        with self.assertRaises(RuntimeError):
            self.run_quiet(manage.install, self.args(with_profile_config=True))
        self.assertFalse((self.target / "agents").exists())

    def test_single_role_install(self):
        self.run_quiet(manage.install, self.args(parts="roles", role="ao_reviewer"))
        self.assertEqual([p.name for p in (self.target / "agents").glob("ao_*.md")], ["ao_reviewer.md"])

    def test_codex_default_unchanged(self):
        args = self.args(runtime="codex")
        self.assertEqual(manage.target_home(args), Path(self.target).absolute())
        self.assertTrue(all(src.suffix != ".md" for src, rel in manage.components(args) if rel.parts[0] == "agents"))


class RegisterTests(unittest.TestCase):
    def test_claude_routing_goes_to_claude_md(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            skill = project / ".claude/skills/adaptive-agent-orchestrator"
            skill.mkdir(parents=True)
            (skill / "SKILL.md").write_text("x", encoding="utf-8")
            result = register_project.register_project(project, project / ".claude", project_skills=True, runtime="claude")
            self.assertEqual(result["status"], "appended")
            self.assertTrue((project / "CLAUDE.md").is_file())
            self.assertFalse((project / "AGENTS.md").exists())
            again = register_project.register_project(project, project / ".claude", project_skills=True, runtime="claude")
            self.assertEqual(again["status"], "unchanged")


if __name__ == "__main__":
    unittest.main()

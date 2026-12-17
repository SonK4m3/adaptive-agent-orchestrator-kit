"""Portable package integrity check; Python 3.11+, no third-party dependencies."""
from pathlib import Path
import re
import tomllib
from package_layout import distribution_files
import claude_runtime


def validate_frontmatter(path):
    # Portable subset for the shipped name/description metadata.
    import json
    text = path.read_text(encoding='utf-8')
    head, metadata, _ = text.split('---\n', 2)
    name, line = metadata.splitlines()
    assert not head and name == 'name: ' + path.parent.name and line.startswith('description: '), path
    value = line.removeprefix('description: ')
    if value.startswith('"'):
        value = json.loads(value)
    else:
        assert ': ' not in value and ' #' not in value and value[:1].isalpha(), path
    assert isinstance(value, str) and value.strip(), path
    try:
        import yaml
    except ImportError:
        return
    assert yaml.safe_load(metadata) == {'name': path.parent.name, 'description': value}, path


def validate_navigation(skill):
    """Check portable skill links and specific package-level navigation contracts."""
    roles = (skill / 'references/roles.md').read_text(encoding='utf-8')
    evaluation = (skill / 'references/evaluation.md').read_text(encoding='utf-8')
    assert 'install-roles.ps1' not in roles, 'obsolete role installer'
    assert 'python scripts/manage.py install --parts roles' in roles
    assert 'source checkout or extracted kit package' in roles
    assert 'eval/scenarios/catalog.md' in evaluation
    assert 'scenario catalog in the kit root' not in evaluation
    for path in skill.rglob('*.md'):
        for target in re.findall(r'\]\(([^)]+)\)', path.read_text(encoding='utf-8')):
            if '://' in target or target.startswith('#'):
                continue
            dest = (path.parent / target.split('#')[0]).resolve()
            assert dest.is_relative_to(skill.resolve()), 'installed skill link escapes its bundle'
            assert dest.exists(), (path, target)

root = Path(__file__).resolve().parents[1]
assert (root / 'scripts/manage.py').is_file()
assert (root / 'eval/scenarios/catalog.md').is_file()
runtime = root / 'skills/adaptive-agent-orchestrator'
setup = root / 'skills/adaptive-orchestrator-setup'
expected = {runtime / 'SKILL.md', setup / 'SKILL.md'}
assert set((root / 'skills').glob('*/SKILL.md')) == expected
for entrypoint in expected:
    validate_frontmatter(entrypoint)
validate_navigation(runtime)
patterns = (runtime / 'references/patterns.md').read_text(encoding='utf-8')
assert patterns.count('```mermaid') == 11
assert '## 11. Optional review fan-out' in patterns
for name, capacity in [('adaptive', 4), ('adaptive-max-2-subagents', 2)]:
    data = tomllib.loads((root / 'profiles' / name / 'profile.toml').read_text(encoding='utf-8'))
    assert data['schema'] == 1 and data['name'] == name
    assert (root / data['roles']).is_dir()
    config = tomllib.loads((root / data['config']).read_text(encoding='utf-8'))
    assert config['agents']['max_concurrent_threads_per_session'] == capacity
    assert set(config) == {'agents'}, 'Resource presets must not change root model or permissions'
for path in distribution_files(root):
    if path.suffix != '.md':
        continue
    for target in re.findall(r'\]\(([^)]+)\)', path.read_text(encoding='utf-8')):
        if '://' not in target and not target.startswith('#'):
            assert (path.parent / target.split('#')[0]).exists(), (path, target)
roles = list((root / 'profiles/adaptive/codex/agents').glob('ao_*.toml'))
assert len(roles) == 9
assert any(role.stem == 'ao_deepseek_worker' for role in roles)
assert (root / 'scripts/deepseek_worker.py').is_file()
assert (root / 'scripts/deepseek_jobs.py').is_file()
assert (root / 'scripts/deepseek_service.py').is_file()
assert (root / 'scripts/agent_usage.py').is_file()
assert (root / 'scripts/deepseek_mcp.py').is_file()
assert (root / 'scripts/deepseek_mcp_http.py').is_file()
assert (root / 'mcp_apps/deepseek_dashboard.html').is_file()
for path in roles:
    role = tomllib.loads(path.read_text(encoding='utf-8'))
    assert role['name'] == path.stem
    assert role['model'] and role['model_reasoning_effort']
    assert role['sandbox_mode'] in ('read-only', 'workspace-write')
    assert role['developer_instructions'].strip()
claude_mapping = claude_runtime.load_mapping(root / 'profiles/claude/claude.toml')
for path in roles:
    assert claude_runtime.render_agent(path, claude_mapping).startswith('---\nname: ' + path.stem + '\n'), path
assert (runtime / 'references/claude-runtime.md').is_file() and (root / 'guides/CLAUDE-CODE.md').is_file()
print('PASS: runtime and setup skills, 11 routing diagrams, 9 parsed role TOMLs')

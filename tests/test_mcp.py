"""Tests for MCP server reading, writing, listing and npm package installation."""

from __future__ import annotations

import io
import json
import stat
import tomllib
from pathlib import Path

import pytest

from agent_parity.config import load_config
from agent_parity.mcp import McpError, edit_toml, mcp_install, mcp_ls, mcp_set, read_servers
from tests.helpers import populate_all_agents, write_executable


def _agent_map(home: Path, *, claude_use_cli: bool = False):
	cfg_path = home / '.config' / 'agent-parity' / 'config.toml'
	cfg_path.parent.mkdir(parents=True, exist_ok=True)
	cfg_path.write_text(f'[mcp]\nclaude_use_cli = {"true" if claude_use_cli else "false"}\n', encoding='utf-8')
	cfg = load_config(home=home)
	return cfg, {a.id: a for a in cfg.agents}


def test_stdio_add_idempotent_remove_and_preserve_unknown_keys(isolated_home: Path) -> None:
	populate_all_agents(isolated_home)
	cfg, agents = _agent_map(isolated_home, claude_use_cli=False)
	buf = io.StringIO()

	assert mcp_set(cfg, 'docs', 'docs-mcp', ['--port', '0'], stream=buf) is True
	# Re-adding the same server replaces it in place without duplicates.
	assert mcp_set(cfg, 'docs', 'docs-mcp', ['serve', '--quiet'], stream=buf) is True

	for agent_id in ('claude', 'codex', 'copilot', 'cursor', 'agy', 'vibe'):
		assert read_servers(agents[agent_id]) == {'old', 'docs'}, agent_id

	claude = json.loads((isolated_home / '.claude.json').read_text(encoding='utf-8'))
	assert claude['numStartups'] == 12
	assert claude['theme'] == 'dark'
	assert claude['mcpServers']['docs'] == {
		'type': 'stdio',
		'command': 'docs-mcp',
		'args': ['serve', '--quiet'],
		'env': {},
	}

	codex = tomllib.loads((isolated_home / '.codex/config.toml').read_text(encoding='utf-8'))
	assert codex['model'] == 'default-model'
	assert codex['projects']['/workspace/demo']['trust_level'] == 'trusted'
	assert codex['mcp_servers']['docs'] == {'command': 'docs-mcp', 'args': ['serve', '--quiet']}

	copilot = json.loads((isolated_home / '.copilot/mcp-config.json').read_text(encoding='utf-8'))
	assert copilot['customSetting'] is True
	assert copilot['mcpServers']['docs'] == {
		'tools': ['*'],
		'type': 'local',
		'command': 'docs-mcp',
		'args': ['serve', '--quiet'],
	}

	cursor = tomllib.loads((isolated_home / '.grok/config.toml').read_text(encoding='utf-8'))
	assert cursor['ui'] == {'theme': 'dark'}
	assert cursor['mcp_servers']['docs'] == {'command': 'docs-mcp', 'args': ['serve', '--quiet']}

	agy = json.loads((isolated_home / '.gemini/config/mcp_config.json').read_text(encoding='utf-8'))
	assert agy['telemetry'] is False
	assert agy['mcpServers']['docs'] == {'command': 'docs-mcp', 'args': ['serve', '--quiet']}

	vibe = tomllib.loads((isolated_home / '.vibe/config.toml').read_text(encoding='utf-8'))
	assert vibe['theme'] == 'auto'
	assert vibe['tools'] == {'allow': True}
	assert len(vibe['mcp_servers']) == 2
	docs_entries = [s for s in vibe['mcp_servers'] if s['name'] == 'docs']
	assert docs_entries == [
		{'name': 'docs', 'transport': 'stdio', 'command': 'docs-mcp', 'args': ['serve', '--quiet']},
	]

	# Remove `old` (including nested sub-tables) and verify unknown keys remain intact.
	assert mcp_set(cfg, 'old', stream=buf) is True
	for agent_id in ('claude', 'codex', 'copilot', 'cursor', 'agy', 'vibe'):
		assert read_servers(agents[agent_id]) == {'docs'}, agent_id

	codex_after = tomllib.loads((isolated_home / '.codex/config.toml').read_text(encoding='utf-8'))
	assert codex_after['model'] == 'default-model'
	assert codex_after['projects']['/workspace/demo']['trust_level'] == 'trusted'
	assert 'old' not in codex_after['mcp_servers']

	vibe_after = tomllib.loads((isolated_home / '.vibe/config.toml').read_text(encoding='utf-8'))
	assert vibe_after['theme'] == 'auto'
	assert vibe_after['tools'] == {'allow': True}
	assert [s['name'] for s in vibe_after['mcp_servers']] == ['docs']


def test_http_url_add_idempotent_and_remove(isolated_home: Path) -> None:
	populate_all_agents(isolated_home)
	cfg, agents = _agent_map(isolated_home, claude_use_cli=False)
	buf = io.StringIO()

	url = 'https://mcp.example.com/v1'
	assert mcp_set(cfg, 'remote', url, stream=buf) is True
	assert mcp_set(cfg, 'remote', url, stream=buf) is True

	claude = json.loads((isolated_home / '.claude.json').read_text(encoding='utf-8'))
	assert claude['mcpServers']['remote'] == {'type': 'http', 'url': url}

	codex = tomllib.loads((isolated_home / '.codex/config.toml').read_text(encoding='utf-8'))
	assert codex['mcp_servers']['remote'] == {'url': url}

	copilot = json.loads((isolated_home / '.copilot/mcp-config.json').read_text(encoding='utf-8'))
	assert copilot['mcpServers']['remote'] == {'tools': ['*'], 'type': 'http', 'url': url}

	cursor = tomllib.loads((isolated_home / '.grok/config.toml').read_text(encoding='utf-8'))
	assert cursor['mcp_servers']['remote'] == {'url': url}

	agy = json.loads((isolated_home / '.gemini/config/mcp_config.json').read_text(encoding='utf-8'))
	assert agy['mcpServers']['remote'] == {'serverUrl': url}

	vibe = tomllib.loads((isolated_home / '.vibe/config.toml').read_text(encoding='utf-8'))
	remote_entries = [s for s in vibe['mcp_servers'] if s['name'] == 'remote']
	assert remote_entries == [
		{
			'name': 'remote',
			'transport': 'streamable-http',
			'url': url,
			'auth': {'type': 'oauth', 'scopes': []},
		},
	]

	assert mcp_set(cfg, 'remote', stream=buf) is True
	for agent_id in ('claude', 'codex', 'copilot', 'cursor', 'agy', 'vibe'):
		assert read_servers(agents[agent_id]) == {'old'}, agent_id


def test_legacy_cursor_mcp_json_cleaned(isolated_home: Path) -> None:
	populate_all_agents(isolated_home)
	legacy = isolated_home / '.cursor' / 'mcp.json'
	legacy.parent.mkdir(parents=True)
	legacy.write_text(
		json.dumps({'mcpServers': {'docs': {'command': 'npx'}, 'keep': {'command': 'other'}}}),
		encoding='utf-8',
	)
	cfg, _ = _agent_map(isolated_home, claude_use_cli=False)
	buf = io.StringIO()

	mcp_set(cfg, 'docs', 'docs-bin', ['mcp'], stream=buf)
	assert set(json.loads(legacy.read_text(encoding='utf-8'))['mcpServers']) == {'keep'}

	mcp_set(cfg, 'docs', stream=buf)
	assert set(json.loads(legacy.read_text(encoding='utf-8'))['mcpServers']) == {'keep'}


def test_remove_nonexistent_leaves_files_and_backups_untouched(isolated_home: Path) -> None:
	populate_all_agents(isolated_home)
	cfg, _ = _agent_map(isolated_home, claude_use_cli=False)
	before = {
		p: p.read_text(encoding='utf-8')
		for p in (
			isolated_home / '.claude.json',
			isolated_home / '.codex/config.toml',
			isolated_home / '.copilot/mcp-config.json',
			isolated_home / '.grok/config.toml',
			isolated_home / '.gemini/config/mcp_config.json',
			isolated_home / '.vibe/config.toml',
		)
	}
	mcp_set(cfg, 'missing-server', stream=io.StringIO())
	for path, expected in before.items():
		assert path.read_text(encoding='utf-8') == expected
	assert not cfg.mcp.state_dir.exists()


def test_atomic_write_creates_backups_and_preserves_permissions(isolated_home: Path) -> None:
	populate_all_agents(isolated_home)
	codex_cfg = isolated_home / '.codex/config.toml'
	codex_cfg.chmod(0o640)
	cfg, _ = _agent_map(isolated_home, claude_use_cli=False)

	mcp_set(cfg, 'docs', 'docs-bin', stream=io.StringIO())

	assert stat.S_IMODE(codex_cfg.stat().st_mode) == 0o640
	backups = list(cfg.mcp.state_dir.glob('*/codex-config.toml'))
	assert len(backups) == 1
	assert 'docs-bin' not in backups[0].read_text(encoding='utf-8')


def test_mcp_ls_reports_parity_missing_and_absent(isolated_home: Path) -> None:
	(isolated_home / '.codex').mkdir()
	(isolated_home / '.codex/config.toml').write_text(
		'[mcp_servers.alpha]\ncommand = "a"\nargs = []\n', encoding='utf-8'
	)
	(isolated_home / '.vibe').mkdir()
	(isolated_home / '.vibe/config.toml').write_text('theme = "auto"\n', encoding='utf-8')

	cfg = load_config(home=isolated_home)
	out = io.StringIO()
	assert mcp_ls(cfg, stream=out) is False
	text = out.getvalue()
	assert 'alpha' in text
	assert '  alpha   -       x      -        -       -    .' in text


def test_mcp_ls_empty_returns_true(isolated_home: Path) -> None:
	cfg = load_config(home=isolated_home)
	out = io.StringIO()
	assert mcp_ls(cfg, stream=out) is True
	assert '  none' in out.getvalue()


def test_uninstalled_agents_are_skipped_without_creating_files(isolated_home: Path) -> None:
	(isolated_home / '.codex').mkdir()
	cfg, _ = _agent_map(isolated_home, claude_use_cli=False)
	out = io.StringIO()
	mcp_set(cfg, 'docs', 'docs-bin', stream=out)

	assert (isolated_home / '.codex/config.toml').is_file()
	assert not (isolated_home / '.claude.json').exists()
	assert not (isolated_home / '.copilot/mcp-config.json').exists()
	assert 'claude: not installed here, skipped' in out.getvalue()


def test_claude_cli_mode_delegates_to_binary(isolated_home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
	stub_dir = isolated_home / 'bin'
	log_file = isolated_home / 'claude.log'
	write_executable(
		stub_dir / 'claude',
		'#!/bin/sh\nprintf "%s\\n" "$*" >> "$HOME/claude.log"\nexit 0\n',
	)
	monkeypatch.setenv('PATH', f'{stub_dir}:/usr/bin:/bin')
	cfg, _ = _agent_map(isolated_home, claude_use_cli=True)

	mcp_set(cfg, 'docs', 'docs-bin', ['--serve'], stream=io.StringIO())
	mcp_set(cfg, 'remote', 'https://mcp.example.com/mcp', stream=io.StringIO())
	mcp_set(cfg, 'docs', stream=io.StringIO())

	assert log_file.read_text(encoding='utf-8').splitlines() == [
		'mcp remove -s user docs',
		'mcp add -s user docs -- docs-bin --serve',
		'mcp remove -s user remote',
		'mcp add -s user --transport http remote https://mcp.example.com/mcp',
		'mcp remove -s user docs',
	]


def test_validation_and_inline_vibe_errors(isolated_home: Path) -> None:
	cfg, _ = _agent_map(isolated_home, claude_use_cli=False)
	for bad_name in ('bad name', 'a.b', 'a/b', ''):
		with pytest.raises(McpError):
			mcp_set(cfg, bad_name, 'cmd', stream=io.StringIO())

	with pytest.raises(McpError):
		mcp_set(cfg, 'remote', 'https://example.com/mcp', ['--extra'], stream=io.StringIO())

	with pytest.raises(McpError, match='inline mcp_servers'):
		edit_toml('vibe_toml', 'mcp_servers = []\n', 'docs', 'docs-bin', [])


def test_quoted_codex_header_replaced_cleanly() -> None:
	raw = '[mcp_servers."my-srv"]\ncommand = "old"\nargs = []\n\n[other]\nk = 1\n'
	updated = edit_toml('codex_toml', raw, 'my-srv', 'new', ['--x'])
	parsed = tomllib.loads(updated)
	assert parsed['other'] == {'k': 1}
	assert parsed['mcp_servers']['my-srv'] == {'command': 'new', 'args': ['--x']}


def test_mcp_install_and_refresh(isolated_home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
	stub_dir = isolated_home / 'bin'
	write_executable(
		stub_dir / 'npm',
		'#!/bin/sh\n'
		'printf "%s\\n" "$*" >> "$HOME/npm.log"\n'
		'for arg in "$@"; do\n'
		'  case "$arg" in\n'
		'    *@latest)\n'
		'      pkg=${arg%@latest}\n'
		'      mkdir -p "$HOME/.local/lib/node_modules/$pkg"\n'
		'      printf \'{"version": "2.3.4"}\\n\' > "$HOME/.local/lib/node_modules/$pkg/package.json"\n'
		'      ;;\n'
		'  esac\n'
		'done\n',
	)
	monkeypatch.setenv('PATH', f'{stub_dir}:/usr/bin:/bin')
	cfg = load_config(home=isolated_home)

	# Nothing installed yet: npm is not called.
	out = io.StringIO()
	assert mcp_install(cfg, (), stream=out) == 0
	assert not (isolated_home / 'npm.log').exists()
	assert 'nothing to refresh' in out.getvalue()

	# Install unscoped and scoped packages.
	out = io.StringIO()
	assert mcp_install(cfg, ('example-mcp', '@acme/tools-mcp'), stream=out) == 0
	assert 'example-mcp@2.3.4' in out.getvalue()
	assert '@acme/tools-mcp@2.3.4' in out.getvalue()

	# Refresh existing packages, but not a linked local one.
	(isolated_home / 'src').mkdir()
	(isolated_home / '.local/lib/node_modules/linked-mcp').symlink_to(isolated_home / 'src')
	assert mcp_install(cfg, (), stream=io.StringIO()) == 0

	prefix = isolated_home / '.local'
	base = f'install --global --prefix {prefix} --no-fund --no-audit'
	assert (isolated_home / 'npm.log').read_text(encoding='utf-8').splitlines() == [
		f'{base} example-mcp@latest @acme/tools-mcp@latest',
		f'{base} @acme/tools-mcp@latest example-mcp@latest',
	]

	for bad in ('example-mcp@1.0.0', '../escape', ''):
		with pytest.raises(McpError):
			mcp_install(cfg, (bad,), stream=io.StringIO())


def test_add_and_remove_from_blank_config_dirs(isolated_home: Path) -> None:
	for rel in ('.claude', '.codex', '.copilot', '.grok', '.gemini/config', '.vibe'):
		(isolated_home / rel).mkdir(parents=True)
	cfg, agents = _agent_map(isolated_home, claude_use_cli=False)

	assert mcp_set(cfg, 'solo', 'solo-mcp', ['--stdio'], stream=io.StringIO()) is True
	for agent_id in ('claude', 'codex', 'copilot', 'cursor', 'agy', 'vibe'):
		assert read_servers(agents[agent_id]) == {'solo'}, agent_id

	assert mcp_set(cfg, 'solo', stream=io.StringIO()) is True
	for agent_id in ('claude', 'codex', 'copilot', 'cursor', 'agy', 'vibe'):
		assert read_servers(agents[agent_id]) == set(), agent_id


def test_two_runs_in_one_second_keep_the_original_backup(isolated_home: Path) -> None:
	populate_all_agents(isolated_home)
	cfg, _ = _agent_map(isolated_home)
	original = (isolated_home / '.codex/config.toml').read_text(encoding='utf-8')
	mcp_set(cfg, 'old', stream=io.StringIO())
	mcp_set(cfg, 'docs', 'docs-mcp', stream=io.StringIO())
	backups = list(cfg.mcp.state_dir.rglob('codex-config.toml'))
	assert len(backups) == 2
	assert original in [b.read_text(encoding='utf-8') for b in backups]
	assert all(stat.S_IMODE(b.parent.stat().st_mode) == 0o700 for b in backups)


def test_symlinked_config_stays_a_symlink(isolated_home: Path) -> None:
	populate_all_agents(isolated_home)
	cfg, _ = _agent_map(isolated_home)
	link = isolated_home / '.codex/config.toml'
	real = isolated_home / 'dotfiles/codex.toml'
	real.parent.mkdir()
	link.rename(real)
	link.symlink_to(real)
	mcp_set(cfg, 'docs', 'docs-mcp', stream=io.StringIO())
	assert link.is_symlink()
	assert '[mcp_servers.docs]' in real.read_text(encoding='utf-8')


@pytest.mark.parametrize(
	('rel', 'text'),
	[
		('.vibe/config.toml', 'mcp_servers = []\n'),
		('.copilot/mcp-config.json', '{ // comment\n}'),
		('.codex/config.toml', '[mcp_servers]\ndocs = { command = "x" }\n'),
	],
)
def test_config_that_cannot_be_edited_changes_nothing(
	isolated_home: Path, monkeypatch: pytest.MonkeyPatch, rel: str, text: str
) -> None:
	populate_all_agents(isolated_home)
	log = isolated_home / 'claude.log'
	write_executable(isolated_home / 'bin/claude', f'#!/bin/sh\necho "$@" >> "{log}"\n')
	monkeypatch.setenv('PATH', f'{isolated_home}/bin:/usr/bin:/bin')
	cfg, agents = _agent_map(isolated_home, claude_use_cli=True)
	(isolated_home / rel).write_text(text, encoding='utf-8')
	before = {a.id: a.config_path.read_text(encoding='utf-8') for a in agents.values()}
	for target in ('docs-mcp', None):
		with pytest.raises(McpError, match='nothing was changed'):
			mcp_set(cfg, 'docs', target, stream=io.StringIO())
	assert {a.id: a.config_path.read_text(encoding='utf-8') for a in agents.values()} == before
	assert not log.exists()


def test_failed_claude_add_keeps_a_backup(isolated_home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
	populate_all_agents(isolated_home)
	write_executable(isolated_home / 'bin/claude', '#!/bin/sh\n[ "$2" = add ] && echo boom >&2 && exit 1\nexit 0\n')
	monkeypatch.setenv('PATH', f'{isolated_home}/bin:/usr/bin:/bin')
	cfg, _ = _agent_map(isolated_home, claude_use_cli=True)
	with pytest.raises(McpError, match=r'boom .*before this run'):
		mcp_set(cfg, 'old', 'new-bin', stream=io.StringIO())
	(backup,) = cfg.mcp.state_dir.rglob('claude-claude.json')
	assert 'old-bin' in backup.read_text(encoding='utf-8')
	assert 'old-bin' in (isolated_home / '.codex/config.toml').read_text(encoding='utf-8')


def test_comment_above_the_next_table_survives_a_removal() -> None:
	codex = '# server\n[mcp_servers.old]\ncommand = "c"\n\n# note about b\n[b]\nx = 1\n'
	assert edit_toml('codex_toml', codex, 'old', None, ()) == '# note about b\n[b]\nx = 1\n'
	vibe = '# server\n[[mcp_servers]]\nname = "old"\n\n# note about b\n[b]\nx = 1\n'
	assert edit_toml('vibe_toml', vibe, 'old', None, ()) == '# note about b\n[b]\nx = 1\n'

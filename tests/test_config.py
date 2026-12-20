"""Tests for configuration loading, defaults, overrides and validation."""

from __future__ import annotations

from pathlib import Path

import pytest

from agent_parity.config import ConfigError, load_config


def test_defaults_without_config_file(isolated_home: Path) -> None:
	cfg = load_config(home=isolated_home)
	assert cfg.config_path is None
	assert cfg.include_local is True
	assert cfg.local_name == 'local'
	assert len(cfg.hosts) == 1
	assert cfg.hosts[0].name == 'local'
	assert cfg.hosts[0].is_local is True
	assert cfg.mcp.claude_use_cli is True
	assert cfg.mcp.npm_prefix == isolated_home / '.local'
	assert cfg.mcp.state_dir == isolated_home / '.local' / 'state' / 'agent-parity'
	assert [a.id for a in cfg.agents] == ['claude', 'codex', 'copilot', 'cursor', 'agy', 'vibe']
	assert cfg.rules.check_command is None
	assert cfg.probe.prompt is None


def test_load_full_config_file(isolated_home: Path) -> None:
	cfg_file = isolated_home / '.config' / 'agent-parity' / 'config.toml'
	cfg_file.parent.mkdir(parents=True)
	cfg_file.write_text(
		'include_local = true\n'
		'local_name = "workstation"\n'
		'shell_init = "export PATH=$HOME/.local/bin:$PATH"\n\n'
		'[mcp]\n'
		'claude_use_cli = false\n'
		'npm_prefix = "~/custom-local"\n'
		'state_dir = "~/state/ap"\n\n'
		'[update]\n'
		'self_update_agents = ["claude", "agy"]\n'
		'npm_global = false\n'
		'uv_tools = true\n'
		'refresh_mcp_packages = false\n'
		'extra_commands = ["echo extra"]\n\n'
		'[rules]\n'
		'check_command = ["rules-sync", "--check"]\n\n'
		'[probe]\n'
		'prompt = "Say ready."\n'
		'expect = ["ready"]\n'
		'env = { QUIET = "1" }\n\n'
		'[agents.cursor]\n'
		'binary = "agent"\n'
		'config_path = "~/.cursor/mcp.json"\n'
		'legacy_config_path = ""\n'
		'probe_args = ["-p"]\n\n'
		'[[hosts]]\n'
		'name = "server"\n'
		'ssh = "ops@server"\n'
		'ssh_options = ["-o", "BatchMode=yes", "-p", "2222"]\n'
		'extra_update_commands = ["echo server-extra"]\n\n'
		'[[hosts]]\n'
		'name = "sandbox"\n'
		'command = ["runner", "sandbox", "bash", "-s"]\n'
		'desktop_command = ["runner", "sandbox", "-d", "bash", "-s"]\n',
		encoding='utf-8',
	)

	cfg = load_config(home=isolated_home)
	assert cfg.config_path == cfg_file
	assert [h.name for h in cfg.hosts] == ['workstation', 'server', 'sandbox']
	assert cfg.hosts[0].is_local is True
	assert cfg.hosts[1].ssh == 'ops@server'
	assert cfg.hosts[1].ssh_options == ('-o', 'BatchMode=yes', '-p', '2222')
	assert cfg.hosts[1].extra_update_commands == ('echo server-extra',)
	assert cfg.hosts[2].command == ('runner', 'sandbox', 'bash', '-s')
	assert cfg.hosts[2].desktop_command == ('runner', 'sandbox', '-d', 'bash', '-s')

	assert cfg.mcp.claude_use_cli is False
	assert cfg.mcp.npm_prefix == isolated_home / 'custom-local'
	assert cfg.mcp.state_dir == isolated_home / 'state' / 'ap'
	assert cfg.update.self_update_agents == ('claude', 'agy')
	assert cfg.update.npm_global is False
	assert cfg.update.refresh_mcp_packages is False
	assert cfg.rules.check_command == ('rules-sync', '--check')
	assert cfg.probe.prompt == 'Say ready.'
	assert cfg.probe.expect == ('ready',)
	assert cfg.probe.env == {'QUIET': '1'}

	cursor = next(a for a in cfg.agents if a.id == 'cursor')
	assert cursor.binary == 'agent'
	assert cursor.config_path == isolated_home / '.cursor' / 'mcp.json'
	assert cursor.legacy_config_path is None
	assert cursor.probe_args == ('-p',)


def test_env_overrides(isolated_home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
	custom = isolated_home / 'alt.toml'
	custom.write_text('[[hosts]]\nname = "box"\nssh = "box.internal"\n', encoding='utf-8')
	monkeypatch.setenv('AGENT_PARITY_CONFIG', str(custom))
	monkeypatch.setenv('AGENT_PARITY_HOSTS', 'local,box,adhoc')
	monkeypatch.setenv('AGENT_PARITY_NPM_PREFIX', '~/env-prefix')
	monkeypatch.setenv('AGENT_PARITY_CLAUDE_CLI', 'false')

	cfg = load_config(home=isolated_home)
	assert cfg.config_path == custom
	assert [(h.name, h.is_local, h.ssh) for h in cfg.hosts] == [
		('local', True, None),
		('box', False, 'box.internal'),
		('adhoc', False, 'adhoc'),
	]
	assert cfg.mcp.npm_prefix == isolated_home / 'env-prefix'
	assert cfg.mcp.claude_use_cli is False


def test_invalid_configs_raise_config_error(isolated_home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
	with pytest.raises(ConfigError, match='not found'):
		load_config(isolated_home / 'missing.toml', home=isolated_home)

	bad = isolated_home / 'bad.toml'

	bad.write_text('not = [valid\n', encoding='utf-8')
	with pytest.raises(ConfigError, match='failed to read'):
		load_config(bad, home=isolated_home)

	bad.write_text('include_local = false\n', encoding='utf-8')
	with pytest.raises(ConfigError, match='no hosts configured'):
		load_config(bad, home=isolated_home)

	bad.write_text('[[hosts]]\nname = "a"\n', encoding='utf-8')
	with pytest.raises(ConfigError, match='must set ssh or command'):
		load_config(bad, home=isolated_home)

	bad.write_text('[[hosts]]\nname = "a"\nssh = "a"\n[[hosts]]\nname = "a"\nssh = "b"\n', encoding='utf-8')
	with pytest.raises(ConfigError, match='duplicate host name'):
		load_config(bad, home=isolated_home)

	bad.write_text('[agents.unknown]\nbinary = "x"\n', encoding='utf-8')
	with pytest.raises(ConfigError, match='unknown agent'):
		load_config(bad, home=isolated_home)

	bad.write_text('[probe]\nexpect = ["[unclosed"]\n', encoding='utf-8')
	with pytest.raises(ConfigError, match='invalid regex'):
		load_config(bad, home=isolated_home)

	monkeypatch.setenv('AGENT_PARITY_CLAUDE_CLI', 'maybe')
	with pytest.raises(ConfigError, match='must be a boolean'):
		load_config(home=isolated_home)

"""Tests for status, update, probe and CLI dispatch against temporary stubs."""

from __future__ import annotations

import io
import tomllib
from pathlib import Path

import pytest

from agent_parity.cli import main
from agent_parity.config import ConfigError, load_config
from agent_parity.hosts import run_probe, run_status, run_update
from tests.helpers import populate_all_agents, write_executable


def _make_stub_agents(bin_dir: Path, versions: dict[str, str], probe_reply: str = 'OK READY') -> None:
	for binary, ver in versions.items():
		write_executable(
			bin_dir / binary,
			'#!/bin/sh\n'
			'case "$1" in\n'
			f'  --version) echo "{binary} {ver}" ;;\n'
			f'  update) echo "updated {binary}" >> "$HOME/update.log" ;;\n'
			f'  *) echo "{probe_reply}" ;;\n'
			'esac\n',
		)


def test_local_status_and_rules_check(isolated_home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
	populate_all_agents(isolated_home)
	stub_bin = isolated_home / 'stubbin'
	_make_stub_agents(
		stub_bin,
		{
			'claude': '2.1.12',
			'codex': '0.48.0',
			'copilot': '0.0.402',
			'cursor-agent': '2.0.5',
			'agy': '1.18.0',
			'vibe': '1.4.2',
		},
	)
	rules_ok = write_executable(stub_bin / 'rules-ok', '#!/bin/sh\nexit 0\n')
	rules_bad = write_executable(stub_bin / 'rules-bad', '#!/bin/sh\necho "stale rules"\nexit 1\n')
	monkeypatch.setenv('PATH', f'{stub_bin}:/usr/bin:/bin')

	cfg_file = isolated_home / '.config' / 'agent-parity' / 'config.toml'
	cfg_file.parent.mkdir(parents=True)
	cfg_file.write_text(
		f'shell_init = ""\n[rules]\ncheck_command = ["{rules_ok}"]\n',
		encoding='utf-8',
	)

	buf = io.StringIO()
	assert run_status(load_config(home=isolated_home), stream=buf) is True
	text = buf.getvalue()
	assert 'local' in text
	assert '2.1.12' in text
	assert '0.48.0' in text
	assert 'rules: ok' in text

	cfg_file.write_text(
		f'shell_init = ""\n[rules]\ncheck_command = ["{rules_bad}"]\n',
		encoding='utf-8',
	)
	buf = io.StringIO()
	assert run_status(load_config(home=isolated_home), stream=buf) is False
	assert 'rules: out of sync' in buf.getvalue()
	assert 'stale rules' in buf.getvalue()


def test_multi_host_status_detects_mismatch_and_unreachable(
	isolated_home: Path,
	monkeypatch: pytest.MonkeyPatch,
) -> None:
	bin_a = isolated_home / 'bin_a'
	bin_b = isolated_home / 'bin_b'
	_make_stub_agents(bin_a, {'claude': '2.1.12', 'codex': '0.48.0'})
	_make_stub_agents(bin_b, {'claude': '2.1.12', 'codex': '0.47.0'})

	runner_b = write_executable(
		isolated_home / 'runner_b',
		f'#!/bin/sh\nPATH="{bin_b}:/usr/bin:/bin" exec bash -s\n',
	)
	runner_fail = write_executable(isolated_home / 'runner_fail', '#!/bin/sh\nexit 255\n')
	monkeypatch.setenv('PATH', f'{bin_a}:/usr/bin:/bin')

	cfg_file = isolated_home / '.config' / 'agent-parity' / 'config.toml'
	cfg_file.parent.mkdir(parents=True)
	cfg_file.write_text(
		'shell_init = ""\n'
		'[[hosts]]\n'
		'name = "remote"\n'
		f'command = ["{runner_b}"]\n'
		'[[hosts]]\n'
		'name = "offline"\n'
		f'command = ["{runner_fail}"]\n',
		encoding='utf-8',
	)

	cfg = load_config(home=isolated_home)
	buf = io.StringIO()
	assert run_status(cfg, ('local', 'remote'), stream=buf) is False
	assert 'differs: codex' in buf.getvalue()

	buf = io.StringIO()
	assert run_status(cfg, ('local', 'offline'), stream=buf) is False
	assert 'unreachable' in buf.getvalue()


def test_status_tells_a_broken_agent_from_a_missing_one(isolated_home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
	stub_bin = isolated_home / 'stubbin'
	write_executable(stub_bin / 'codex', '#!/bin/sh\necho "cannot start" >&2\nexit 1\n')
	monkeypatch.setenv('PATH', f'{stub_bin}:/usr/bin:/bin')
	cfg_file = isolated_home / '.config' / 'agent-parity' / 'config.toml'
	cfg_file.parent.mkdir(parents=True)
	cfg_file.write_text('shell_init = ""\n[rules]\ncheck_command = ["no-such-command"]\n', encoding='utf-8')

	buf = io.StringIO()
	with pytest.raises(ConfigError, match='no-such-command'):
		run_status(load_config(home=isolated_home), stream=buf)
	row = next(line.split() for line in buf.getvalue().splitlines() if line.split()[0] == 'local')
	assert row == ['local', '-', 'error', '-', '-', '-', '-']


def test_update_runs_tools_self_updaters_and_extra_commands(
	isolated_home: Path,
	monkeypatch: pytest.MonkeyPatch,
) -> None:
	stub_bin = isolated_home / 'stubbin'
	_make_stub_agents(stub_bin, {'claude': '2.1.12', 'agy': '1.18.0'})
	write_executable(stub_bin / 'npm', '#!/bin/sh\necho "npm $*" >> "$HOME/update.log"\n')
	# Reads stdin, as some CLIs do: the script itself must not be there to read.
	write_executable(stub_bin / 'uv', '#!/bin/sh\ncat > /dev/null\necho "uv $*" >> "$HOME/update.log"\n')
	monkeypatch.setenv('PATH', f'{stub_bin}:/usr/bin:/bin')

	cfg_file = isolated_home / '.config' / 'agent-parity' / 'config.toml'
	cfg_file.parent.mkdir(parents=True)
	cfg_file.write_text(
		'shell_init = ""\n[update]\nextra_commands = ["echo custom-step >> \\"$HOME/update.log\\""]\n',
		encoding='utf-8',
	)

	buf = io.StringIO()
	assert run_update(load_config(home=isolated_home), stream=buf) is True
	assert 'local: ok' in buf.getvalue()
	log = (isolated_home / 'update.log').read_text(encoding='utf-8').splitlines()
	assert 'npm update -g' in log
	assert 'uv tool upgrade --all' in log
	assert 'custom-step' in log
	assert 'updated claude' in log
	assert 'updated agy' in log


def test_probe_matches_and_reports_failures(isolated_home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
	stub_bin = isolated_home / 'stubbin'
	_make_stub_agents(
		stub_bin,
		{
			'claude': '2.1.12',
			'codex': '0.48.0',
			'copilot': '0.0.402',
			'cursor-agent': '2.0.5',
			'agy': '1.18.0',
			'vibe': '1.4.2',
		},
		probe_reply='TOKEN-ALPHA ready',
	)
	monkeypatch.setenv('PATH', f'{stub_bin}:/usr/bin:/bin')

	cfg_file = isolated_home / '.config' / 'agent-parity' / 'config.toml'
	cfg_file.parent.mkdir(parents=True)
	cfg_file.write_text('shell_init = ""\n', encoding='utf-8')
	cfg = load_config(home=isolated_home)

	with pytest.raises(ConfigError, match='probe requires a prompt'):
		run_probe(cfg, stream=io.StringIO())

	buf = io.StringIO()
	assert run_probe(cfg, prompt='Report token.', expect=['TOKEN-ALPHA', 'ready'], stream=buf) is True
	assert '  ok claude: TOKEN-ALPHA ready' in buf.getvalue()

	buf = io.StringIO()
	assert run_probe(cfg, prompt='Report token.', expect=['MISSING'], stream=buf) is False
	assert '  ?? claude: TOKEN-ALPHA ready' in buf.getvalue()


def test_cli_entry_points_and_flag_forwarding(
	isolated_home: Path,
	monkeypatch: pytest.MonkeyPatch,
	capsys: pytest.CaptureFixture[str],
) -> None:
	populate_all_agents(isolated_home)
	monkeypatch.setenv('AGENT_PARITY_CLAUDE_CLI', 'false')

	assert main([]) == 0
	assert 'usage: agent-parity' in capsys.readouterr().out

	assert main(['mcp']) == 0
	assert 'usage: agent-parity mcp' in capsys.readouterr().out

	with pytest.raises(SystemExit) as exc:
		main(['--version'])
	assert exc.value.code == 0
	assert 'agent-parity ' in capsys.readouterr().out

	# Flags like -y after CMD must pass through to the registered command args.
	assert main(['mcp', 'add', 'demo', 'npx', '-y', '@example/demo@latest', 'mcp']) == 0
	out = capsys.readouterr().out
	assert 'demo' in out
	codex = tomllib.loads((isolated_home / '.codex/config.toml').read_text(encoding='utf-8'))
	assert codex['mcp_servers']['demo'] == {'command': 'npx', 'args': ['-y', '@example/demo@latest', 'mcp']}

	assert main(['mcp', 'ls']) == 0
	assert main(['mcp', 'rm', 'demo']) == 0
	assert main(['status', 'no-such-host']) == 2
	assert 'unknown host' in capsys.readouterr().err


def test_ssh_host_invokes_ssh_with_options(isolated_home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
	stub_bin = isolated_home / 'stubbin'
	write_executable(
		stub_bin / 'ssh',
		'#!/bin/sh\n'
		'printf "%s\\n" "$*" > "$HOME/ssh.args"\n'
		'printf "claude 2.1.12\\ncodex 0.48.0\\ncopilot 0.0.402\\ncursor-agent 2.0.5\\nagy 1.18.0\\nvibe 1.4.2\\n"\n',
	)
	monkeypatch.setenv('PATH', f'{stub_bin}:/usr/bin:/bin')

	cfg_file = isolated_home / '.config' / 'agent-parity' / 'config.toml'
	cfg_file.parent.mkdir(parents=True)
	cfg_file.write_text(
		'include_local = false\n'
		'[[hosts]]\n'
		'name = "devbox"\n'
		'ssh = "dev@devbox"\n'
		'ssh_options = ["-o", "BatchMode=yes", "-p", "2222"]\n',
		encoding='utf-8',
	)

	buf = io.StringIO()
	assert run_status(load_config(home=isolated_home), stream=buf) is True
	assert 'devbox' in buf.getvalue()
	assert (isolated_home / 'ssh.args').read_text(encoding='utf-8').strip() == (
		'-o BatchMode=yes -p 2222 dev@devbox bash -s'
	)

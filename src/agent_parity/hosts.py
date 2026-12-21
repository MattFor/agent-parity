"""Local and remote host execution for status, update and probe commands."""

from __future__ import annotations

import re
import shlex
import subprocess
import sys
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from typing import TextIO

from .config import Config, ConfigError, HostConfig
from .mcp import discover_installed_npm_packages, format_table, mcp_install, mcp_ls


def select_hosts(config: Config, names: Sequence[str]) -> list[HostConfig]:
	"""Return requested hosts in order, or all configured hosts when `names` is empty."""
	if not names:
		return list(config.hosts)
	by_name = {host.name: host for host in config.hosts}
	unknown = [name for name in names if name not in by_name]
	if unknown:
		available = ', '.join(by_name)
		bad = ', '.join(unknown)
		raise ConfigError(f'unknown host(s): {bad} (configured: {available})')
	seen: set[str] = set()
	selected: list[HostConfig] = []
	for name in names:
		if name not in seen:
			seen.add(name)
			selected.append(by_name[name])
	return selected


def run_host_script(
	host: HostConfig,
	script: str,
	timeout: int,
	*,
	desktop: bool = False,
) -> tuple[int, str]:
	"""Run a bash script on a local or remote host and return (returncode, stdout)."""
	if host.is_local:
		argv = ['bash', '-s']
	elif desktop and host.desktop_command:
		argv = list(host.desktop_command)
	elif host.command:
		argv = list(host.command)
	elif host.ssh:
		argv = ['ssh', *host.ssh_options, host.ssh, 'bash -s']
	else:
		raise ConfigError(f'host {host.name!r} has neither ssh nor command configured')

	try:
		# Grouped, so bash reads all of it before it runs any: a command that reads stdin cannot eat the lines below it.
		res = subprocess.run(
			argv,
			input=f'{{\n{script}\n}} </dev/null\n',
			capture_output=True,
			text=True,
			timeout=timeout,
			check=False,
		)
		return res.returncode, res.stdout
	except subprocess.TimeoutExpired:
		return 124, ''
	except FileNotFoundError:
		return 127, ''


def _run_parallel(
	hosts: Sequence[HostConfig],
	script_for: dict[str, str],
	timeout: int,
	*,
	desktop: bool = False,
) -> dict[str, tuple[int, str]]:
	if len(hosts) == 1:
		h = hosts[0]
		return {h.name: run_host_script(h, script_for[h.name], timeout, desktop=desktop)}
	with ThreadPoolExecutor(max_workers=len(hosts)) as pool:
		results = pool.map(
			lambda h: run_host_script(h, script_for[h.name], timeout, desktop=desktop),
			hosts,
		)
		return {h.name: result for h, result in zip(hosts, results, strict=True)}


def build_versions_script(config: Config, host: HostConfig) -> str:
	init = host.shell_init if host.shell_init is not None else config.shell_init
	binaries = ' '.join(shlex.quote(agent.binary) for agent in config.agents)
	return (
		f'{init}\n'
		f'for _b in {binaries}; do\n'
		'	if ! command -v "$_b" >/dev/null 2>&1; then\n'
		'		printf "%s -\\n" "$_b"\n'
		'		continue\n'
		'	fi\n'
		'	if command -v timeout >/dev/null 2>&1; then\n'
		'		_out=$(timeout 90 "$_b" --version 2>&1 || true)\n'
		'	else\n'
		'		_out=$("$_b" --version 2>&1 || true)\n'
		'	fi\n'
		'	_v=$(printf "%s\\n" "$_out" | grep -oE \'[0-9]+\\.[0-9]+\\.[0-9]+(-[0-9A-Za-z.]+)?\' | head -1)\n'
		'	printf "%s %s\\n" "$_b" "${_v:-error}"\n'
		'done\n'
	)


def build_update_script(config: Config, host: HostConfig) -> str:
	init = host.shell_init if host.shell_init is not None else config.shell_init
	lines = [init]
	if config.update.npm_global:
		lines.append(
			'if command -v npm >/dev/null 2>&1; then\n'
			'	npm update -g >/dev/null 2>&1 || echo "npm update -g failed"\n'
			'fi'
		)
	if config.update.uv_tools:
		lines.append(
			'if command -v uv >/dev/null 2>&1; then\n'
			'	uv tool upgrade --all >/dev/null 2>&1 || echo "uv tool upgrade failed"\n'
			'fi'
		)
	for extra in (*config.update.extra_commands, *host.extra_update_commands):
		lines.append(extra)
	if config.update.self_update_agents:
		bins = ' '.join(shlex.quote(b) for b in config.update.self_update_agents)
		lines.append(
			f'for _b in {bins}; do\n'
			'	command -v "$_b" >/dev/null 2>&1 || continue\n'
			'	if command -v timeout >/dev/null 2>&1; then\n'
			'		timeout 1200 "$_b" update >/dev/null 2>&1 || echo "$_b update failed (exit $?)"\n'
			'	else\n'
			'		"$_b" update >/dev/null 2>&1 || echo "$_b update failed (exit $?)"\n'
			'	fi\n'
			'done'
		)
	return '\n'.join(lines) + '\n'


def build_probe_script(config: Config, host: HostConfig, prompt: str) -> str:
	init = host.shell_init if host.shell_init is not None else config.shell_init
	env_parts = ['PULSE_SINK=null']
	for key, val in sorted(config.probe.env.items()):
		env_parts.append(f'{key}={shlex.quote(val)}')
	env_line = 'export ' + ' '.join(env_parts)

	lines = [
		init,
		env_line,
		f'_q={shlex.quote(prompt)}',
		'_d="${XDG_CACHE_HOME:-$HOME/.cache}/agent-parity-probe.$$"',
		'mkdir -p "$_d"',
		'trap \'rm -rf "$_d"\' EXIT',
		'cd "$_d"',
	]
	for agent in config.agents:
		b = shlex.quote(agent.binary)
		cmd_parts = ' '.join(shlex.quote(part) for part in (agent.binary, *agent.probe_args))
		lines.append(
			f'if ! command -v {b} >/dev/null 2>&1; then\n'
			f'	printf "%s: not installed\\n" {b}\n'
			'else\n'
			'	if command -v timeout >/dev/null 2>&1; then\n'
			f'		_ans=$(timeout 300 {cmd_parts} "$_q" < /dev/null 2>&1 || true)\n'
			'	else\n'
			f'		_ans=$({cmd_parts} "$_q" < /dev/null 2>&1 || true)\n'
			'	fi\n'
			'	_line=$(printf "%s\\n" "$_ans" | grep -vE \'^\\s*$|^ *(Changes|AI Credits|Resume) \' | tail -1 | cut -c1-120)\n'
			f'	printf "%s: %s\\n" {b} "${{_line:-no output}}"\n'
			'fi'
		)
	return '\n'.join(lines) + '\n'


def check_versions(config: Config, hosts: Sequence[HostConfig], *, stream: TextIO | None = None) -> bool:
	"""Check agent CLI versions across hosts and print the version table."""
	out_stream = stream if stream is not None else sys.stdout
	scripts = {h.name: build_versions_script(config, h) for h in hosts}
	results = _run_parallel(hosts, scripts, timeout=900)

	binaries = [agent.binary for agent in config.agents]
	rows: list[list[str]] = [['machine', *binaries]]
	unreachable = False
	for host in hosts:
		rc, out = results[host.name]
		got = dict(line.split(' ', 1) for line in out.splitlines() if ' ' in line)
		if got:
			rows.append([host.name, *(got.get(b, '-') for b in binaries)])
		else:
			unreachable = True
			label = 'unreachable' if rc != 0 else '-'
			rows.append([host.name, label, *([''] * (len(binaries) - 1))])

	print('versions:', file=out_stream)
	for line in format_table(rows):
		print(line, file=out_stream)

	differs = [
		binary
		for idx, binary in enumerate(binaries, 1)
		if len({row[idx] for row in rows[1:] if row[idx] not in ('', 'unreachable')}) > 1
	]
	if differs:
		print('  differs: ' + ', '.join(differs) + ' (run agent-parity update to align)', file=out_stream)

	return not differs and not unreachable


def run_status(config: Config, host_names: Sequence[str] = (), *, stream: TextIO | None = None) -> bool:
	"""Print agent versions across hosts, local MCP servers and optional rules status."""
	out_stream = stream if stream is not None else sys.stdout
	hosts = select_hosts(config, host_names)
	versions_ok = check_versions(config, hosts, stream=out_stream)
	mcp_ok = mcp_ls(config, stream=out_stream)
	rules_ok = True

	if config.rules.check_command:
		try:
			res = subprocess.run(list(config.rules.check_command), capture_output=True, text=True, check=False)
		except OSError as exc:
			raise ConfigError(f'rules.check_command failed to start: {exc}') from exc
		if res.returncode == 0:
			print('rules: ok', file=out_stream)
		else:
			rules_ok = False
			detail = (res.stdout or res.stderr).strip()
			msg = f'rules: out of sync\n{detail}' if detail else 'rules: out of sync'
			print(msg, file=out_stream)

	return versions_ok and mcp_ok and rules_ok


def run_update(config: Config, host_names: Sequence[str] = (), *, stream: TextIO | None = None) -> bool:
	"""Update agent CLIs on the selected hosts, refresh local npm MCP packages, then print status."""
	out_stream = stream if stream is not None else sys.stdout
	hosts = select_hosts(config, host_names)
	scripts = {h.name: build_update_script(config, h) for h in hosts}
	results = _run_parallel(hosts, scripts, timeout=2400)

	had_error = False
	print('update:', file=out_stream)
	for host in hosts:
		rc, out = results[host.name]
		msg = out.strip().replace('\n', '; ') or ('unreachable or timed out' if rc else 'ok')
		if msg != 'ok':
			had_error = True
		print(f'  {host.name}: {msg}', file=out_stream)

	if (
		config.update.refresh_mcp_packages
		and any(h.is_local for h in hosts)
		and discover_installed_npm_packages(config.mcp.npm_prefix)
		and mcp_install(config, (), stream=out_stream) != 0
	):
		had_error = True

	status_ok = run_status(config, host_names, stream=out_stream)
	return status_ok and not had_error


def run_probe(
	config: Config,
	host_names: Sequence[str] = (),
	*,
	prompt: str | None = None,
	expect: Sequence[str] | None = None,
	stream: TextIO | None = None,
) -> bool:
	"""Send a prompt to each agent on the selected hosts and verify expected patterns."""
	out_stream = stream if stream is not None else sys.stdout
	effective_prompt = prompt if prompt is not None else config.probe.prompt
	if not effective_prompt:
		raise ConfigError('probe requires a prompt: pass --prompt or set [probe] prompt in config.toml')

	raw_patterns = tuple(expect) if expect else config.probe.expect
	compiled: list[re.Pattern[str]] = []
	for pattern in raw_patterns:
		try:
			compiled.append(re.compile(pattern))
		except re.error as exc:
			raise ConfigError(f'invalid --expect regex ({pattern!r}): {exc}') from exc

	hosts = select_hosts(config, host_names)
	scripts = {h.name: build_probe_script(config, h, effective_prompt) for h in hosts}
	results = _run_parallel(hosts, scripts, timeout=2400, desktop=True)

	all_ok = True
	for host in hosts:
		rc, out = results[host.name]
		print(f'{host.name}:', file=out_stream)
		lines = out.strip().splitlines()
		if not lines:
			all_ok = False
			print('  ?? unreachable or timed out', file=out_stream)
			continue
		for line in lines:
			if compiled:
				good = all(pat.search(line) for pat in compiled)
			else:
				good = rc == 0 and not line.endswith(': not installed') and not line.endswith(': no output')
			all_ok = all_ok and good
			prefix = 'ok ' if good else '?? '
			print(f'  {prefix}{line}', file=out_stream)

	return all_ok

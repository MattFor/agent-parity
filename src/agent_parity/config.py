"""Configuration loading from XDG config files and environment variables."""

from __future__ import annotations

import os
import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .agents import DEFAULT_AGENTS, DEFAULT_AGENTS_BY_ID, DEFAULT_SELF_UPDATE_AGENTS, ConfigFormat

DEFAULT_SSH_OPTIONS: tuple[str, ...] = ('-o', 'BatchMode=yes', '-o', 'ConnectTimeout=15')

DEFAULT_SHELL_INIT = """export PATH="$HOME/.local/bin:$PATH"
for _ap_nvm in "${NVM_DIR:-$HOME/.nvm}/nvm.sh" "${XDG_CONFIG_HOME:-$HOME/.config}/nvm/nvm.sh"; do
	if [ -s "$_ap_nvm" ]; then
		. "$_ap_nvm"
		nvm use default >/dev/null 2>&1 || true
		break
	fi
done"""


class ConfigError(Exception):
	"""Raised when configuration or CLI target selection is invalid."""


@dataclass(frozen=True)
class HostConfig:
	name: str
	is_local: bool = False
	ssh: str | None = None
	ssh_options: tuple[str, ...] = DEFAULT_SSH_OPTIONS
	command: tuple[str, ...] | None = None
	desktop_command: tuple[str, ...] | None = None
	extra_update_commands: tuple[str, ...] = ()
	shell_init: str | None = None


@dataclass(frozen=True)
class ResolvedAgent:
	id: str
	label: str
	binary: str
	config_path: Path
	config_format: ConfigFormat
	legacy_config_path: Path | None
	probe_args: tuple[str, ...]


@dataclass(frozen=True)
class McpConfig:
	claude_use_cli: bool
	npm_prefix: Path
	state_dir: Path


@dataclass(frozen=True)
class UpdateConfig:
	self_update_agents: tuple[str, ...] = DEFAULT_SELF_UPDATE_AGENTS
	npm_global: bool = True
	uv_tools: bool = True
	refresh_mcp_packages: bool = True
	extra_commands: tuple[str, ...] = ()


@dataclass(frozen=True)
class RulesConfig:
	check_command: tuple[str, ...] | None = None


@dataclass(frozen=True)
class ProbeConfig:
	prompt: str | None = None
	expect: tuple[str, ...] = ()
	env: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class Config:
	home: Path
	config_path: Path | None
	include_local: bool
	local_name: str
	shell_init: str
	hosts: tuple[HostConfig, ...]
	agents: tuple[ResolvedAgent, ...]
	mcp: McpConfig
	update: UpdateConfig
	rules: RulesConfig
	probe: ProbeConfig


def expand_path(raw: str, home: Path) -> Path:
	"""Expand leading ~ against the resolved home directory and expand env vars."""
	expanded = os.path.expandvars(raw)
	if expanded == '~':
		return home
	if expanded.startswith('~/'):
		return home / expanded[2:]
	return Path(expanded)


def default_config_path(home: Path) -> Path:
	xdg = os.environ.get('XDG_CONFIG_HOME', '').strip()
	base = Path(xdg) if xdg else home / '.config'
	return base / 'agent-parity' / 'config.toml'


def default_state_dir(home: Path) -> Path:
	xdg = os.environ.get('XDG_STATE_HOME', '').strip()
	base = Path(xdg) if xdg else home / '.local' / 'state'
	return base / 'agent-parity'


def _as_table(val: Any, key: str) -> dict[str, Any]:
	if val is None:
		return {}
	if not isinstance(val, dict):
		raise ConfigError(f'{key} must be a table')
	return val


def _as_bool(val: Any, key: str, default: bool) -> bool:
	if val is None:
		return default
	if not isinstance(val, bool):
		raise ConfigError(f'{key} must be a boolean')
	return val


def _as_str(val: Any, key: str, default: str) -> str:
	if val is None:
		return default
	if not isinstance(val, str):
		raise ConfigError(f'{key} must be a string')
	return val


def _as_opt_str(val: Any, key: str) -> str | None:
	if val is None:
		return None
	if not isinstance(val, str):
		raise ConfigError(f'{key} must be a string')
	return val


def _as_str_tuple(val: Any, key: str, default: tuple[str, ...] = ()) -> tuple[str, ...]:
	if val is None:
		return default
	if not isinstance(val, list) or not all(isinstance(x, str) for x in val):
		raise ConfigError(f'{key} must be a list of strings')
	return tuple(val)


def _as_str_dict(val: Any, key: str) -> dict[str, str]:
	if val is None:
		return {}
	if not isinstance(val, dict) or not all(isinstance(k, str) and isinstance(v, str) for k, v in val.items()):
		raise ConfigError(f'{key} must be a table of string values')
	return dict(val)


def _parse_env_bool(raw: str, name: str) -> bool:
	low = raw.strip().lower()
	if low in ('1', 'true', 'yes', 'on'):
		return True
	if low in ('0', 'false', 'no', 'off'):
		return False
	raise ConfigError(f'{name} must be a boolean (true/false/1/0), got {raw!r}')


def _parse_hosts(
	raw_hosts: Any,
	include_local: bool,
	local_name: str,
) -> tuple[HostConfig, ...]:
	if raw_hosts is None:
		entries: list[Any] = []
	elif isinstance(raw_hosts, list):
		entries = raw_hosts
	else:
		raise ConfigError('hosts must be an array of tables ([[hosts]])')

	configured: dict[str, HostConfig] = {}
	ordered: list[HostConfig] = []
	for idx, item in enumerate(entries):
		table = _as_table(item, f'hosts[{idx}]')
		name = _as_str(table.get('name'), f'hosts[{idx}].name', '').strip()
		if not name:
			raise ConfigError(f'hosts[{idx}].name is required')
		if name in configured:
			raise ConfigError(f'duplicate host name {name!r}')
		ssh = _as_opt_str(table.get('ssh'), f'hosts[{idx}].ssh')
		command = _as_str_tuple(table.get('command'), f'hosts[{idx}].command')
		desktop_command = _as_str_tuple(table.get('desktop_command'), f'hosts[{idx}].desktop_command')
		if not ssh and not command:
			raise ConfigError(f'hosts[{idx}] ({name!r}) must set ssh or command')
		host = HostConfig(
			name=name,
			is_local=False,
			ssh=ssh,
			ssh_options=_as_str_tuple(table.get('ssh_options'), f'hosts[{idx}].ssh_options', DEFAULT_SSH_OPTIONS),
			command=command or None,
			desktop_command=desktop_command or None,
			extra_update_commands=_as_str_tuple(
				table.get('extra_update_commands'),
				f'hosts[{idx}].extra_update_commands',
			),
			shell_init=_as_opt_str(table.get('shell_init'), f'hosts[{idx}].shell_init'),
		)
		configured[name] = host
		ordered.append(host)

	env_hosts = os.environ.get('AGENT_PARITY_HOSTS', '').strip()
	if env_hosts:
		result: list[HostConfig] = []
		seen: set[str] = set()
		for raw_name in (part.strip() for part in env_hosts.split(',')):
			if not raw_name or raw_name in seen:
				continue
			seen.add(raw_name)
			if raw_name in (local_name, 'local'):
				result.append(HostConfig(name=raw_name, is_local=True))
			elif raw_name in configured:
				result.append(configured[raw_name])
			else:
				result.append(HostConfig(name=raw_name, is_local=False, ssh=raw_name))
		if not result:
			raise ConfigError('AGENT_PARITY_HOSTS produced no hosts')
		return tuple(result)

	hosts: list[HostConfig] = []
	if include_local and local_name not in configured:
		hosts.append(HostConfig(name=local_name, is_local=True))
	hosts.extend(ordered)
	if not hosts:
		raise ConfigError('no hosts configured: set include_local = true or add [[hosts]]')
	return tuple(hosts)


def _parse_agents(raw_agents: Any, home: Path) -> tuple[ResolvedAgent, ...]:
	overrides = _as_table(raw_agents, 'agents')
	unknown = set(overrides) - set(DEFAULT_AGENTS_BY_ID)
	if unknown:
		known = ', '.join(DEFAULT_AGENTS_BY_ID)
		bad = ', '.join(sorted(unknown))
		raise ConfigError(f'unknown agent section(s) in [agents]: {bad} (known: {known})')

	resolved: list[ResolvedAgent] = []
	for spec in DEFAULT_AGENTS:
		ov = _as_table(overrides.get(spec.id), f'agents.{spec.id}')
		binary = _as_str(ov.get('binary'), f'agents.{spec.id}.binary', spec.binary)
		cfg_raw = _as_opt_str(ov.get('config_path'), f'agents.{spec.id}.config_path')
		config_path = expand_path(cfg_raw, home) if cfg_raw is not None else home / spec.config_rel
		if 'legacy_config_path' in ov:
			leg_raw = _as_opt_str(ov.get('legacy_config_path'), f'agents.{spec.id}.legacy_config_path')
			legacy_path = expand_path(leg_raw, home) if leg_raw else None
		else:
			legacy_path = home / spec.legacy_config_rel if spec.legacy_config_rel else None
		probe_args = _as_str_tuple(ov.get('probe_args'), f'agents.{spec.id}.probe_args', spec.probe_args)
		resolved.append(
			ResolvedAgent(
				id=spec.id,
				label=spec.label,
				binary=binary,
				config_path=config_path,
				config_format=spec.config_format,
				legacy_config_path=legacy_path,
				probe_args=probe_args,
			)
		)
	return tuple(resolved)


def load_config(config_path: str | Path | None = None, *, home: Path | None = None) -> Config:
	"""Load configuration from TOML file and environment variables with documented defaults."""
	resolved_home = home if home is not None else Path.home()

	explicit = config_path is not None
	if config_path is not None:
		cfg_file = expand_path(str(config_path), resolved_home)
	elif env_cfg := os.environ.get('AGENT_PARITY_CONFIG', '').strip():
		explicit = True
		cfg_file = expand_path(env_cfg, resolved_home)
	else:
		cfg_file = default_config_path(resolved_home)

	data: dict[str, Any] = {}
	loaded_path: Path | None = None
	if cfg_file.is_file():
		try:
			data = tomllib.loads(cfg_file.read_text(encoding='utf-8'))
		except (OSError, tomllib.TOMLDecodeError) as exc:
			raise ConfigError(f'failed to read {cfg_file}: {exc}') from exc
		loaded_path = cfg_file
	elif explicit:
		raise ConfigError(f'config file not found: {cfg_file}')

	include_local = _as_bool(data.get('include_local'), 'include_local', True)
	local_name = _as_str(data.get('local_name'), 'local_name', 'local').strip() or 'local'
	shell_init = _as_str(data.get('shell_init'), 'shell_init', DEFAULT_SHELL_INIT)

	hosts = _parse_hosts(data.get('hosts'), include_local, local_name)
	agents = _parse_agents(data.get('agents'), resolved_home)

	mcp_tbl = _as_table(data.get('mcp'), 'mcp')
	claude_use_cli = _as_bool(mcp_tbl.get('claude_use_cli'), 'mcp.claude_use_cli', True)
	if env_cli := os.environ.get('AGENT_PARITY_CLAUDE_CLI', '').strip():
		claude_use_cli = _parse_env_bool(env_cli, 'AGENT_PARITY_CLAUDE_CLI')
	npm_prefix_raw = _as_opt_str(mcp_tbl.get('npm_prefix'), 'mcp.npm_prefix')
	if env_prefix := os.environ.get('AGENT_PARITY_NPM_PREFIX', '').strip():
		npm_prefix = expand_path(env_prefix, resolved_home)
	elif npm_prefix_raw is not None:
		npm_prefix = expand_path(npm_prefix_raw, resolved_home)
	else:
		npm_prefix = resolved_home / '.local'
	state_raw = _as_opt_str(mcp_tbl.get('state_dir'), 'mcp.state_dir')
	state_dir = expand_path(state_raw, resolved_home) if state_raw is not None else default_state_dir(resolved_home)
	mcp = McpConfig(claude_use_cli=claude_use_cli, npm_prefix=npm_prefix, state_dir=state_dir)

	upd_tbl = _as_table(data.get('update'), 'update')
	update = UpdateConfig(
		self_update_agents=_as_str_tuple(
			upd_tbl.get('self_update_agents'),
			'update.self_update_agents',
			DEFAULT_SELF_UPDATE_AGENTS,
		),
		npm_global=_as_bool(upd_tbl.get('npm_global'), 'update.npm_global', True),
		uv_tools=_as_bool(upd_tbl.get('uv_tools'), 'update.uv_tools', True),
		refresh_mcp_packages=_as_bool(upd_tbl.get('refresh_mcp_packages'), 'update.refresh_mcp_packages', True),
		extra_commands=_as_str_tuple(upd_tbl.get('extra_commands'), 'update.extra_commands'),
	)

	rules_tbl = _as_table(data.get('rules'), 'rules')
	check_cmd = _as_str_tuple(rules_tbl.get('check_command'), 'rules.check_command')
	rules = RulesConfig(check_command=check_cmd or None)

	probe_tbl = _as_table(data.get('probe'), 'probe')
	probe_expect = _as_str_tuple(probe_tbl.get('expect'), 'probe.expect')
	for pattern in probe_expect:
		try:
			re.compile(pattern)
		except re.error as exc:
			raise ConfigError(f'invalid regex in probe.expect ({pattern!r}): {exc}') from exc
	probe = ProbeConfig(
		prompt=_as_opt_str(probe_tbl.get('prompt'), 'probe.prompt'),
		expect=probe_expect,
		env=_as_str_dict(probe_tbl.get('env'), 'probe.env'),
	)

	return Config(
		home=resolved_home,
		config_path=loaded_path,
		include_local=include_local,
		local_name=local_name,
		shell_init=shell_init,
		hosts=hosts,
		agents=agents,
		mcp=mcp,
		update=update,
		rules=rules,
		probe=probe,
	)

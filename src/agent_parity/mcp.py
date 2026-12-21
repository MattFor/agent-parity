"""Read, write and install MCP servers across all six agent config formats."""

from __future__ import annotations

import contextlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib
from collections.abc import Sequence
from datetime import datetime
from pathlib import Path
from typing import Literal, TextIO

from .config import Config, ResolvedAgent

NAME_RE = re.compile(r'^[A-Za-z0-9_][A-Za-z0-9_-]*$')
URL_RE = re.compile(r'^https?://')
PKG_RE = re.compile(r'^(@[a-z0-9._-]+/)?[a-z0-9][a-z0-9._-]*$')


class McpError(Exception):
	"""Raised on invalid MCP server input, unsupported config layout or tool errors."""


def is_url(target: str | None) -> bool:
	return bool(target and URL_RE.match(target))


def validate_server_name(name: str) -> None:
	if not NAME_RE.fullmatch(name):
		raise McpError(f'bad server name {name!r}: use letters, digits, - and _ only, and no leading -')


def validate_package_name(pkg: str) -> None:
	if not PKG_RE.fullmatch(pkg):
		raise McpError(f'bad package {pkg!r}: give a plain npm package name without a version')


def format_table(rows: Sequence[Sequence[str]]) -> list[str]:
	if not rows:
		return []
	widths = [max(len(str(row[col])) for row in rows) for col in range(len(rows[0]))]
	return ['  ' + '  '.join(str(cell).ljust(widths[col]) for col, cell in enumerate(row)).rstrip() for row in rows]


def _toml_blocks(text: str) -> list[tuple[str | None, list[str]]]:
	"""Split TOML text into (header_or_None, lines) blocks at table headers."""
	blocks: list[tuple[str | None, list[str]]] = [(None, [])]
	for line in text.splitlines():
		if line.startswith('['):
			# A comment right above a header belongs to that table, not to the one before it.
			above: list[str] = []
			while blocks[-1][1] and blocks[-1][1][-1].startswith('#'):
				above.insert(0, blocks[-1][1].pop())
			blocks.append((line.strip(), [*above, line]))
		else:
			blocks[-1][1].append(line)
	return blocks


def _toml_str(value: str) -> str:
	# A JSON double-quoted string is a valid TOML basic string.
	return json.dumps(value)


def _header_key(header: str) -> str:
	return header.split('#', 1)[0].strip()


def read_servers(agent: ResolvedAgent) -> set[str] | None:
	"""Return registered MCP server names for an agent, or None when its config is absent."""
	path = agent.config_path
	if not path.is_file():
		return None
	try:
		raw = path.read_text(encoding='utf-8')
		data = tomllib.loads(raw) if agent.config_format in ('codex_toml', 'vibe_toml') else json.loads(raw or '{}')
	except ValueError as exc:
		raise McpError(f'cannot read {path}: {exc}') from exc
	if agent.config_format in ('codex_toml', 'vibe_toml'):
		servers = data.get('mcp_servers', {})
		if isinstance(servers, dict):
			return {str(k) for k in servers}
		if isinstance(servers, list):
			return {str(entry['name']) for entry in servers if isinstance(entry, dict) and 'name' in entry}
		return set()
	if not isinstance(data, dict):
		return set()
	servers = data.get('mcpServers', {})
	return {str(k) for k in servers} if isinstance(servers, dict) else set()


def edit_toml(
	fmt: Literal['codex_toml', 'vibe_toml'],
	text: str,
	name: str,
	target: str | None,
	args: Sequence[str],
) -> str:
	"""Remove server `name` from TOML text, then append it when `target` is given."""
	if fmt == 'vibe_toml' and re.search(r'^mcp_servers\s*=', text, re.MULTILINE):
		raise McpError(
			'~/.vibe/config.toml uses an inline mcp_servers array: convert it to [[mcp_servers]] tables first'
		)

	codex_pat = re.compile(r'^\[mcp_servers\.(?:' + re.escape(name) + r'|"' + re.escape(name) + r'")(?:\.|\])')
	keep: list[str] = []
	dropping = False
	dropped_any = False

	for head, lines in _toml_blocks(text):
		key = _header_key(head) if head is not None else ''
		if fmt == 'codex_toml' and head is not None and codex_pat.match(key):
			dropped_any = True
			continue
		if fmt == 'vibe_toml':
			if head is not None and key == '[[mcp_servers]]':
				entry = tomllib.loads('\n'.join(lines))['mcp_servers'][0]
				dropping = entry.get('name') == name
				if dropping:
					dropped_any = True
			elif head is not None and not key.startswith(('[mcp_servers.', '[[mcp_servers.')):
				# Sub-tables like [mcp_servers.env] belong to the preceding [[mcp_servers]] entry.
				dropping = False
			if dropping:
				continue
		if head is not None or lines:
			keep.append('\n'.join(lines))

	if fmt == 'codex_toml' and not dropped_any and name in tomllib.loads(text).get('mcp_servers', {}):
		raise McpError(f'server {name!r} is not in a [mcp_servers.{name}] table of its own: move it into one first')
	if target is None and not dropped_any:
		return text

	prefix = '\n'.join(keep).rstrip('\n')
	out = f'{prefix}\n' if prefix else ''

	if target is not None:
		args_toml = '[' + ', '.join(_toml_str(arg) for arg in args) + ']'
		sep = '\n' if out else ''
		if fmt == 'codex_toml':
			body = (
				f'url = {_toml_str(target)}' if is_url(target) else f'command = {_toml_str(target)}\nargs = {args_toml}'
			)
			out += f'{sep}[mcp_servers.{name}]\n{body}\n'
		elif is_url(target):
			out += (
				f'{sep}[[mcp_servers]]\n'
				f'name = {_toml_str(name)}\n'
				f'transport = "streamable-http"\n'
				f'url = {_toml_str(target)}\n'
				f'auth = {{ type = "oauth", scopes = [] }}\n'
			)
		else:
			out += (
				f'{sep}[[mcp_servers]]\n'
				f'name = {_toml_str(name)}\n'
				f'transport = "stdio"\n'
				f'command = {_toml_str(target)}\n'
				f'args = {args_toml}\n'
			)

	tomllib.loads(out)
	return out


def edit_json(
	fmt: Literal['claude_json', 'copilot_json', 'agy_json'],
	text: str,
	name: str,
	target: str | None,
	args: Sequence[str],
) -> str:
	"""Remove server `name` from JSON text, then insert it when `target` is given."""
	data = json.loads(text or '{}')
	if not isinstance(data, dict):
		raise McpError('expected a JSON object at top level')

	if target is None:
		servers = data.get('mcpServers')
		if not isinstance(servers, dict) or name not in servers:
			return text
		del servers[name]
		return json.dumps(data, indent=2) + '\n'

	servers = data.setdefault('mcpServers', {})
	if not isinstance(servers, dict):
		raise McpError('expected mcpServers to be a JSON object')
	servers.pop(name, None)

	if is_url(target):
		if fmt == 'claude_json':
			servers[name] = {'type': 'http', 'url': target}
		elif fmt == 'copilot_json':
			servers[name] = {'tools': ['*'], 'type': 'http', 'url': target}
		else:
			servers[name] = {'serverUrl': target}
	elif fmt == 'claude_json':
		servers[name] = {'type': 'stdio', 'command': target, 'args': list(args), 'env': {}}
	elif fmt == 'copilot_json':
		servers[name] = {'tools': ['*'], 'type': 'local', 'command': target, 'args': list(args)}
	else:
		servers[name] = {'command': target, 'args': list(args)}

	return json.dumps(data, indent=2) + '\n'


def _back_up(agent_id: str, path: Path, state_dir: Path, stamp: str) -> None:
	backup_dir = state_dir / stamp
	backup_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
	shutil.copy2(path, backup_dir / f"{agent_id}-{path.name.lstrip('.')}")


def atomic_write(agent_id: str, path: Path, content: str, state_dir: Path, stamp: str) -> None:
	"""Back up an existing config under state_dir, then atomically replace it."""
	if path.exists():
		_back_up(agent_id, path, state_dir, stamp)
		mode = path.stat().st_mode & 0o777
	else:
		mode = 0o600
	# A config that is a symlink (a dotfiles repo) stays one: its target is replaced.
	path = path.resolve()

	fd, tmp_name = tempfile.mkstemp(dir=path.parent)
	try:
		with os.fdopen(fd, 'w', encoding='utf-8') as handle:
			handle.write(content)
		os.chmod(tmp_name, mode)
		os.replace(tmp_name, path)
	except Exception:
		with contextlib.suppress(OSError):
			os.unlink(tmp_name)
		raise


def _find_claude_cli(config: Config, agent: ResolvedAgent) -> str | None:
	found = shutil.which(agent.binary)
	if found and os.access(found, os.X_OK):
		return found
	if os.sep not in agent.binary:
		candidate = config.home / '.local' / 'bin' / agent.binary
		if candidate.is_file() and os.access(candidate, os.X_OK):
			return str(candidate)
	return None


def _claude_cli_set(
	cli: str,
	agent: ResolvedAgent,
	name: str,
	target: str | None,
	args: Sequence[str],
	state_dir: Path,
	stamp: str,
) -> None:
	"""Edit through the CLI, so running Claude Code sessions do not overwrite the change."""
	backed_up = agent.config_path.is_file()
	if backed_up:
		_back_up(agent.id, agent.config_path, state_dir, stamp)
	subprocess.run([cli, 'mcp', 'remove', '-s', 'user', name], capture_output=True, check=False)
	if target is None:
		return
	cmd = (
		[cli, 'mcp', 'add', '-s', 'user', '--transport', 'http', name, target]
		if is_url(target)
		else [cli, 'mcp', 'add', '-s', 'user', name, '--', target, *args]
	)
	res = subprocess.run(cmd, capture_output=True, text=True, check=False)
	if res.returncode != 0:
		detail = (res.stderr or res.stdout).strip() or f'exit {res.returncode}'
		kept = f' (the config before this run is in {state_dir / stamp})' if backed_up else ''
		raise McpError(f'claude mcp add failed: {detail}{kept}')


def _agent_installed(config: Config, agent: ResolvedAgent) -> bool:
	# ~/.claude.json sits directly in $HOME, so require the file or ~/.claude/ to exist.
	if agent.id == 'claude' and agent.config_path.parent == config.home:
		return agent.config_path.exists() or (config.home / '.claude').is_dir()
	return agent.config_path.parent.is_dir()


def mcp_ls(config: Config, *, stream: TextIO | None = None) -> bool:
	"""Print a table of MCP servers across all six local agents."""
	out = stream if stream is not None else sys.stdout
	got = {agent.id: read_servers(agent) for agent in config.agents}
	agent_ids = [agent.id for agent in config.agents]
	names = sorted(set().union(*(s for s in got.values() if s)))

	print('mcp servers here (x = registered, . = missing, - = no config):', file=out)
	if not names:
		print('  none', file=out)
		return True

	rows: list[list[str]] = [['server', *agent_ids]]
	for name in names:
		row = [name]
		for agent_id in agent_ids:
			entries = got[agent_id]
			if entries is None:
				row.append('-')
			elif name in entries:
				row.append('x')
			else:
				row.append('.')
		rows.append(row)

	for line in format_table(rows):
		print(line, file=out)

	name_set = set(names)
	return all(entries is None or name_set <= entries for entries in got.values())


def mcp_set(
	config: Config,
	name: str,
	target: str | None = None,
	args: Sequence[str] = (),
	*,
	stream: TextIO | None = None,
) -> bool:
	"""Register (`target` set) or remove (`target` None) an MCP server across all installed agents."""
	out = stream if stream is not None else sys.stdout
	validate_server_name(name)
	if target is not None and is_url(target) and args:
		raise McpError('remote HTTP MCP servers take a URL only, without command arguments')

	# Microseconds: two runs in one second must not share, and overwrite, a backup.
	stamp = datetime.now().strftime('%Y%m%d-%H%M%S-%f')
	claude: tuple[str, ResolvedAgent] | None = None
	edits: list[tuple[str, Path, str]] = []
	# Build every new text before the first write: a config that cannot be edited leaves all of them unchanged.
	for agent in config.agents:
		if agent.id == 'claude' and config.mcp.claude_use_cli:
			cli = _find_claude_cli(config, agent)
			if cli is not None:
				claude = (cli, agent)
				continue
			if not agent.config_path.exists():
				print('  claude: CLI not found, skipped', file=out)
				continue

		if not _agent_installed(config, agent):
			print(f'  {agent.id}: not installed here, skipped', file=out)
			continue

		path = agent.config_path
		try:
			text = path.read_text(encoding='utf-8') if path.exists() else ''
			if agent.config_format in ('codex_toml', 'vibe_toml'):
				updated = edit_toml(agent.config_format, text, name, target, args)
			else:
				updated = edit_json(agent.config_format, text, name, target, args)
			if updated != text:
				edits.append((agent.id, path, updated))

			legacy = agent.legacy_config_path
			if legacy is not None and legacy.is_file():
				path = legacy
				legacy_text = legacy.read_text(encoding='utf-8')
				cleaned = edit_json('agy_json', legacy_text, name, None, ())
				if cleaned != legacy_text:
					edits.append((f'{agent.id}-legacy', legacy, cleaned))
		except (McpError, ValueError) as exc:
			raise McpError(f'{path}: {exc} (nothing was changed)') from exc

	if claude is not None:
		_claude_cli_set(*claude, name, target, args, config.mcp.state_dir, stamp)
	for agent_id, path, updated in edits:
		atomic_write(agent_id, path, updated, config.mcp.state_dir, stamp)

	return mcp_ls(config, stream=out)


def discover_installed_npm_packages(prefix: Path) -> list[str]:
	"""List npm package names installed under `<prefix>/lib/node_modules`, without `npm link` checkouts."""
	lib = prefix / 'lib' / 'node_modules'
	if not lib.is_dir():
		return []
	found: list[str] = []
	for entry in sorted(lib.iterdir()):
		if entry.name.startswith('.'):
			continue
		if entry.name.startswith('@') and entry.is_dir():
			for sub in sorted(entry.iterdir()):
				if not sub.name.startswith('.') and not sub.is_symlink():
					found.append(f'{entry.name}/{sub.name}')
		elif not entry.is_symlink():
			# A linked local package must not be replaced by whatever the registry holds under its name.
			found.append(entry.name)
	return found


def mcp_install(config: Config, pkgs: Sequence[str], *, stream: TextIO | None = None) -> int:
	"""Install or refresh npm MCP server packages under `config.mcp.npm_prefix`."""
	out = stream if stream is not None else sys.stdout
	for pkg in pkgs:
		validate_package_name(pkg)

	prefix = config.mcp.npm_prefix
	lib = prefix / 'lib' / 'node_modules'
	target_pkgs = list(pkgs) if pkgs else discover_installed_npm_packages(prefix)

	if not target_pkgs:
		print(f'no npm MCP servers in {prefix}: nothing to refresh', file=out)
		return 0

	npm = shutil.which('npm')
	if not npm:
		raise McpError('npm not found on PATH')

	res = subprocess.run(
		[
			npm,
			'install',
			'--global',
			'--prefix',
			str(prefix),
			'--no-fund',
			'--no-audit',
			*(f'{p}@latest' for p in target_pkgs),
		],
		check=False,
	)

	versions: list[str] = []
	for pkg in target_pkgs:
		pkg_json = lib / pkg / 'package.json'
		if pkg_json.is_file():
			ver = json.loads(pkg_json.read_text(encoding='utf-8')).get('version', '?')
			versions.append(f'{pkg}@{ver}')
	print(f'npm MCP servers in {prefix}: ' + (' '.join(versions) or 'none'), file=out)
	return res.returncode

"""Helper builders for isolated agent config trees and executable stubs."""

from __future__ import annotations

import json
from pathlib import Path


def populate_all_agents(home: Path) -> None:
	"""Create sample config files with extra keys for all six agents under `home`."""
	for rel in ('.claude', '.codex', '.copilot', '.grok', '.gemini/config', '.vibe'):
		(home / rel).mkdir(parents=True, exist_ok=True)

	(home / '.claude.json').write_text(
		json.dumps(
			{
				'numStartups': 12,
				'theme': 'dark',
				'mcpServers': {
					'old': {'type': 'stdio', 'command': 'old-bin', 'args': ['--flag'], 'env': {}},
				},
			},
			indent=2,
		)
		+ '\n',
		encoding='utf-8',
	)
	(home / '.codex/config.toml').write_text(
		'model = "default-model"\n\n'
		'[mcp_servers.old]\n'
		'command = "old-bin"\n'
		'args = ["--flag"]\n\n'
		'[mcp_servers.old.env]\n'
		'TOKEN = "placeholder"\n\n'
		'[projects."/workspace/demo"]\n'
		'trust_level = "trusted"\n',
		encoding='utf-8',
	)
	(home / '.copilot/mcp-config.json').write_text(
		json.dumps(
			{
				'customSetting': True,
				'mcpServers': {
					'old': {'tools': ['*'], 'type': 'local', 'command': 'old-bin', 'args': ['--flag']},
				},
			},
			indent=2,
		)
		+ '\n',
		encoding='utf-8',
	)
	(home / '.grok/config.toml').write_text(
		'[ui]\ntheme = "dark"\n\n[mcp_servers.old]\ncommand = "old-bin"\nargs = ["--flag"]\n',
		encoding='utf-8',
	)
	(home / '.gemini/config/mcp_config.json').write_text(
		json.dumps(
			{
				'telemetry': False,
				'mcpServers': {
					'old': {'command': 'old-bin', 'args': ['--flag']},
				},
			},
			indent=2,
		)
		+ '\n',
		encoding='utf-8',
	)
	(home / '.vibe/config.toml').write_text(
		'theme = "auto"\n\n'
		'[[mcp_servers]]\n'
		'name = "old"\n'
		'transport = "stdio"\n'
		'command = "old-bin"\n'
		'args = ["--flag"]\n\n'
		'[mcp_servers.env]\n'
		'TOKEN = "placeholder"\n\n'
		'[tools]\n'
		'allow = true\n',
		encoding='utf-8',
	)


def write_executable(path: Path, content: str) -> Path:
	path.parent.mkdir(parents=True, exist_ok=True)
	path.write_text(content, encoding='utf-8')
	path.chmod(0o755)
	return path

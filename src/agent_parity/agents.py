"""Definitions of the six supported coding-agent CLIs and their config formats."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

ConfigFormat = Literal['claude_json', 'codex_toml', 'copilot_json', 'agy_json', 'vibe_toml']


@dataclass(frozen=True)
class AgentSpec:
	id: str
	label: str
	binary: str
	config_rel: str
	config_format: ConfigFormat
	legacy_config_rel: str | None = None
	probe_args: tuple[str, ...] = ('-p',)


DEFAULT_AGENTS: tuple[AgentSpec, ...] = (
	AgentSpec(
		id='claude',
		label='Claude Code',
		binary='claude',
		config_rel='.claude.json',
		config_format='claude_json',
		probe_args=('-p',),
	),
	AgentSpec(
		id='codex',
		label='Codex',
		binary='codex',
		config_rel='.codex/config.toml',
		config_format='codex_toml',
		probe_args=('exec', '--skip-git-repo-check'),
	),
	AgentSpec(
		id='copilot',
		label='GitHub Copilot CLI',
		binary='copilot',
		config_rel='.copilot/mcp-config.json',
		config_format='copilot_json',
		probe_args=('-p',),
	),
	AgentSpec(
		id='cursor',
		label='Cursor',
		binary='cursor-agent',
		config_rel='.grok/config.toml',
		config_format='codex_toml',
		legacy_config_rel='.cursor/mcp.json',
		probe_args=('-p', '--trust'),
	),
	AgentSpec(
		id='agy',
		label='Antigravity',
		binary='agy',
		config_rel='.gemini/config/mcp_config.json',
		config_format='agy_json',
		probe_args=('-p',),
	),
	AgentSpec(
		id='vibe',
		label='Mistral Vibe',
		binary='vibe',
		config_rel='.vibe/config.toml',
		config_format='vibe_toml',
		probe_args=('-p',),
	),
)

DEFAULT_AGENTS_BY_ID: dict[str, AgentSpec] = {spec.id: spec for spec in DEFAULT_AGENTS}
DEFAULT_SELF_UPDATE_AGENTS: tuple[str, ...] = ('claude', 'copilot', 'cursor-agent', 'agy')

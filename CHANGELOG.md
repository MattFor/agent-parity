# Changelog

## [Unreleased]

### Changed

- `status` shows `error` for an agent that is on `PATH` but prints no version. Before, it showed `-`, the same as for a missing agent.
- `mcp rm` stops with a message when a Codex server is defined inline, outside a `[mcp_servers.NAME]` table. Before, it changed nothing and reported success.
- A server name cannot start with `-`.

### Fixed

- `mcp add` and `mcp rm` check every config before the first write. One that cannot be edited leaves all of them unchanged.
- Two edits in one second no longer overwrite the first backup. `~/.claude.json` is backed up before a change through the Claude CLI.
- A config that is a symlink, as in a dotfiles repo, stays a symlink.
- A comment above the next TOML table stays when a server is removed.
- `update` runs all its steps when a tool reads standard input.
- `mcp install` and `update` leave packages linked with `npm link` alone.
- A `rules.check_command` that does not exist gives a message, not a traceback.

## [1.0.1] - 04:25 CET 20-12-2026

### Added

- Releases are on PyPI as `agent-parity-cli`: `uv tool install agent-parity-cli` or `pipx install agent-parity-cli`. The command stays `agent-parity`.

## [1.0.0] - 01:58 CET 20-12-2026

### Added

- `status` checks CLI versions across local and remote ssh hosts, lists local MCP servers and runs an optional rules check.
- `update` updates agent binaries, global npm packages, uv tools and local npm MCP packages across configured hosts.
- `probe` sends one prompt to each installed agent and checks each answer against regex patterns.
- `mcp ls`, `mcp add` and `mcp rm` manage stdio and streamable HTTP MCP servers across Claude Code, Codex, GitHub Copilot CLI, Cursor, Antigravity and Mistral Vibe. Direct edits preserve unrelated keys and save backups before atomic replacement.
- `mcp install` installs and refreshes npm MCP packages into `~/.local` at their newest release.
- Configuration loads from `$XDG_CONFIG_HOME/agent-parity/config.toml`, `--config` and `AGENT_PARITY_*` environment variables, defaulting to the local machine.

[1.0.1]: https://github.com/MattFor/agent-parity/releases/tag/v1.0.1
[1.0.0]: https://github.com/MattFor/agent-parity/releases/tag/v1.0.0

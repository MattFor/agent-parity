# Changelog

## [Unreleased]

### Added

- `status` checks CLI versions across local and remote ssh hosts, lists local MCP servers and runs an optional rules check.
- `update` updates agent binaries, global npm packages, uv tools and local npm MCP packages across configured hosts.
- `probe` sends one prompt to each installed agent and checks each answer against regex patterns.
- `mcp ls`, `mcp add` and `mcp rm` manage stdio and streamable HTTP MCP servers across Claude Code, Codex, GitHub Copilot CLI, Cursor, Antigravity and Mistral Vibe. Direct edits preserve unrelated keys and save backups before atomic replacement.
- `mcp install` installs and refreshes npm MCP packages into `~/.local` at their newest release.
- Configuration loads from `$XDG_CONFIG_HOME/agent-parity/config.toml`, `--config` and `AGENT_PARITY_*` environment variables, defaulting to the local machine.

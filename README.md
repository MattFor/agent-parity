# Agent Parity

[![CI](https://github.com/MattFor/agent-parity/actions/workflows/ci.yml/badge.svg)](https://github.com/MattFor/agent-parity/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/MattFor/agent-parity)](https://github.com/MattFor/agent-parity/releases)
[![PyPI](https://img.shields.io/pypi/v/agent-parity-cli)](https://pypi.org/project/agent-parity-cli/)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

Keep six coding-agent CLIs in step across machines: versions, updates and MCP server configs.

![Four terminals: agent-parity status finds two old CLIs on three machines, update aligns them, mcp add registers a server in all six agents, and two of the configs it wrote](https://raw.githubusercontent.com/MattFor/agent-parity/master/docs/images/showcase.png)

## Features

- Compare installed CLI versions across local and remote ssh hosts and flag any mismatch.
- Update agent binaries, global npm packages, uv tools and local npm MCP packages in one command.
- Add, update, remove and list stdio or streamable HTTP MCP servers across all six agent config formats while preserving unrelated keys.
- Install and refresh npm MCP server packages under `~/.local` so agents start local binaries instead of calling `npx` on every launch.
- Back up existing config files under `$XDG_STATE_HOME/agent-parity/` before every atomic write.
- Probe all six agents with one prompt to check that each loaded your shared instructions.

### Supported agents

| Agent              | CLI binary     | MCP config file                    | Format                                                     |
|--------------------|----------------|------------------------------------|------------------------------------------------------------|
| Claude Code        | `claude`       | `~/.claude.json`                   | JSON (`mcpServers`, via `claude mcp` when on `PATH`)       |
| Codex              | `codex`        | `~/.codex/config.toml`             | TOML (`[mcp_servers.<name>]`)                              |
| GitHub Copilot CLI | `copilot`      | `~/.copilot/mcp-config.json`       | JSON (`mcpServers` with `type` and `tools`)                |
| Cursor             | `cursor-agent` | `~/.grok/config.toml`              | TOML (`[mcp_servers.<name>]`; cleans `~/.cursor/mcp.json`) |
| Antigravity        | `agy`          | `~/.gemini/config/mcp_config.json` | JSON (`mcpServers`)                                        |
| Mistral Vibe       | `vibe`         | `~/.vibe/config.toml`              | TOML (`[[mcp_servers]]` array of tables)                   |

## Requirements

- Linux or macOS with Python 3.11+ (standard library only).
- Optional: `ssh` for remote hosts, `npm` for `mcp install`, and `uv` for tool upgrades.

## Install

```sh
uv tool install agent-parity-cli
```

`pipx install agent-parity-cli` and `pip install agent-parity-cli` work too. The command is `agent-parity`.

## Usage

With no config file, `agent-parity` manages the local machine only.

```sh
agent-parity status                                   # check agent versions and local MCP servers
agent-parity update                                   # update agents and print status
agent-parity mcp ls                                   # list MCP servers across all six agents
agent-parity mcp add docs docs-mcp --stdio            # register a stdio server in all six configs
agent-parity mcp add remote https://mcp.example/mcp   # register a streamable HTTP server
agent-parity mcp rm docs                              # remove a server from all six configs
agent-parity mcp install example-mcp                  # install an npm MCP package into ~/.local
```

Remote ssh targets, custom runners, rules checks and probe settings live in [docs/config.md](docs/config.md).

## Contributing

Issues and pull requests are welcome. See [CONTRIBUTING.md](CONTRIBUTING.md).

## License

MIT, see [LICENSE](LICENSE). By [MattFor](https://github.com/MattFor).

# Configuration and usage

Without a configuration file, `agent-parity` inspects and updates the local machine only.

In the `status` table, `-` means that the agent is not on that host's `PATH`. `error` means that it is there but printed no version.

## Configuration file

`agent-parity` loads its TOML file from the first matching path:

1. `--config PATH` on the command line.
2. `AGENT_PARITY_CONFIG` in the environment.
3. `$XDG_CONFIG_HOME/agent-parity/config.toml` (defaults to `~/.config/agent-parity/config.toml`).

If the default path does not exist, `agent-parity` runs with built-in defaults. If an explicit `--config` or `AGENT_PARITY_CONFIG` file is missing, it exits with status 2.

### Example `config.toml`

```toml
# Include this machine in status, update and probe (default: true).
include_local = true

# Label printed for the local machine (default: "local").
local_name = "workstation"

[mcp]
# Delegate Claude Code edits to `claude mcp` when on PATH (default: true).
# Set to false to edit ~/.claude.json directly.
claude_use_cli = true

# Prefix used by `agent-parity mcp install` (default: "~/.local").
npm_prefix = "~/.local"

[update]
# Agents updated with `<binary> update`.
self_update_agents = ["claude", "copilot", "cursor-agent", "agy"]
npm_global = true
uv_tools = true
refresh_mcp_packages = true
extra_commands = []

[rules]
# Optional command run by `status` to verify shared instruction files.
# check_command = ["my-rules-sync", "--check"]

[probe]
# Prompt sent by `agent-parity probe` and regexes each line must match.
# prompt = "Reply on one line with the user handle from your instructions."
# expect = ["my-handle"]
# env = { QUIET = "1" }

# Optional per-agent overrides (keys: claude, codex, copilot, cursor, agy, vibe).
# [agents.claude]
# probe_args = ["-p", "--model", "haiku"]

# Optional remote machines reached over ssh (alias from ~/.ssh/config or user@host).
[[hosts]]
name = "server"
ssh = "server"
ssh_options = ["-o", "BatchMode=yes", "-o", "ConnectTimeout=15"]
extra_update_commands = []

# Or supply a custom command that runs a bash script read from stdin.
# [[hosts]]
# name = "sandbox"
# command = ["my-runner", "sandbox", "bash", "-s"]
# desktop_command = ["my-runner", "sandbox", "-d", "bash", "-s"]
```

## Reference

### Top-level keys

| Key             | Type   | Default    | Purpose                                                       |
|-----------------|--------|------------|---------------------------------------------------------------|
| `include_local` | bool   | `true`     | Include the local machine in `status`, `update` and `probe`.  |
| `local_name`    | string | `"local"`  | Row label for the local machine in output tables.             |
| `shell_init`    | string | PATH + nvm | Shell snippet prepended to version, update and probe scripts. |

### `[mcp]`

| Key              | Type   | Default                        | Purpose                                                         |
|------------------|--------|--------------------------------|-----------------------------------------------------------------|
| `claude_use_cli` | bool   | `true`                         | Use `claude mcp add/remove -s user` when `claude` is on `PATH`. |
| `npm_prefix`     | string | `"~/.local"`                   | Global install prefix for `agent-parity mcp install`.           |
| `state_dir`      | string | `$XDG_STATE_HOME/agent-parity` | Directory where timestamped config backups are stored.          |

### `[update]`

| Key                    | Type            | Default                                        | Purpose                                                        |
|------------------------|-----------------|------------------------------------------------|----------------------------------------------------------------|
| `self_update_agents`   | list of strings | `["claude", "copilot", "cursor-agent", "agy"]` | Agent binaries updated via `<binary> update`.                  |
| `npm_global`           | bool            | `true`                                         | Run `npm update -g` when `npm` is on `PATH`.                   |
| `uv_tools`             | bool            | `true`                                         | Run `uv tool upgrade --all` when `uv` is on `PATH`.            |
| `refresh_mcp_packages` | bool            | `true`                                         | Refresh npm packages under `npm_prefix` when updating locally. |
| `extra_commands`       | list of strings | `[]`                                           | Extra shell lines run on every host during `update`.           |

### `[rules]`

| Key             | Type            | Default | Purpose                                             |
|-----------------|-----------------|---------|-----------------------------------------------------|
| `check_command` | list of strings | unset   | Command run by `status`; exit 0 prints `rules: ok`. |

### `[probe]`

| Key      | Type             | Default | Purpose                                              |
|----------|------------------|---------|------------------------------------------------------|
| `prompt` | string           | unset   | Question sent to each agent by `agent-parity probe`. |
| `expect` | list of strings  | `[]`    | Regex patterns that must all match each output line. |
| `env`    | table of strings | `{}`    | Extra environment variables exported when probing.   |

### `[agents.<id>]`

Valid agent IDs are `claude`, `codex`, `copilot`, `cursor`, `agy` and `vibe`.

| Key                  | Type            | Purpose                                                                      |
|----------------------|-----------------|------------------------------------------------------------------------------|
| `binary`             | string          | CLI executable name or path.                                                 |
| `config_path`        | string          | Override the MCP config file path (`~` expands to `$HOME`).                  |
| `legacy_config_path` | string          | Legacy JSON MCP config cleaned on add and remove (empty string disables it). |
| `probe_args`         | list of strings | Arguments passed to the binary before the prompt during `probe`.             |

### `[[hosts]]`

| Key                     | Type            | Default                                              | Purpose                                                                          |
|-------------------------|-----------------|------------------------------------------------------|----------------------------------------------------------------------------------|
| `name`                  | string          | required                                             | Unique host name accepted by `status`, `update` and `probe`.                     |
| `ssh`                   | string          | unset                                                | Target passed to `ssh` (required unless `command` is set).                       |
| `ssh_options`           | list of strings | `["-o", "BatchMode=yes", "-o", "ConnectTimeout=15"]` | Options passed to `ssh` before the target.                                       |
| `command`               | list of strings | unset                                                | Custom command that executes a bash script read from stdin.                      |
| `desktop_command`       | list of strings | unset                                                | Command used instead of `command` during `probe` (for desktop keyring sessions). |
| `extra_update_commands` | list of strings | `[]`                                                 | Extra shell lines run during `update` on this host only.                         |
| `shell_init`            | string          | inherits top-level                                   | Per-host shell setup snippet.                                                    |

## Environment variables

| Variable                  | Effect                                                                                   |
|---------------------------|------------------------------------------------------------------------------------------|
| `AGENT_PARITY_CONFIG`     | Path to `config.toml` (overridden by `--config`).                                        |
| `AGENT_PARITY_HOSTS`      | Comma-separated host names or ssh targets (for example `local,server`).                  |
| `AGENT_PARITY_NPM_PREFIX` | Overrides `[mcp] npm_prefix`.                                                            |
| `AGENT_PARITY_CLAUDE_CLI` | Set to `false` or `0` to edit `~/.claude.json` directly instead of calling `claude mcp`. |
| `XDG_CONFIG_HOME`         | Base directory for default `agent-parity/config.toml`.                                   |
| `XDG_STATE_HOME`          | Base directory for timestamped config backups.                                           |
| `XDG_CACHE_HOME`          | Base directory for temporary probe working directories.                                  |

## MCP config format notes

- Claude Code (`~/.claude.json`): when `claude_use_cli` is enabled and `claude` is on `PATH`, `agent-parity` runs `claude mcp remove -s user` and `claude mcp add -s user` so active sessions do not overwrite edits. Direct editing writes `type = "stdio"` with `command`, `args` and `env = {}`, or `type = "http"` with `url`.
- Codex (`~/.codex/config.toml`) and Cursor (`~/.grok/config.toml`): stdio entries write `[mcp_servers.<name>]` with `command` and `args`, and remote entries write `url`. Removing a server drops nested sub-tables such as `[mcp_servers.<name>.env]`. For Cursor, adding or removing a server also drops that name from `~/.cursor/mcp.json` so stale entries do not reappear.
- GitHub Copilot CLI (`~/.copilot/mcp-config.json`): stdio entries use `type = "local"` with `tools = ["*"]`. Remote entries use `type = "http"` with `tools = ["*"]` and `url`.
- Antigravity (`~/.gemini/config/mcp_config.json`): stdio entries store `command` and `args`. Remote entries store `serverUrl`.
- Mistral Vibe (`~/.vibe/config.toml`): uses `[[mcp_servers]]` tables with `transport = "stdio"` or `transport = "streamable-http"` plus `auth = { type = "oauth", scopes = [] }`. Convert an inline `mcp_servers = [...]` array to `[[mcp_servers]]` tables before editing.

Every new JSON or TOML text is built and validated before the first write, so a config that cannot be edited stops the run with nothing changed. Each write backs up the prior file under `$XDG_STATE_HOME/agent-parity/<timestamp>/`, keeps its file mode and replaces the target atomically. A config that is a symlink stays one.

`mcp add` with a name that exists replaces the whole entry: `env`, headers and per-tool settings are not carried over. The old entry is in the backup.

## Probing loaded instructions

`agent-parity probe` runs each installed agent in a temporary cache directory with one prompt and checks each output line against one or more regexes:

```sh
agent-parity probe --prompt "Reply with the project codename from your instructions." --expect "codename"
```

You can also store `prompt` and `expect` under `[probe]` in `config.toml` and pass optional host names to limit which machines run.

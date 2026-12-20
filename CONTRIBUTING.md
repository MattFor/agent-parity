# Contributing

Bug reports, ideas and pull requests are welcome.

## Development setup

`agent-parity` requires Python 3.11+ and has no third-party runtime dependencies.

```sh
git clone https://github.com/MattFor/agent-parity
cd agent-parity
uv venv .venv
uv pip install --python .venv/bin/python -e . ruff basedpyright pytest build twine
```

You can also use `python3 -m venv .venv` and `pip install -e . ruff basedpyright pytest`.

## Before opening a pull request

Run the formatters, linters, type checker and test suite:

```sh
ruff check .
ruff format --check .
basedpyright
pytest
```

All tests run against temporary `HOME` and XDG directories and never touch your real home folder.

If you use pre-commit:

```sh
pre-commit install --install-hooks
```

## Project layout

| Path                         | Contents                                                             |
|------------------------------|----------------------------------------------------------------------|
| `src/agent_parity/agents.py` | Supported agent definitions, binaries and default config paths       |
| `src/agent_parity/config.py` | XDG TOML and environment variable configuration loader               |
| `src/agent_parity/mcp.py`    | MCP config readers, JSON and TOML editors, backups and `mcp install` |
| `src/agent_parity/hosts.py`  | Local and ssh host execution for `status`, `update` and `probe`      |
| `src/agent_parity/cli.py`    | Argument parser and CLI entry point                                  |
| `tests/`                     | Isolated pytest suite                                                |

## Commits

Write commit subjects in the imperative mood, sentence case, without a trailing period and under 72 characters.

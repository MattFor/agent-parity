"""Command-line interface for agent-parity."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence

from . import __version__
from .config import ConfigError, load_config
from .hosts import run_probe, run_status, run_update
from .mcp import McpError, mcp_install, mcp_ls, mcp_set


def build_parser() -> tuple[argparse.ArgumentParser, argparse.ArgumentParser]:
	parser = argparse.ArgumentParser(
		prog='agent-parity',
		description='Keep six coding-agent CLIs in step across machines: versions, updates and MCP server configs.',
	)
	parser.add_argument('-V', '--version', action='version', version=f'%(prog)s {__version__}')
	parser.add_argument(
		'--config',
		metavar='PATH',
		help='path to config.toml (default: $XDG_CONFIG_HOME/agent-parity/config.toml)',
	)

	sub = parser.add_subparsers(dest='command')

	status_p = sub.add_parser('status', help='check agent versions across hosts and list local MCP servers')
	status_p.add_argument('hosts', nargs='*', metavar='HOST', help='target hosts (default: all configured hosts)')

	update_p = sub.add_parser('update', help='update agents on target hosts, then print status')
	update_p.add_argument('hosts', nargs='*', metavar='HOST', help='target hosts (default: all configured hosts)')

	probe_p = sub.add_parser('probe', help='ask each agent one question to verify loaded instructions')
	probe_p.add_argument('--prompt', help='question sent to each agent (overrides [probe] prompt)')
	probe_p.add_argument(
		'--expect',
		action='append',
		default=[],
		metavar='REGEX',
		help='regex that each answer must match (repeatable)',
	)
	probe_p.add_argument('hosts', nargs='*', metavar='HOST', help='target hosts (default: all configured hosts)')

	mcp_p = sub.add_parser('mcp', help='manage MCP servers across all six local agents')
	mcp_sub = mcp_p.add_subparsers(dest='mcp_command')

	mcp_sub.add_parser('ls', help='list MCP servers registered in each local agent')

	add_p = mcp_sub.add_parser('add', help='register a stdio command or streamable HTTP URL in all six agents')
	add_p.add_argument('name', metavar='NAME', help='server name (letters, digits, - and _)')
	add_p.add_argument('target', metavar='CMD_OR_URL', help='executable name/path or https:// URL')
	add_p.add_argument('args', nargs=argparse.REMAINDER, metavar='ARG', help='arguments for a stdio command')

	rm_p = mcp_sub.add_parser('rm', help='remove an MCP server from all six agents')
	rm_p.add_argument('name', metavar='NAME', help='server name to remove')

	inst_p = mcp_sub.add_parser('install', help='install or refresh npm MCP server packages into npm_prefix')
	inst_p.add_argument(
		'pkgs',
		nargs='*',
		metavar='PKG',
		help='npm package names without versions (default: refresh installed)',
	)

	return parser, mcp_p


def main(argv: Sequence[str] | None = None) -> int:
	parser, mcp_p = build_parser()
	ns = parser.parse_args(argv)

	if not ns.command:
		parser.print_help()
		return 0

	try:
		config = load_config(ns.config)
		if ns.command == 'status':
			return 0 if run_status(config, ns.hosts) else 1
		if ns.command == 'update':
			return 0 if run_update(config, ns.hosts) else 1
		if ns.command == 'probe':
			return 0 if run_probe(config, ns.hosts, prompt=ns.prompt, expect=ns.expect) else 1
		if ns.command == 'mcp':
			if ns.mcp_command == 'ls':
				return 0 if mcp_ls(config) else 1
			if ns.mcp_command == 'add':
				mcp_set(config, ns.name, ns.target, ns.args)
				return 0
			if ns.mcp_command == 'rm':
				mcp_set(config, ns.name)
				return 0
			if ns.mcp_command == 'install':
				return mcp_install(config, ns.pkgs)
			mcp_p.print_help()
			return 0
	except (ConfigError, McpError) as exc:
		print(f'agent-parity: {exc}', file=sys.stderr)
		return 2

	return 0

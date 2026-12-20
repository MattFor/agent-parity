"""Shared pytest fixtures that isolate every test from the real user home."""

from __future__ import annotations

import os
from pathlib import Path

import pytest


@pytest.fixture(autouse=True)
def isolated_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
	"""Point HOME and XDG directories at tmp_path and clear AGENT_PARITY_* env vars."""
	home = tmp_path / 'home'
	home.mkdir()
	monkeypatch.setenv('HOME', str(home))
	monkeypatch.setenv('XDG_CONFIG_HOME', str(home / '.config'))
	monkeypatch.setenv('XDG_STATE_HOME', str(home / '.local' / 'state'))
	monkeypatch.setenv('XDG_CACHE_HOME', str(home / '.cache'))
	for key in list(os.environ):
		if key.startswith('AGENT_PARITY_'):
			monkeypatch.delenv(key, raising=False)
	# Keep real NVM scripts out of isolated test shells.
	monkeypatch.setenv('NVM_DIR', str(home / '.nvm'))
	return home

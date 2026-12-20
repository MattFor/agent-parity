"""Keep six coding-agent CLIs in step across machines."""

from importlib.metadata import PackageNotFoundError, version

try:
	__version__ = version('agent-parity')
except PackageNotFoundError:
	__version__ = '1.0.0'

__all__ = ['__version__']

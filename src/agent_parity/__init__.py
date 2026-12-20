"""Keep six coding-agent CLIs in step across machines."""

from importlib.metadata import PackageNotFoundError, version

try:
	__version__ = version('agent-parity')
except PackageNotFoundError:
	__version__ = '0+unknown'

__all__ = ['__version__']

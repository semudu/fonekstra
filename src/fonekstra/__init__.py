"""fonekstra — Local-first Turkish fund portfolio tracker & unified MCP server."""

__version__ = "0.1.0"

from fonekstra._db import PortfolioDB
from fonekstra._service import FonekstraService
from fonekstra._settings import FonekstraSettings, get_settings, reset_settings
from fonekstra.mcp_tools import create_fonekstra_mcp

__all__ = [
    "__version__",
    "FonekstraService",
    "FonekstraSettings",
    "PortfolioDB",
    "create_fonekstra_mcp",
    "get_settings",
    "reset_settings",
]

"""Thin cleanroom MCP server exposing deterministic physics tools over ``pipeline/``."""

from __future__ import annotations

from mcp_server.server import create_server, mcp

__all__ = ["create_server", "mcp"]

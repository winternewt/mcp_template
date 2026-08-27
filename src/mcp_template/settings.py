"""Typed configuration for the MCP server.

Everything has a safe default, so the server boots with no environment set
(important for hosted deployments that start the process before any config
exists, and for casual local users).
Values are read from ``CAKE_*`` environment variables and an optional ``.env``.
"""

from __future__ import annotations

from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict

Mode = Literal["essentials", "extended"]
ToolSearch = Literal["off", "regex", "bm25"]


class Settings(BaseSettings):
    """Server settings sourced from ``CAKE_*`` env vars / ``.env`` (all optional)."""

    model_config = SettingsConfigDict(
        env_prefix="CAKE_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Auth — NEVER required at boot. Resolved per-request (see auth.py).
    api_key: str | None = None
    api_key_header: str = "X-Cake-Api-Key"

    # Hide the key-gated tools from a session until it calls `authenticate`.
    # Off by default: listed-but-refusing keeps them discoverable by an agent
    # that does not have a key yet. See auth.py:hide_gated_tools.
    hide_gated_until_auth: bool = False

    # STARTING tool surface (OPTIONAL pattern). "essentials" keeps the default
    # tool count small to avoid polluting an agent's context; "extended" starts
    # with the opt-in tools in tools/extended.py revealed. Either way a session
    # switches its own surface at runtime with the `set_mode` tool — this only
    # picks where it begins. Drop the axis if your server has one surface.
    mode: Mode = "essentials"

    # Tool discovery (OPTIONAL pattern). "off" lists every registered tool;
    # "regex"/"bm25" replace the listing with search_tools + call_tool so an
    # agent discovers tools on demand. See tool_search.py.
    tool_search: ToolSearch = "off"
    tool_search_max_results: int = 5

    # Transport / network (used by the CLI; overridable per command).
    transport: str = "stdio"
    host: str = "127.0.0.1"
    port: int = 3011

    # Logging (stdlib logging -> stderr; stdout stays a clean JSON-RPC channel).
    log_level: str = "INFO"

    # Domain knob for the cake demo.
    oven_max_temp_c: int = 250

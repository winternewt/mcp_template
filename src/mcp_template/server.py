"""FastMCP server: assembly, CLI, and deployment entrypoints.

The hybrid registration pattern lives in ``build_server``:

* ``register_essentials`` — always (the tools present in every mode).
* ``register_auth``       — always (the per-session ``authenticate`` tool).
* ``register_bakery_cloud`` — auth enforced per call; listed by default, or
  hidden until a session authenticates with ``CAKE_HIDE_GATED_UNTIL_AUTH``.
* ``register_extended``   — OPTIONAL; always registered, hidden unless
  mode == "extended", and switchable per session via the ``set_mode`` tool.
* ``apply_tool_search``   — OPTIONAL; collapses the listing into a search
  interface when ``CAKE_TOOL_SEARCH`` / ``--tool-search`` is regex or bm25.

The server NEVER raises at startup for a missing key (see auth.py).
"""

from __future__ import annotations

import signal
import sys

import typer
from fastmcp import FastMCP

from mcp_template import __version__
from mcp_template.auth import hide_gated_tools, register_auth
from mcp_template.logging_setup import get_logger, setup_logging
from mcp_template.settings import Mode, Settings, ToolSearch
from mcp_template.tool_search import apply_tool_search
from mcp_template.tools.bakery_cloud import register_bakery_cloud
from mcp_template.tools.extended import (
    hide_extended_tools,
    register_extended,
    register_mode_switch,
)
from mcp_template.tools.recipes import register_essentials

log = get_logger()


def build_server(
    mode: Mode | None = None,
    settings: Settings | None = None,
    tool_search: ToolSearch | None = None,
) -> FastMCP:
    """Construct a fresh, fully-wired FastMCP server.

    A factory (not a singleton) so each test / embedding gets an isolated
    instance. Pass ``mode`` / ``tool_search`` to override the matching setting.
    """
    settings = settings or Settings()
    resolved_mode: Mode = mode or settings.mode
    if tool_search is not None:
        settings = settings.model_copy(update={"tool_search": tool_search})
    setup_logging(settings)

    mcp = FastMCP(
        name="Cake MCP Template",
        version=__version__,
        instructions=(
            "A cake-themed FastMCP template. Essentials (recipes + baking) are "
            "always available; run in 'extended' mode for more tools. Bakery "
            "Cloud tools require an API key via the `authenticate` tool."
        ),
    )

    register_essentials(mcp, settings)
    register_auth(mcp, settings)
    register_bakery_cloud(mcp, settings)
    if settings.hide_gated_until_auth:
        hide_gated_tools(mcp)
    # Optional mode axis — delete this block (and tools/extended.py) to drop it.
    # The tools are always registered; `mode` only picks the STARTING surface,
    # so a session can flip its own with `set_mode` without a restart.
    register_extended(mcp, settings)
    register_mode_switch(mcp, settings)
    if resolved_mode == "essentials":
        hide_extended_tools(mcp)
    # Last: a search transform indexes whatever is registered when it runs.
    apply_tool_search(mcp, settings)

    log.info(
        "Server built (mode=%s, tool_search=%s)", resolved_mode, settings.tool_search
    )
    return mcp


# Module-level instance discovered by `fastmcp run` / `fastmcp dev`.
# Safe to import: no key required, no network calls.
mcp = build_server()


# --------------------------------------------------------------------------- #
# Graceful shutdown (ported pattern: clean SIGINT/SIGTERM handling)
# --------------------------------------------------------------------------- #
class GracefulShutdownHandler:
    """Handle SIGINT/SIGTERM so the server stops cleanly; double-signal forces."""

    def __init__(self) -> None:
        self.shutdown_requested = False
        self._orig_sigint = None
        self._orig_sigterm = None

    def register_handlers(self) -> None:
        self._orig_sigint = signal.signal(signal.SIGINT, self._handle)
        self._orig_sigterm = signal.signal(signal.SIGTERM, self._handle)

    def restore_handlers(self) -> None:
        if self._orig_sigint is not None:
            signal.signal(signal.SIGINT, self._orig_sigint)
        if self._orig_sigterm is not None:
            signal.signal(signal.SIGTERM, self._orig_sigterm)

    def _handle(self, signum: int, frame) -> None:
        if self.shutdown_requested:
            log.warning("Force shutdown requested")
            sys.exit(1)
        self.shutdown_requested = True
        name = "SIGINT" if signum == signal.SIGINT else "SIGTERM"
        log.info("Received %s, shutting down gracefully...", name)
        raise KeyboardInterrupt()


def run_with_graceful_shutdown(server: FastMCP, **run_kwargs) -> None:
    """Run ``server.run(**run_kwargs)`` with graceful shutdown handling."""
    handler = GracefulShutdownHandler()
    try:
        handler.register_handlers()
        log.info("Starting server: %s", run_kwargs or "stdio")
        server.run(**run_kwargs)
    except KeyboardInterrupt:
        log.info("Shutdown signal received, cleaning up...")
    except Exception:
        log.exception("Server error")
        raise
    finally:
        handler.restore_handlers()
        log.info("Server stopped")


# --------------------------------------------------------------------------- #
# Typer CLI — `mcp-template [main|stdio|http|sse] --mode ...`
# --------------------------------------------------------------------------- #
app = typer.Typer(add_completion=False, help="Cake MCP Template server.")

_MODE_OPT = typer.Option(None, "--mode", help="essentials | extended")
_SEARCH_OPT = typer.Option(
    None, "--tool-search", help="off | regex | bm25 (collapse the listing into search)"
)


def _run(
    transport: str,
    mode: str | None,
    host: str | None,
    port: int | None,
    tool_search: str | None = None,
) -> None:
    settings = Settings()
    server = build_server(
        mode=mode,  # type: ignore[arg-type]
        settings=settings,
        tool_search=tool_search,  # type: ignore[arg-type]
    )
    kwargs: dict = {"transport": transport}
    if transport != "stdio":
        kwargs["host"] = host or settings.host
        kwargs["port"] = port or settings.port
    run_with_graceful_shutdown(server, **kwargs)


@app.command()
def main(
    mode: str = _MODE_OPT,
    transport: str = typer.Option(None, help="stdio | http | sse"),
    host: str = typer.Option(None, help="Host to bind (network transports)."),
    port: int = typer.Option(None, help="Port to bind (network transports)."),
    tool_search: str = _SEARCH_OPT,
) -> None:
    """Run the server (transport from --transport or CAKE_TRANSPORT)."""
    settings = Settings()
    _run(transport or settings.transport, mode, host, port, tool_search)


@app.command()
def stdio(mode: str = _MODE_OPT, tool_search: str = _SEARCH_OPT) -> None:
    """Run with the stdio transport (for local MCP clients)."""
    _run("stdio", mode, None, None, tool_search)


@app.command()
def http(
    mode: str = _MODE_OPT,
    host: str = typer.Option(None),
    port: int = typer.Option(None),
    tool_search: str = _SEARCH_OPT,
) -> None:
    """Run with the streamable-HTTP transport."""
    _run("http", mode, host, port, tool_search)


@app.command()
def sse(
    mode: str = _MODE_OPT,
    host: str = typer.Option(None),
    port: int = typer.Option(None),
    tool_search: str = _SEARCH_OPT,
) -> None:
    """Run with the (legacy) SSE transport."""
    _run("sse", mode, host, port, tool_search)


def cli_app() -> None:
    """Console-script entrypoint (see [project.scripts])."""
    app()


if __name__ == "__main__":
    app()

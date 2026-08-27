"""Runtime, per-session authentication for key-gated tools.

Design goals (multi-user safe):

* The server ALWAYS boots — a missing key is never a startup error. That keeps
  it deployable behind hosts that start the process before any config exists,
  and it is friendly for casual local users.
* A key is resolved PER REQUEST, never stored in a server-global mutable field.
  Resolution precedence:
    1. per-request HTTP header (``settings.api_key_header``)  -> multi-user safe
    2. FastMCP session state (written by ``authenticate``)
    3. ``CAKE_API_KEY`` env (single-tenant / local default)
* Session state is FastMCP's own store (``ctx.set_state`` / ``ctx.get_state``):
  keys are automatically namespaced by ``ctx.session_id``, so one client can
  never read or clobber another client's key. No hand-rolled session dict.

Two things worth knowing about that store: entries expire after 24h, after which
gated tools ask for a key again; and the default backend is an in-process
``MemoryStore``, so a multi-process HTTP deployment must pass a shared one —
``FastMCP(session_state_store=...)``, e.g. Redis via ``py-key-value`` — or a
session's key will be invisible to the worker that fields its next request.

Tool VISIBILITY is a separate question from tool AUTHORIZATION. By default the
gated tools are listed to everyone and refuse politely per call, so an agent can
discover them before it has a key. Set ``CAKE_HIDE_GATED_UNTIL_AUTH=true`` to
hide them from a session until it authenticates (see ``hide_gated_tools``).
Note ``mcp.enable()``/``disable()`` are SERVER-GLOBAL — only the session-scoped
``ctx.enable_components()`` is safe to drive from a single client's request.
"""

from __future__ import annotations

from fastmcp import Context, FastMCP
from mcp.types import ToolAnnotations

from mcp_template.logging_setup import get_logger
from mcp_template.models import AuthResult, OpResult
from mcp_template.settings import Settings

log = get_logger()

# Tools tagged with this are key-gated.
GATED_TAG = "bakery_cloud"
GATED_TOOLS = ["order_custom_cake", "delivery_status"]

# Session-state key. FastMCP prefixes it with the session id for us.
STATE_KEY = "cake_api_key"


def _header_key(settings: Settings) -> str | None:
    """Read the API key from the current HTTP request header, if any."""
    try:
        from fastmcp.server.dependencies import get_http_request

        request = get_http_request()
    except Exception:
        return None  # not an HTTP request (stdio / in-memory)
    return request.headers.get(settings.api_key_header)


async def resolve_api_key(ctx: Context, settings: Settings) -> str | None:
    """Resolve the API key for THIS request (see module docstring for order).

    Gated tools call this and return a friendly ``OpResult`` on ``None`` rather
    than raising, so agents get an actionable message.
    """
    return _header_key(settings) or await ctx.get_state(STATE_KEY) or settings.api_key


def _valid(key: str) -> bool:
    """Dummy validation. Replace with a real check against your service."""
    return bool(key) and key.startswith("cake_")


def unauthenticated_result(settings: Settings) -> OpResult:
    return OpResult(
        success=False,
        message=(
            "This tool needs an API key. Call `authenticate` with a key for this "
            f"session, send the `{settings.api_key_header}` header (HTTP), or set "
            "CAKE_API_KEY in the environment."
        ),
    )


def hide_gated_tools(mcp: FastMCP) -> None:
    """Hide the gated tools until a session authenticates (opt-in).

    Disabling by tag is server-global, which is exactly what we want as the
    *starting* state: nobody sees the gated tools. ``authenticate`` then calls
    ``ctx.enable_components(tags={GATED_TAG})``, which is scoped to the calling
    session only — other clients stay in the dark, and the authenticated one
    gets a ``tools/list_changed`` notification.

    Tradeoff, and the reason this is off by default: a session that has not
    authenticated cannot discover these tools at all, and calling one by name
    fails with "Unknown tool" instead of the friendly refusal.
    """
    mcp.disable(tags={GATED_TAG})


def register_auth(mcp: FastMCP, settings: Settings) -> None:
    """Register the always-on ``authenticate`` tool (per-session scope)."""

    @mcp.tool(
        annotations=ToolAnnotations(
            title="Authenticate (this session)",
            readOnlyHint=False,
            idempotentHint=True,
            destructiveHint=False,
        )
    )
    async def authenticate(api_key: str, ctx: Context) -> AuthResult:
        """Provide an API key to unlock the Bakery Cloud tools for THIS session.

        The key is stored only against your own session and is never shared with
        other clients. Demo keys start with ``cake_`` (e.g. ``cake_demo123``).
        """
        if not _valid(api_key):
            return AuthResult(
                authenticated=False,
                message="Invalid key. Demo keys must start with 'cake_'.",
            )
        await ctx.set_state(STATE_KEY, api_key)
        if settings.hide_gated_until_auth:
            # Session-scoped: reveals the gated tools to THIS client only.
            await ctx.enable_components(tags={GATED_TAG})
        log.info("Session %s authenticated", ctx.session_id)
        return AuthResult(
            authenticated=True,
            unlocked_tools=GATED_TOOLS,
            message="Authenticated. Bakery Cloud tools are now usable in this session.",
        )

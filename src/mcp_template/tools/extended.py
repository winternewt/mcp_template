"""EXTENDED — the opt-in half of the mode pattern (OPTIONAL).

These tools are always registered but tagged ``extended``, and the server
disables that tag at startup unless ``CAKE_MODE=extended`` / ``--mode extended``.
Casual clients therefore don't pay the context cost of a larger tool list.

``CAKE_MODE`` only picks the STARTING surface: a session flips its own surface
at runtime with the ``set_mode`` tool, which is why the tools are registered
either way. That matters locally as much as anywhere — a stdio server picked its
mode when the client launched it, and short of restarting the client there was
no way to change it. ``ctx.enable_components``/``disable_components`` are
session-scoped, so the flip reaches the calling client and nobody else, and it
arrives as a ``tools/list_changed`` notification.

One tool lives here on purpose: it is a *demonstration* of the pattern, not a
tier to fill up. Add a second only when a tool is genuinely too niche for the
essentials surface.

**This whole axis is optional.** To drop it: delete this module, the
``register_extended``/``register_mode_switch`` calls in ``server.py``, ``mode``
in ``settings.py``, and the ``--mode`` CLI option. Nothing else depends on it.
"""

from __future__ import annotations

from fastmcp import Context, FastMCP
from fastmcp.exceptions import ToolError
from mcp.types import ToolAnnotations

from mcp_template.logging_setup import get_logger
from mcp_template.models import ModeResult, Recipe
from mcp_template.settings import Mode, Settings
from mcp_template.tools.data import RECIPES, recipe_names

log = get_logger()

# Tools tagged with this are the extended surface.
EXTENDED_TAG = "extended"
EXTENDED_TOOLS = ["scale_recipe"]


def register_extended(mcp: FastMCP, settings: Settings) -> None:
    """Register the extended-only cake tools."""

    @mcp.tool(
        tags={EXTENDED_TAG},
        annotations=ToolAnnotations(title="Scale recipe", readOnlyHint=True),
    )
    def scale_recipe(name: str, servings: int) -> Recipe:
        """Scale a recipe to a target number of servings (>= 1)."""
        if servings < 1:
            raise ToolError("servings must be >= 1.")
        base = RECIPES.get(name)
        if base is None:
            raise ToolError(
                f"Unknown recipe '{name}'. Available: {', '.join(recipe_names())}."
            )
        factor = servings / base.servings

        def scale_line(line: str) -> str:
            # Naive: scale a leading integer/float quantity if present.
            head, _, rest = line.partition(" ")
            try:
                qty = float(head.rstrip("g").rstrip("ml"))
            except ValueError:
                return line
            unit = head[len(str(int(qty))):] if head[-1].isalpha() else ""
            return f"{round(qty * factor)}{unit} {rest}".strip()

        return base.model_copy(
            update={
                "servings": servings,
                "ingredients": [scale_line(line) for line in base.ingredients],
            }
        )


def hide_extended_tools(mcp: FastMCP) -> None:
    """Start with the extended surface hidden (server-global, startup only)."""
    mcp.disable(tags={EXTENDED_TAG})


def register_mode_switch(mcp: FastMCP, settings: Settings) -> None:
    """Register ``set_mode``: change THIS session's tool surface at runtime."""

    @mcp.tool(
        annotations=ToolAnnotations(
            title="Set tool surface (this session)",
            readOnlyHint=False,
            idempotentHint=True,
            destructiveHint=False,
        )
    )
    async def set_mode(mode: Mode, ctx: Context) -> ModeResult:
        """Switch this session between the 'essentials' and 'extended' surfaces.

        'extended' adds the opt-in tools; 'essentials' sheds them again to keep
        the tool list short. The change applies to your session only, takes
        effect immediately (no restart), and is announced with a
        `tools/list_changed` notification.
        """
        if mode == "extended":
            await ctx.enable_components(tags={EXTENDED_TAG})
            message = f"Extended tools available: {', '.join(EXTENDED_TOOLS)}."
        else:
            await ctx.disable_components(tags={EXTENDED_TAG})
            message = "Back to the essentials surface; extended tools hidden."
        log.info("Session %s switched to mode=%s", ctx.session_id, mode)
        return ModeResult(
            mode=mode,
            extended_tools=EXTENDED_TOOLS if mode == "extended" else [],
            message=message,
        )

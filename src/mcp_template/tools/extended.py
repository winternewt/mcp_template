"""EXTENDED — the opt-in half of the mode pattern (OPTIONAL).

These tools are registered ONLY when mode == "extended", so casual clients don't
pay the context cost of a larger tool list. Power users opt in via
``CAKE_MODE=extended`` / ``--mode extended``.

One tool lives here on purpose: it is a *demonstration* of the pattern, not a
tier to fill up. Add a second only when a tool is genuinely too niche for the
essentials surface.

**This whole axis is optional.** To drop it: delete this module, the
``register_extended`` call in ``server.py``, ``mode`` in ``settings.py``, and the
``--mode`` CLI option. Nothing else depends on it.
"""

from __future__ import annotations

from fastmcp import FastMCP
from fastmcp.exceptions import ToolError
from mcp.types import ToolAnnotations

from mcp_template.models import Recipe
from mcp_template.settings import Settings
from mcp_template.tools.data import RECIPES, recipe_names


def register_extended(mcp: FastMCP, settings: Settings) -> None:
    """Register the extended-only cake tools."""

    @mcp.tool(
        tags={"extended"},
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

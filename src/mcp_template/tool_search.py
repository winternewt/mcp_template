"""OPTIONAL — collapse the tool catalog into an on-demand search interface.

The mode axis (essentials/extended) decides what exists at startup and the auth
axis decides what a session may use; this is the third lever, and it scales
where the other two don't: instead of listing N tools, the server lists two
synthetic ones — ``search_tools`` and ``call_tool`` — and the agent discovers
the rest by querying. Enable it with ``CAKE_TOOL_SEARCH=regex|bm25`` (or
``--tool-search``); it is ``off`` by default.

Which strategy:

* ``regex``  — case-insensitive substring match over name, description and
  parameter docs. Zero overhead, deterministic, and blunt: a search for "bake"
  also matches ``authenticate``, whose description mentions the *Bakery* Cloud.
* ``bm25``   — Okapi BM25 relevance ranking over the same text, with a lazily
  built in-memory index. Better for natural-language queries.

Worth knowing before turning this on:

* This is a FastMCP-side transform, not an MCP protocol feature. Clients need
  to know nothing about it — they just see two tools.
* Unlisted tools stay directly callable by name, but a client cannot validate
  their structured output against a schema it never received: FastMCP's own
  client degrades ``result.data`` from a typed model to a plain dict. Callers
  that want typed results should go through ``call_tool``.
* Search respects auth and visibility, so it composes with
  ``CAKE_HIDE_GATED_UNTIL_AUTH``: a session that has not authenticated does not
  find the gated tools, and does find them right after it does.
* Only tools are replaced. Resources and prompts list as usual.
* At this template's size search costs more than it saves — it earns its keep
  once the catalog runs to dozens of tools.
"""

from __future__ import annotations

from fastmcp import FastMCP

from mcp_template.logging_setup import get_logger
from mcp_template.settings import Settings

log = get_logger()

# Tools pinned into the listing even when search is on: the control plane, which
# has to be discoverable without a search. `authenticate` is the way in — a
# client that cannot see it cannot unlock anything — and `set_mode` is the only
# hint that an extended surface exists at all, since tools hidden by the mode
# axis are invisible to search too. (Drop `set_mode` here if you delete the mode
# axis; an unmatched name is simply ignored.)
ALWAYS_VISIBLE = ["authenticate", "set_mode"]


def apply_tool_search(mcp: FastMCP, settings: Settings) -> None:
    """Add the configured search transform. A no-op when ``tool_search`` is off.

    Call this LAST in ``build_server`` — a search transform indexes whatever
    tools are registered by the time it runs.
    """
    if settings.tool_search == "off":
        return

    from fastmcp.server.transforms.search import (
        BM25SearchTransform,
        RegexSearchTransform,
    )

    cls = BM25SearchTransform if settings.tool_search == "bm25" else RegexSearchTransform
    mcp.add_transform(
        cls(
            max_results=settings.tool_search_max_results,
            always_visible=list(ALWAYS_VISIBLE),
        )
    )
    log.info(
        "Tool search enabled (%s, max_results=%d)",
        settings.tool_search,
        settings.tool_search_max_results,
    )

"""CAKE_TOOL_SEARCH: the listing collapses into search_tools + call_tool."""

from __future__ import annotations

import json

from mcp_template.settings import Settings

SYNTHETIC = {"search_tools", "call_tool"}


async def _names(client) -> set[str]:
    return {t.name for t in await client.list_tools()}


async def _search(client, **params) -> list[str]:
    result = await client.call_tool("search_tools", params)
    return [t["name"] for t in json.loads(result.content[0].text)]


async def test_off_by_default(essentials_client):
    names = await _names(essentials_client)
    assert not (SYNTHETIC & names)
    assert "list_recipes" in names


async def test_regex_search_replaces_the_listing(make_client):
    async with make_client(settings=Settings(tool_search="regex")) as client:
        # Only the two synthetic tools, plus the pinned control plane.
        assert await _names(client) == SYNTHETIC | {"authenticate", "set_mode"}
        assert "list_recipes" in await _search(client, pattern="recipe")


async def test_bm25_ranks_a_natural_language_query(make_client):
    settings = Settings(tool_search="bm25")
    async with make_client(mode="extended", settings=settings) as client:
        found = await _search(client, query="scale a recipe to more servings")
        assert found[0] == "scale_recipe"


async def test_max_results_is_honoured(make_client):
    settings = Settings(tool_search="bm25", tool_search_max_results=2)
    async with make_client(settings=settings) as client:
        assert len(await _search(client, query="recipe cake bake")) == 2


async def test_unlisted_tools_stay_callable(make_client):
    """Search controls discovery, not access — directly and via the proxy."""
    async with make_client(settings=Settings(tool_search="regex")) as client:
        direct = await client.call_tool("get_recipe", {"name": "lemon-drizzle"})
        assert direct.data["name"] == "lemon-drizzle"

        proxied = await client.call_tool(
            "call_tool", {"name": "get_recipe", "arguments": {"name": "classic-sponge"}}
        )
        assert proxied.data["name"] == "classic-sponge"


async def test_search_respects_hidden_gated_tools(make_client):
    """Composes with CAKE_HIDE_GATED_UNTIL_AUTH: no key, no discovery."""
    settings = Settings(tool_search="bm25", hide_gated_until_auth=True)
    async with make_client(settings=settings) as client:
        query = "order a custom cake and check delivery"
        assert "order_custom_cake" not in await _search(client, query=query)

        await client.call_tool("authenticate", {"api_key": "cake_demo123"})
        assert "order_custom_cake" in await _search(client, query=query)

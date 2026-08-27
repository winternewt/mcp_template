"""The exposed tool surface depends on the selected mode."""

from __future__ import annotations


async def _tool_names(client) -> set[str]:
    return {t.name for t in await client.list_tools()}


async def test_essentials_surface(essentials_client):
    names = await _tool_names(essentials_client)
    # Always-on essentials + auth + (listed) gated tools.
    assert {"list_recipes", "get_recipe", "bake_cake", "authenticate"} <= names
    # Extended-only tools must NOT be present in essentials mode.
    assert "scale_recipe" not in names


async def test_extended_superset(essentials_client, extended_client):
    essentials = await _tool_names(essentials_client)
    extended = await _tool_names(extended_client)
    assert essentials <= extended
    assert "scale_recipe" in extended


async def test_mode_switch_is_listed_in_both_modes(essentials_client, extended_client):
    assert "set_mode" in await _tool_names(essentials_client)
    assert "set_mode" in await _tool_names(extended_client)


async def test_set_mode_reveals_extended_tools_at_runtime(essentials_client):
    """No restart: a session opts into the extended surface mid-connection."""
    assert "scale_recipe" not in await _tool_names(essentials_client)

    result = await essentials_client.call_tool("set_mode", {"mode": "extended"})
    assert result.data.mode == "extended"
    assert "scale_recipe" in result.data.extended_tools

    assert "scale_recipe" in await _tool_names(essentials_client)
    scaled = await essentials_client.call_tool(
        "scale_recipe", {"name": "classic-sponge", "servings": 16}
    )
    assert scaled.data.servings == 16


async def test_set_mode_sheds_extended_tools_again(extended_client):
    """The switch works downwards too — shed tools to shrink the context."""
    assert "scale_recipe" in await _tool_names(extended_client)

    await extended_client.call_tool("set_mode", {"mode": "essentials"})
    assert "scale_recipe" not in await _tool_names(extended_client)


async def test_set_mode_is_scoped_to_the_calling_session(make_client):
    async with make_client() as a, make_client() as b:
        await a.call_tool("set_mode", {"mode": "extended"})
        assert "scale_recipe" in await _tool_names(a)
        assert "scale_recipe" not in await _tool_names(b)

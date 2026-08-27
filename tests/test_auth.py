"""Auth is per-session: no cross-client key bleed, no exceptions."""

from __future__ import annotations

from mcp_template.settings import Settings


async def test_gated_tool_listed_but_blocked_without_key(essentials_client):
    names = {t.name for t in await essentials_client.list_tools()}
    assert "order_custom_cake" in names  # listed, not hidden

    result = await essentials_client.call_tool(
        "order_custom_cake", {"recipe": "classic-sponge", "message": "hi"}
    )
    assert result.data.success is False
    assert "authenticate" in result.data.message.lower()


async def test_authenticate_unlocks_within_session(essentials_client):
    auth = await essentials_client.call_tool(
        "authenticate", {"api_key": "cake_demo123"}
    )
    assert auth.data.authenticated is True

    result = await essentials_client.call_tool(
        "order_custom_cake", {"recipe": "classic-sponge", "message": "hi"}
    )
    assert result.data.success is True
    assert result.data.data["order_id"].startswith("order_")


async def test_invalid_key_rejected(essentials_client):
    auth = await essentials_client.call_tool("authenticate", {"api_key": "wrong"})
    assert auth.data.authenticated is False


async def test_session_isolation(make_client):
    """A key set in one session must NOT leak into another session."""
    async with make_client() as a, make_client() as b:
        await a.call_tool("authenticate", {"api_key": "cake_demo123"})

        # Session A is authenticated.
        ra = await a.call_tool(
            "order_custom_cake", {"recipe": "lemon-drizzle", "message": "x"}
        )
        assert ra.data.success is True

        # Session B never authenticated -> still blocked.
        rb = await b.call_tool(
            "order_custom_cake", {"recipe": "lemon-drizzle", "message": "x"}
        )
        assert rb.data.success is False


async def test_state_is_not_shared_between_servers(make_client):
    """Session state is namespaced per session, so a fresh server sees nothing."""
    async with make_client() as a:
        await a.call_tool("authenticate", {"api_key": "cake_demo123"})
    async with make_client() as b:
        result = await b.call_tool(
            "order_custom_cake", {"recipe": "lemon-drizzle", "message": "x"}
        )
        assert result.data.success is False


# --- CAKE_HIDE_GATED_UNTIL_AUTH=true: visibility, not just enforcement -------- #


def _hidden_settings() -> Settings:
    return Settings(hide_gated_until_auth=True)


async def test_hidden_mode_hides_gated_tools_until_authenticated(make_client):
    async with make_client(settings=_hidden_settings()) as client:
        assert "order_custom_cake" not in {t.name for t in await client.list_tools()}

        await client.call_tool("authenticate", {"api_key": "cake_demo123"})

        assert "order_custom_cake" in {t.name for t in await client.list_tools()}
        result = await client.call_tool(
            "order_custom_cake", {"recipe": "classic-sponge", "message": "hi"}
        )
        assert result.data.success is True


async def test_hidden_mode_unlock_is_per_session(make_client):
    """Revealing the tools for one session must not reveal them to another."""
    settings = _hidden_settings()
    async with make_client(settings=settings) as a, make_client(settings=settings) as b:
        await a.call_tool("authenticate", {"api_key": "cake_demo123"})
        assert "order_custom_cake" in {t.name for t in await a.list_tools()}
        assert "order_custom_cake" not in {t.name for t in await b.list_tools()}


async def test_hidden_mode_invalid_key_does_not_reveal(make_client):
    async with make_client(settings=_hidden_settings()) as client:
        auth = await client.call_tool("authenticate", {"api_key": "wrong"})
        assert auth.data.authenticated is False
        assert "order_custom_cake" not in {t.name for t in await client.list_tools()}

# AGENTS.md

Guidance for coding agents (Claude Code, Cursor, Codex, Antigravity, …) working
in this repository. Humans: see `README.md`.

## What this is

A template for a **uv + FastMCP** server. The demo domain is cake/baking — swap
it for your own. Keep the patterns; replace the tools.

## Commands (prefer these)

```bash
uv sync                 # install deps (incl. dev)
uv run pytest           # run tests (fast, in-memory — no network)
uv run ruff check .     # lint
uv run ruff format .    # format
uv run pyright          # type-check
uv run mcp-template stdio          # run over stdio
uv run mcp-template http --port 3011   # run over HTTP
uv run fastmcp dev fastmcp.json    # MCP Inspector (interactive)
```

`just <recipe>` wraps all of the above if `just` is installed.

**Always run `uv run pytest` and `uv run ruff check .` after changing code.**

## Architecture (read before editing)

- `src/mcp_template/server.py` — `build_server(mode, settings)` factory wires
  everything; module-level `mcp` is the instance `fastmcp run`/`dev` discover.
  Typer CLI + graceful shutdown live here too.
- `src/mcp_template/settings.py` — `pydantic-settings`; all fields default, so
  the server **never** requires env at boot.
- `src/mcp_template/auth.py` — per-request API-key resolution, backed by
  FastMCP session state (`ctx.set_state`/`get_state`), plus `authenticate`.
- `src/mcp_template/tool_search.py` — optional search transform that replaces
  the tool listing with `search_tools` + `call_tool`.
- `src/mcp_template/tools/` — tools grouped by tier (see below).
- `src/mcp_template/models.py` — Pydantic models = typed tool I/O.
- `tests/` — in-memory `Client(transport=build_server(...))`.

## The two gating axes (the core patterns)

1. **Mode (essentials vs extended)** — controls which tools a session *sees*.
   **This axis is OPTIONAL** — it ships with a single extended tool
   (`scale_recipe`) to demonstrate the shape. Drop it (delete
   `tools/extended.py`, its `register_extended`/`register_mode_switch` calls,
   `mode` in `settings.py`, and the `--mode` option) if your server has one
   surface.
   - Essentials (`tools/recipes.py`) are registered and visible in every mode.
   - Extended (`tools/extended.py`) are **always registered**, tagged
     `extended`, and hidden at startup unless `mode == "extended"` (`CAKE_MODE`
     / `--mode`).
   - `mode` therefore picks the STARTING surface only. The `set_mode` tool flips
     the calling session at runtime — `ctx.enable_components(tags={"extended"})`
     / `disable_components` — with no restart and no effect on other clients.
     Registering the tools unconditionally is what makes that possible; do not
     "optimize" it back into a startup-time `if`.
   - Why: a smaller default tool list = less context pollution for the agent.
   - Keep extended small: prefer essentials unless a tool is genuinely niche.
2. **Auth (per session)** — controls whether key-gated tools *work*.
   - Gated tools (`tools/bakery_cloud.py`, tag `bakery_cloud`) are listed by
     default but enforce a key **per call** via `await resolve_api_key(ctx, settings)`.
   - Key precedence: `X-Cake-Api-Key` header → FastMCP session state (written by
     the `authenticate` tool) → `CAKE_API_KEY` env.
   - No key? The tool returns a friendly `OpResult(success=False)`, never raises.
   - **Never** store a key in server-global state. `ctx.set_state` is the store:
     FastMCP namespaces it by `ctx.session_id`, entries expire after 24h, and a
     multi-process HTTP deployment needs a shared `session_state_store=`.
   - Visibility is a *separate* axis from authorization, and the two enable APIs
     are not interchangeable: `mcp.enable()`/`disable()` are **server-global**
     (startup only — using them per user would leak tools across clients), while
     `ctx.enable_components()` is **session-scoped**. `CAKE_HIDE_GATED_UNTIL_AUTH=true`
     combines them: disable by tag at startup, reveal per session in
     `authenticate`. Off by default — hidden tools can't be discovered, and a
     call by name gets "Unknown tool" instead of the friendly refusal.

### Third lever: tool search (optional, off)

`CAKE_TOOL_SEARCH=regex|bm25` / `--tool-search` swaps the whole listing for
`search_tools` + `call_tool` (`tool_search.py`). Where the mode axis prunes the
catalog by hand, this scales to catalogs no agent should see in full. Notes:
unlisted tools stay callable but lose client-side output-schema validation
(`result.data` becomes a dict); `authenticate` is pinned visible; search
respects auth and visibility, so it composes with the gating above. Apply it
LAST in `build_server` — a transform indexes what is registered when it runs.

## How to add a tool

1. Pick the tier: essentials (always, the default choice), extended (opt-in —
   only if the tool is too niche for the default surface), or key-gated.
   Extended tools must be tagged `extended` AND listed in `EXTENDED_TOOLS`
   (`tools/extended.py`), which is what `set_mode` reports back to the caller.
2. Add a function inside the matching `register_*` function with type hints, a
   docstring (becomes the description), and `ToolAnnotations`
   (`readOnlyHint`/`idempotentHint`/`destructiveHint`).
3. Return a Pydantic model from `models.py` for structured output.
4. Key-gated tools: make them `async def`, take `ctx: Context`, `await
   resolve_api_key(ctx, settings)`, and return `unauthenticated_result(settings)`
   when it's `None`. Tag them `bakery_cloud`. Keep `GATED_TOOLS` in `auth.py`
   in sync.
5. Add a test in `tests/` using the in-memory client.

## Conventions

- Keep the **essentials** surface small and obvious, and the **extended** one
  smaller still (one tool today — it exists to show the pattern).
- Tools should **return structured `OpResult`/models on failure**, not raise,
  unless the input is malformed (then `ToolError` is fine).
- Server-side logs use stdlib `logging` and **must** go to stderr
  (`logging_setup.py`); client-facing messages use `ctx.info`/`ctx.report_progress`.
- Line length 100; ruff rules in `pyproject.toml`.

## Background tasks

`bake_cake` is a real MCP background task (`@mcp.tool(task=True)`): the client
gets a task id immediately, polls for status, and gets the result when done.
Powered by the `fastmcp[tasks]` extra (a core dependency here). The default
backend is **in-memory** (`memory://`) — zero config, no Redis, embedded worker.
For distributed/persistent tasks set `FASTMCP_DOCKET_URL=redis://...`. Add
`task=True` to any tool to make it a background task. `await client.call_tool(...)`
transparently submits, polls, and returns the final result.

## Renaming the template

Rename the dist (`pyproject.toml` `name`) and the package dir
`src/mcp_template/`; update imports, `[project.scripts]`, `fastmcp.json` source
path, and the `.mcp.json`/`.cursor`/`.vscode` configs. Change the `CAKE_` env
prefix in `settings.py`.

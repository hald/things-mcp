# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Commands

### Development Setup
```bash
# Install dependencies (uses uv package manager)
uv sync --extra test   # plain `uv sync` removes pytest, so `uv run pytest` then fails

# Run the MCP server (stdio transport, default)
uv run things-mcp

# Run with HTTP transport (requires a bearer token of at least 32 characters; THINGS_MCP_HOST / THINGS_MCP_PORT
# default to 127.0.0.1:8000; see .env.example)
THINGS_MCP_TRANSPORT=http THINGS_MCP_AUTH_TOKEN=<token> uv run things-mcp

# Build the Claude Desktop .mcpb bundle (needs `npm install -g @anthropic-ai/mcpb`).
# The bundle is only manifest.json plus a stub: it runs `uvx things-mcp`, so it uses the PyPI release, not local code.
./build_mcpb.sh
```

### Testing

```bash
# Run all tests
uv run pytest

# Run tests with verbose output
uv run pytest -v

# Run specific test file
uv run pytest tests/test_url_scheme.py

# Run tests matching a pattern
uv run pytest -k "test_format"
```

All tests mock things.py and the shell/`osascript` calls, so they run without Things installed. `docs/mcp_integration_test_plan.md` is a manual checklist for testing against a real Things install.

## Architecture Overview

This is a Model Context Protocol (MCP) server that lets MCP clients read and write Things 3 data on macOS.

1. **src/things_mcp/server.py** - Main MCP server implementation using FastMCP (4.x)
   - Defines all MCP tools for interacting with Things
   - List views (inbox, today, upcoming, etc.)
   - CRUD operations for todos/projects/areas (Areas have create/read/update only: there is no delete tool, by design)
   - Search and tag operations
   - Implements Someday project filtering to match Things UI behavior
   - **Pagination + structured responses**: the list/search read tools accept optional `limit`/`offset` and return a FastMCP `ToolResult` carrying both a human-readable text channel and a `structured_content` envelope `{items, count, total, offset, limit}`. Two helpers drive this: `_paginate_format` (text) and `_paginate_result` (wraps text + JSON-safe structured data); `_error_result` wraps early-return/validation errors. `get_tag_usage` stays a plain string because it is a compact report, not a list.

2. **src/things_mcp/url_scheme.py** - Things URL scheme + AppleScript implementation
   - Constructs Things URLs for various operations
   - Runs URLs with `open -g` (argv list, no shell) so Things stays in the background
   - Handles authentication tokens for update operations
   - `add_area`/`update_area` use AppleScript (`osascript`) because the Things URL scheme has no area commands.
   - To prevent injection, all user-supplied strings are escaped (`\` then `"`) before being embedded in the AppleScript string literal.
   - `osascript` is invoked with an argv list, not through a shell.

3. **src/things_mcp/formatters.py** - Data formatting utilities
   - Converts Things database objects to human-readable text
   - Handles nested data (projects within areas, checklist items, etc.)

4. **tests/** - Unit test suite
   - **conftest.py** - Pytest fixtures and mock data
   - **_helpers.py** - `tool_text()` reads the text channel from a `ToolResult` (or a plain-string result) so text assertions work across both return shapes
   - **test_url_scheme.py** - Tests for URL construction
   - **test_http_auth.py** - Tests for HTTP bearer-token auth (incl. FastMCP's real Starlette app)
   - **test_formatters.py** - Tests for data formatting
   - **test_things_server.py** - Tests for server tools (incl. pagination + structured-content shape)
   - **test_tool_annotations.py** - Every tool has a title and the expected read/create/edit hints
   - **test_things_server_headings.py** - Tests for heading functionality
   - **test_someday_filtering.py** - Tests for Someday project filtering
   - **test_mcp_server_filtering.py** - Integration tests for MCP server filtering
   - **test_repeating_templates.py** - Tests for repeating to-do templates (`get_repeating_templates`, templates in `get_upcoming`)

## Key Implementation Details

- Uses things.py library for reading Things SQLite database
- **Repeating to-dos**: `get_repeating_templates` and `get_upcoming` read templates through `things.tasks(is_repeating_template=True)` / `things.upcoming()` (things.py 1.1.0+). The server never queries the Things SQLite file directly
- Write operations use the Things URL scheme API, except Area create/update which use AppleScript (`osascript`)
- FastMCP (4.x) provides the MCP protocol implementation. `ToolResult` is imported from `fastmcp.tools` (the 3.x path `fastmcp.tools.tool` no longer exists).
- Read tools return a `ToolResult` (human-readable text + `structured_content`), and their error paths return one too, via `_error_result` (`structured_content` is `{"error": msg}`). Write tools and `get_tag_usage` return plain strings.
- `_validate_pagination` checks `limit`/`offset` before a read tool runs.
- Formatters fetch related items (project, heading, area) through `_get`/`_safe_get` in `formatters.py`, not `things.get` directly. `_paginate_format` wraps each page in `lookup_cache()`, so a uuid is fetched once per tool call; the cache does not outlive the call.
- Tasks from Someday projects are filtered out of Today, Upcoming, and Anytime views to match the Things UI behavior.
- Pytest configuration in pyproject.toml (`asyncio_mode = "auto"`, so async tests need no marker)
- Supports stdio (default) and HTTP transport modes. HTTP mode fails closed: `main()` installs `BearerTokenVerifier` from `THINGS_MCP_AUTH_TOKEN` and exits if the token is missing or shorter than 32 characters

## Things URL Scheme Authentication

Update commands need the auth token, which the server reads from the Things database with `things.token()`. Get it through `url_scheme.require_auth_token()`, which raises `AuthTokenUnavailable` when the token is missing or can't be read. Things ignores an update without the token and the URL handoff can't detect that, so update tools catch the exception and return its message instead of sending the URL.

## References

- Things URL scheme: https://culturedcode.com/things/support/articles/2803573/
- Things AppleScript guide: https://culturedcode.com/things/support/articles/4562654/
- The AppleScript dictionary the app ships with, which defines every class, property and command (for example `area` inherits `id` and `name` from `list`): `/Applications/Things3.app/Contents/Resources/Things.sdef`

## Adding or Changing Tools

A tool lives in more than one place. Keep these in sync:
- `server.py` (the `@mcp.tool` definition)
- `manifest.json` `tools` list (name and description shown in Claude Desktop)
- README "Available Tools" and "Tool Parameters" sections
- CHANGELOG entry

## Releases

The version string appears in `pyproject.toml`, `manifest.json` and `uv.lock`; bump all three together and add a dated `CHANGELOG.md` section.

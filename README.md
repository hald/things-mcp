# Things MCP Server

> [!IMPORTANT]
> **Things now has an official MCP server.** Cultured Code [announced it](https://culturedcode.com/things/blog/2026/12/hi-there-mcp/) as a public beta with Things 3.26. If you're setting up MCP for Things today, start there: [setup instructions](https://culturedcode.com/things/help/mcp/).
>
> Version 0.9.0 is planned as the last feature release of this project. It still works, and you can keep using it while the official server is in beta. Thank you to everyone who contributed, reported issues, and used it over the last two years.

This [Model Context Protocol (MCP)](https://modelcontextprotocol.io/introduction) server lets you use ChatGPT, Codex, Claude Desktop, and other MCP clients to interact with your task management data in [Things 3](https://culturedcode.com/things) from Cultured Code. You can ask your assistant to create tasks, analyze projects, help manage priorities, and more.

This server uses the [Things.py](https://github.com/thingsapi/things.py) library and the [Things URL Scheme](https://culturedcode.com/things/help/url-scheme/).

## Support the Project

If you find this project helpful, consider supporting its development:

[![ko-fi](https://ko-fi.com/img/githubbutton_sm.svg)](https://ko-fi.com/haldick)

## Features

- Access to all major Things lists (Inbox, Today, Upcoming, etc.)
- Project and area management
- Tag operations
- Advanced search capabilities
- Recent items
- Detailed item information including checklists
- Support for nested data (projects within areas, todos within projects)
- Someday project filtering: tasks in Someday projects are automatically excluded from Today, Upcoming, and Anytime views, matching Things UI behavior


## Installation

### Prerequisites
- macOS (Things 3 is Mac-only)
- Things 3 app with "Enable Things URLs" turned on (Settings → General)
- An MCP client, such as the ChatGPT desktop app, Codex, Claude Desktop, or Claude Code
- [uv](https://docs.astral.sh/uv/) Python package manager: `brew install uv`

### Install via uvx (Any MCP Client)

Things MCP is published on PyPI and can be run directly with `uvx`:

```bash
uvx things-mcp
```

Configure your MCP client to use `uvx` with `things-mcp` as the argument.

### Claude Desktop

#### Option 1: One-Click Install (Recommended)

1. Download the latest file from the [releases page](https://github.com/hald/things-mcp/releases)
2. Double-click the `.mcpb` file
3. Done!

#### Option 2: Manual Config

1. Go to **Claude → Settings → Developer → Edit Config**
2. Add the Things server:

```json
{
  "mcpServers": {
    "things": {
      "command": "uvx",
      "args": ["things-mcp"]
    }
  }
}
```

3. Save and restart Claude Desktop

### Claude Code

```bash
claude mcp add-json things '{"command":"uvx","args":["things-mcp"]}'
```

To make it available globally (across all projects), add `-s user`:
```bash
claude mcp add-json -s user things '{"command":"uvx","args":["things-mcp"]}'
```

### ChatGPT Desktop and Codex

The ChatGPT desktop app, Codex CLI, and Codex IDE extension share the same local MCP configuration. The quickest way to add Things MCP is with the Codex CLI:

```bash
codex mcp add things -- uvx things-mcp
```

Confirm that the server is configured:

```bash
codex mcp list
```

You can also configure it in the ChatGPT desktop app:

1. Open **Settings → MCP servers**
2. Select **Add server**
3. Enter `things` as the name, choose **STDIO**, and enter the result of `which uvx` as the command to launch (should look similar to /opt/homebrew/bin/uvx)
4. Enter `things-mcp` under arguments
5. Save the server and select **Restart**

> [!IMPORTANT]
> When using the ChatGPT desktop client, you must use **Work** mode to access Things MCP. Select **ChatGPT** from the top-left menu, then choose **Work** from the toggle at the top of the page. Regular **Chat** mode does not use locally configured MCP tools. You can also select the separate **Codex** view, which shares the same MCP configuration.

In ChatGPT Work or Codex, type `/mcp` to check that the Things server is connected, then try asking, "What's in my Things inbox?"

This local setup does not work in ChatGPT on the web because the web client does not read local Codex MCP configuration. See [OpenAI's MCP documentation](https://developers.openai.com/codex/mcp/) and [ChatGPT Work and Codex](https://help.openai.com/en/articles/20001275-chatgpt-work-and-codex) for current availability and interface details.

### Verify it's working

After installation:
- If using Claude Desktop, you should see "Things MCP" in the "Search and tools" list
- If using ChatGPT Work or Codex, type `/mcp` and confirm that the Things server is connected
- Try asking: "What's in my Things inbox?"

### Sample Usage with Claude Desktop
* "What's on my todo list today?"
* "Create a todo to pack for my beach vacation next week, include a packing checklist."
* "Evaluate my current todos using the Eisenhower matrix."
* "Help me conduct a GTD-style weekly review using Things."
* "Show me tasks that haven't been modified in over a month."

#### Tips
* Create a project in Claude with custom instructions that explains how you use Things and organize areas, projects, tags, etc. Tell Claude what information you want included when it creates a new task (eg asking it to include relevant details in the task description might be helpful).
* Try adding another MCP server that gives Claude access to your calendar. This will let you ask Claude to block time on your calendar for specific tasks, create todos from upcoming calendar events (eg prep for a meeting), etc.
* Use task ages to identify stale items: "Which tasks in my Anytime list are older than 2 weeks?"


## Available Tools

### List Views
- `get-inbox` - Get todos from Inbox
- `get-today` - Get todos due today
- `get-upcoming` - Get upcoming todos, including the next instance of each repeating todo
- `get-repeating-templates` - Get the templates of repeating todos, with the date Things will generate each one's next instance
- `get-anytime` - Get todos from Anytime list
- `get-someday` - Get todos from Someday list, including tasks in Someday projects
- `get-logbook` - Get completed and canceled todos, optionally for one project
- `get-trash` - Get trashed todos

### Basic Operations
- `get-todos` - Get todos, optionally filtered by project
- `get-projects` - Get all projects
- `get-areas` - Get all areas

### Tag Operations
- `get-tags` - Get all tags
- `get-tagged-items` - Get items with a specific tag
- `get-tag-usage` - Report how many items use each tag, sorted by usage; flag unused tags for cleanup

### Search Operations
- `search-todos` - Simple search by title/notes
- `search-advanced` - Advanced search with multiple filters

### Time-based Operations
- `get-recent` - Get open items created within a rolling time window

### Things URL Scheme Operations
- `add-todo` - Create a new todo
- `add-project` - Create a new project
- `add-area` - Create a new Area (via AppleScript; Things URL scheme has no add-area command)
- `update-area` - Update an existing Area: rename or set tags (via AppleScript)
- `update-todo` - Update an existing todo
- `bulk-update-todos` - Apply the same update to many todos in a single operation
- `update-project` - Update an existing project, including moving it to another area
- `show-item` - Show a specific item or list in Things
- `search-items` - Search for items in Things

## Tool Parameters

### Pagination (most read tools)
The list/search read tools (`get-inbox`, `get-today`, `get-upcoming`, `get-repeating-templates`, `get-anytime`, `get-someday`, `get-logbook`, `get-trash`, `get-todos`, `get-projects`, `get-areas`, `get-tags`, `get-tagged-items`, `get-headings`, `search-todos`, `search-advanced`, `get-recent`) accept optional pagination:
- `limit` - Maximum number of items to return (default: all; `get-logbook` defaults to 50)
- `offset` - Number of items to skip from the start (default: 0)

When neither is set, the full list comes back with no header. When set, a `Showing X-Y of Z items` header is prepended so you know how much more there is. An `offset` past the end is reported distinctly from an empty result.

These same read tools also return **structured content** alongside the human-readable text: MCP clients receive the raw item dicts plus `count`/`total`/`offset`/`limit` under `structured_content`, so data can be consumed programmatically without parsing the formatted text.

### get-upcoming / get-repeating-templates (repeating todos)
A repeating todo in Things is a template plus the instances Things generates from it. Instances are ordinary todos and show up in every list tool. The template shows up in two places (things.py 1.1.0 or newer):
- `get-upcoming` includes each template whose next instance is in the future, sorted by date alongside the scheduled todos
- `get-repeating-templates` lists every template, sorted by next instance date, then title, with the ones that have no date last

A template has no `start_date`. Its `next_instance_start_date` is the date Things will create the next instance; it is absent when Things has no next instance date (a paused template, or one that repeats after completion while an instance is still open). The text output shows this as `Repeating: next instance YYYY-MM-DD`, or `Repeating: no next instance scheduled`. Complete or reschedule the instances, not the template: Things ignores `when`, `deadline`, `completed` and `canceled` on a template, so the update tools return an error for those instead. No tool here edits the repeat rule.

### get-todos
- `project_uuid` (optional) - Filter todos by project
- `include_items` (optional, default: true) - Include checklist items

### get-projects / get-areas / get-tags
- `include_items` (optional, default: false) - Include contained items

### search-advanced
- `status` - Filter by status (incomplete/completed/canceled)
- `start_date` - Filter by start date (YYYY-MM-DD)
- `deadline` - Filter by deadline (YYYY-MM-DD)
- `tag` - Filter by tag
- `area` - Filter by area UUID
- `stop_date` - Filter by completion/cancellation date (YYYY-MM-DD, optionally with an operator such as '>=2024-01-01', or 'past'/'future')
- `project` - Filter by project UUID (includes items under the project's headings)
- `type` - Filter by item type (to-do/project/heading)
- `last` - Filter by creation date (e.g., '3d' for last 3 days, '1w' for last week)

### get-recent
- `period` (required) - Rolling window back from now (e.g., '1d' = the last 24 hours, '1w', '2m', '1y'); months ≈ 30 days, years ≈ 365 days. Returns open (incomplete) items only, newest first

### get-logbook
- `period` (optional, default: '7d') - Look-back window by completion date. Accepts `d`/`w`/`m`/`y` (e.g., '3d', '1w', '2m', '1y'); months ≈ 30 days, years ≈ 365 days
- `limit` (optional, default: 50) - Maximum number of items to return
- `project_uuid` (optional) - Only return items from this project, including items under its headings

Returns both completed and canceled items; each item's `status` tells them apart.

### get-tag-usage
- `only_unused` (optional, default: false) - Return only tags that no item references (cleanup candidates)

### Tags (all add and update tools)
Things applies only tags that already exist. The other changes still go through, and the reply names any tags that were skipped. Create missing tags in Things first.

### update-todo (checklist & tags)
`id` must be a to-do. For a project ID the tool returns an error that points to `update-project` instead of sending an update Things would ignore; headings can't be updated through the URL scheme at all.
- `tags` - Replace all tags on the todo
- `add_tags` - Append tags without removing existing ones
- `checklist_items` - Replace the entire checklist with this list; pass an empty list (`[]`) to clear it. Omit it to leave the checklist unchanged
- `prepend_checklist_items` - Add these items to the top of the checklist
- `append_checklist_items` - Add these items to the bottom of the checklist

### bulk-update-todos
Applies the same change to every todo in `ids` in a single operation. Requires the Things auth token to be enabled (Things → Settings → General → Enable Things URLs → Manage); the server reads it automatically.
- `ids` (required) - List of todo UUIDs to update
- `list` / `list_id` - Move all into a project/area (by title or UUID)
- `tags` / `add_tags` - Replace or append tags on all
- `when` - Reschedule all (keyword or YYYY-MM-DD)
- `deadline` - Set deadline on all (YYYY-MM-DD)
- `heading` / `heading_id` - Move all under a heading (by title or UUID)
- `completed` / `canceled` - Mark all completed or canceled

### update-project
- `area` / `area_id` - Move the project into an area (by title or UUID; `area_id` takes precedence)

`id` must be a project. For a to-do or area ID the tool returns an error that points to the right tool.

### Scheduling with Reminders (add-todo, add-project, update-todo, update-project)
- `when` - Accepts multiple formats:
  - Keywords: `today`, `tomorrow`, `evening`, `anytime`, `someday`
  - Date: `YYYY-MM-DD` (e.g., `2024-01-15`)
  - Natural language: an English phrase Things understands, such as `next tuesday` or `in 3 days`
  - DateTime with reminder: `YYYY-MM-DD@HH:MM` (e.g., `2024-01-15@14:30`)
- Read tools return a reminder as `reminder_time` (`HH:MM`); the date is in `start_date`.

## Troubleshooting

If it's not working:

1. **Make sure Things 3 is installed and has been opened at least once**
   - The Things database needs to exist for the server to work

2. **Check that "Enable Things URLs" is turned on**
   - Open Things → Settings → General → Enable Things URLs

3. **Reads fail with "unable to open database file", but adding to-dos works**
   - macOS privacy protection (TCC) guards the folder where Things keeps its database. Writes go through the Things URL scheme and don't need that folder, so `add-*` tools keep working. The update tools fail too, because the auth token is read from the database.
   - Claude Desktop starts MCP servers through a helper that doesn't pass on Claude's own permissions, so granting Full Disk Access to Claude doesn't help. Clients that start the server directly, such as Codex, use the permissions of the app itself.
   - **Most reliable fix:** run the server over HTTP from an app that already has access, such as Terminal (`THINGS_MCP_TRANSPORT=http THINGS_MCP_AUTH_TOKEN=<token> uvx things-mcp`; see [HTTP Transport](#http-transport) for making a token), and connect your client to `http://127.0.0.1:8000/mcp` (no trailing slash: `/mcp/` answers with a redirect some clients don't follow). Claude Code connects directly with `claude mcp add --transport http things http://127.0.0.1:8000/mcp --header "Authorization: Bearer <token>"`. Clients that only speak stdio need a bridge such as `npx mcp-remote http://127.0.0.1:8000/mcp --header "Authorization: Bearer <token>"`.
   - **Alternative:** grant access to the Python or `uv` binary that runs the server, under System Settings → Privacy & Security → Files & Folders ("Data shared by Things and affiliated apps") or Full Disk Access. The grant breaks when uv or Homebrew replaces the binary, and recent macOS versions may refuse it for unsigned binaries.

4. **Claude Desktop can't find `uvx`**
   - Install uv globally with Homebrew (`brew install uv`) 
   - **Alternative**: Use the full path to `uvx` in your config. Find it with `which uvx` (typically `/Users/USERNAME/.local/bin/uvx`)

## Development

### Running Tests

The unit tests cover the URL scheme, the formatters and the server tools. They mock Things.py and shell calls, so they run without Things installed.

```bash
# Install test dependencies
uv sync --extra test

# Run all tests
uv run pytest

# Run tests with verbose output
uv run pytest -v

# Run a specific test file
uv run pytest tests/test_url_scheme.py

# Run tests matching a pattern
uv run pytest -k "test_add_todo"
```

### MCP Integration Test

The project includes an integration test plan that can be executed by Claude (via Claude Cowork or Claude Code) to verify all MCP tools work correctly against a live Things database.

See [`docs/mcp_integration_test_plan.md`](docs/mcp_integration_test_plan.md) for the full test plan.

### Project Structure

```
things-mcp/
├── src/things_mcp/      # Main package
│   ├── __init__.py      # Package exports
│   ├── __main__.py      # Entry point for python -m
│   ├── server.py        # MCP server implementation
│   ├── url_scheme.py    # Things URL scheme implementation
│   └── formatters.py    # Data formatting utilities
├── tests/               # Unit tests
│   ├── conftest.py      # Test fixtures and configuration
│   ├── _helpers.py      # tool_text(): reads the text channel of a tool result
│   ├── test_url_scheme.py
│   ├── test_formatters.py
│   ├── test_things_server.py
│   ├── test_things_server_headings.py
│   ├── test_http_auth.py
│   ├── test_repeating_templates.py
│   ├── test_tool_annotations.py
│   ├── test_someday_filtering.py
│   └── test_mcp_server_filtering.py
├── docs/                # Documentation
│   └── mcp_integration_test_plan.md  # Claude-executable integration test
├── manifest.json        # MCPB package manifest
├── build_mcpb.sh        # MCPB package build script
├── pyproject.toml       # Project dependencies, build config, and pytest config
└── .env.example         # Sample environment configuration
```

### HTTP Transport

By default, the server uses stdio transport for communication with MCP clients. For remote access scenarios, you can run the server with HTTP transport.

HTTP mode gives full read and write access to your Things database, so since v0.9.0 it requires a bearer token. The server refuses to start in HTTP mode without one, and rejects requests that don't send it with `401`.

#### Configuration

Set these environment variables to enable HTTP transport:

| Variable | Default | Description |
|----------|---------|-------------|
| `THINGS_MCP_TRANSPORT` | `stdio` | Transport type: `stdio` or `http` |
| `THINGS_MCP_HOST` | `127.0.0.1` | HTTP server bind address |
| `THINGS_MCP_PORT` | `8000` | HTTP server port |
| `THINGS_MCP_AUTH_TOKEN` | *(required for `http`)* | Shared secret, at least 32 characters. Clients send it as `Authorization: Bearer <token>` |

#### Example

```bash
# Generate a token once and keep it somewhere safe (e.g. your password manager)
openssl rand -hex 32

# Using uvx
THINGS_MCP_TRANSPORT=http THINGS_MCP_AUTH_TOKEN=<token> uvx things-mcp

# Or from source
THINGS_MCP_TRANSPORT=http THINGS_MCP_AUTH_TOKEN=<token> uv run things-mcp
```

The client then sends the token as a header. For example, in Zed's `settings.json`:

```json
"context_servers": {
  "things": {
    "url": "http://127.0.0.1:8000/mcp",
    "headers": { "Authorization": "Bearer <token>" }
  }
}
```

The server has no TLS, so the token and your data travel in plain text. Keep the default `127.0.0.1` bind address. To reach the server from another machine, use an SSH tunnel (`ssh -L 8000:127.0.0.1:8000 your-mac`) or an HTTPS reverse proxy rather than binding to `0.0.0.0`.

See `.env.example` for a sample configuration file.

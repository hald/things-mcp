# Changelog

## v0.9.0 - 2026-12-22

Cultured Code now has an [official MCP server for Things](https://culturedcode.com/things/help/mcp/), in public beta since Things 3.26. This is planned as the last feature release of things-mcp. It collects the open contributions, with thanks to everyone who sent them.

### Breaking change (HTTP mode only)

- **HTTP Requires a Bearer Token**: HTTP mode had no authentication, so anything that could reach the port could read and change the whole Things database. It now needs `THINGS_MCP_AUTH_TOKEN` (at least 32 characters), refuses to start without it, and answers `401` to requests without a matching `Authorization: Bearer` header. Set the token on the server and in your client. The default stdio mode and the `.mcpb` bundle are unaffected. ([#76][p76], thanks @Willian-Zhang)

### Features

- **Repeating To-Dos**: New `get_repeating_templates` tool lists repeating to-dos by the date Things will create the next copy, and `get_upcoming` now includes each one whose next copy is in the future. ([#57][i57], [#67][i67] / [#79][p79], thanks @spongetimblin, following up on [#71][p71] by @JackIABishop)
- **Move a Project to Another Area**: `update_project` takes `area` and `area_id`. ([#55][i55] / [#82][p82], thanks @willhains and @chrismessina)
- **Tool Titles and Annotations**: Every tool has a readable title (such as "Create To-Do" instead of `add_todo`) and MCP hints that tell clients which tools only read, which create and which edit. Some clients may ask for confirmation more often on the edit tools. ([#80][p80], thanks @mbmccormick)

### Bug fixes

- **Updates No Longer Report False Success**: Things silently ignores some updates, and the tools answered "Updated" anyway. They now return an error, and send nothing, when the Things auth token is missing, when the ID doesn't exist or belongs to another kind of item, and when the ID is a repeating template and the change is to `when`, `deadline`, `completed` or `canceled`. If the database can't be read, the ID checks are skipped. ([#55][i55] / [#82][p82], thanks @willhains and @chrismessina)
- **Skipped Tags Are Reported**: Things applies only tags that already exist. The add and update tools still make the other changes, and the reply now names the tags that were skipped. ([#82][p82], thanks @chrismessina)
- **`include_items` Reaches Structured Output**: `get_projects`, `get_areas` and `get_tags` put the items in the text only, so clients that show structured output, such as Claude Desktop, never got them. The text and the default output are unchanged.
- **Project Children No Longer Listed Twice**: The structured output of the list tools drops the nested copy of a to-do that is also listed higher up, at the top level or directly under its project, so payloads are smaller. ([#61][i61] / [#82][p82], thanks @ggfevans and @chrismessina)
- **Things URLs No Longer Go Through a Shell**: URLs are passed straight to `open -g`, and a failed call is no longer retried, which could create an item twice. ([#76][p76], thanks @Willian-Zhang)

### Documentation

- **Reads Blocked by macOS Privacy Protection**: A Troubleshooting entry for reads that fail with "unable to open database file" while writes work. ([#62][i62] / [#82][p82], thanks @ggfevans and @chrismessina)
- **Natural-Language `when` and `reminder_time`**: Both are now documented. ([#63][i63] / [#82][p82], thanks @ggfevans and @chrismessina)

### Maintenance

- **FastMCP 4**: Upgraded from FastMCP 3.4 to 4.2 (`fastmcp>=4.2.10,<5`). Input schemas no longer list `"default": null` for optional parameters; which parameters are required is unchanged. ([#82][p82], thanks @chrismessina)
- **things.py 1.1.0**: Now the minimum version, for repeating to-dos. ([#79][p79], thanks @spongetimblin)
- **Fewer Database Queries**: `get_logbook` reads only the requested period instead of the whole Logbook, and tag counts and project, heading and area lookups are batched. ([#82][p82], thanks @chrismessina)

[p71]: https://github.com/hald/things-mcp/pull/71
[p76]: https://github.com/hald/things-mcp/pull/76
[p79]: https://github.com/hald/things-mcp/pull/79
[p80]: https://github.com/hald/things-mcp/pull/80
[p82]: https://github.com/hald/things-mcp/pull/82
[i55]: https://github.com/hald/things-mcp/issues/55
[i57]: https://github.com/hald/things-mcp/issues/57
[i61]: https://github.com/hald/things-mcp/issues/61
[i62]: https://github.com/hald/things-mcp/issues/62
[i63]: https://github.com/hald/things-mcp/issues/63
[i67]: https://github.com/hald/things-mcp/issues/67

## v0.8.2 - 2026-10-25

### Bug fixes

- **Clear a Checklist**: `update_todo(checklist_items=[])` now clears the checklist. Previously the empty list was silently dropped and the existing items stayed. Omitting `checklist_items` still leaves the checklist alone. ([#73][p73], thanks @seanoliver)
- **Logbook Includes Canceled Items**: `get_logbook` now returns canceled items alongside completed ones, matching the Things Logbook. Each item's `status` tells them apart. ([#60][i60] / [#64][p64], thanks @ggfevans)
- **`get_recent` Window**: `period: "1d"` now means the last 24 hours. things.py compares local creation times against UTC "now", so the window was skewed by the machine's UTC offset (in UTC-7, `1d` covered about 17 hours). Month periods like `2m`, which the tool advertised but things.py rejected, now work. The description now says it returns open items only.

### Features

- **Project-Scoped Completed Items**: `get_logbook` gains `project_uuid`, and `search_advanced` gains `project` and `stop_date`, so a project's completed history no longer means pulling the whole Logbook. Items under the project's headings are included. ([#58][i58] / [#66][p66], thanks @ggfevans)
- **Reminder Times and Tags in Text Output**: To-dos with a reminder now show `Reminder: HH:MM`, and projects and areas show `Tags: ...`. Clients that only show the text channel could previously set these but not read them back.
- **ChatGPT and Codex Setup**: README instructions for the ChatGPT desktop app and Codex. ([#68][p68], thanks @benslen)

### Maintenance

- **things.py 1.0.1**: The lock file moves from things.py 0.0.15 to 1.0.1, which `uvx` / `.mcpb` installs were already resolving. Adds the `reminder_time` field to to-dos that have a reminder.
- **Test Fix**: `test_construct_url_encodes_slash_in_values` now mocks `things.token()`, so the suite passes on machines without Things installed.
- **Integration Test Plan**: New checks for the changes above, plus a note on which checks Claude Desktop (structured output only) and Cowork (text only) can see.

[p73]: https://github.com/hald/things-mcp/pull/73
[i60]: https://github.com/hald/things-mcp/issues/60
[p64]: https://github.com/hald/things-mcp/pull/64
[i58]: https://github.com/hald/things-mcp/issues/58
[p66]: https://github.com/hald/things-mcp/pull/66
[p68]: https://github.com/hald/things-mcp/pull/68

## v0.8.1 - 2026-06-05

### Features

- **Add Area Creation**: New `add_area` tool creates Areas in Things 3. Since the Things URL scheme has no `add-area` command, this uses AppleScript (`make new area with properties {name:...}`) and returns the new Area's UUID. Title strings are escaped to prevent AppleScript injection. ([#45][p45])
- **Update Area**: New `update_area` tool renames an Area and/or sets its tags, also via AppleScript. Only provided fields are changed. There is intentionally no `delete_area` tool: deleting an Area in Things also deletes every project it contains.
- **Response Pagination**: The list and search read tools now accept optional `limit` and `offset` parameters, so large Things lists can be inspected in chunks instead of returning everything at once. Default behaviour is unchanged when no pagination is passed; otherwise a `Showing X-Y of Z items` header is added, and an out-of-range `offset` is reported distinctly from an empty result. ([#41][p41])
- **Structured Responses**: The 16 list/search read tools now return both the human-readable text (unchanged) and machine-readable `structured_content` (the raw item dicts plus `count`/`total`/`offset`/`limit` metadata), so MCP clients can consume either form. Built on FastMCP 3.x's native `ToolResult`/structured-output support (inspired by but supersedes the approach in [#40][p40]). The structured items are the same data the text renders (full item dicts, including nested checklist / sub-items), coerced to JSON-safe values (e.g. dates → ISO strings). Use `limit` to bound large lists. It shrinks both the text and structured channels together.

### Maintenance

- **FastMCP 3.x**: Migrated to FastMCP 3.x. The dependency pin was an open-ended `fastmcp>=2.0.0`, so fresh installs were already resolving FastMCP 3.x untested; the pin is now bounded to `fastmcp>=3.0.0,<4`. Runtime behaviour is unchanged. In 3.x the `@mcp.tool` decorator returns the original function, so the test suite was updated to call tool functions directly instead of via the removed `.fn` accessor. All 155 tests pass under FastMCP 3.4.0.

[p45]: https://github.com/hald/things-mcp/pull/45
[p41]: https://github.com/hald/things-mcp/pull/41
[p40]: https://github.com/hald/things-mcp/pull/40

## v0.8.0 - 2026-06-04

### Bug fixes

- **URL Encoding**: Slashes in titles/notes/checklist items are now percent-encoded as `%2F`. Previously a title like "Example 2/13" was silently truncated at the slash by Things' URL parser. Affects every URL-scheme operation, not just project updates. ([#47][i47] / [#48][p48])
- **`get_today` Resilience**: `get_today` no longer crashes with `'<' not supported between instances of 'NoneType' and 'str'` when Things' Today view contains deadline-only overdue items mixed with dated ones. Falls back to a local, None-safe sort when the upstream `things.today()` sort hits this case. ([#43][i43] / [#49][p49])
- **Logbook Filter**: `get_logbook` now filters by completion date (`stop_date`) instead of creation date. Tasks created weeks ago but checked off recently now appear in the report; `7d` and `1w` periods return useful results. Period parsing accepts `d`/`w`/`m`/`y` and surfaces invalid period strings explicitly. ([#46][i46] / [#50][p50])

### Features

- **Checklist Updates on Existing Todos**: `update_todo` gains `checklist_items`, `prepend_checklist_items`, and `append_checklist_items` parameters. Existing tasks can now have their checklists edited without recreating the task and losing its UUID. ([#34][i34] / [#51][p51])
- **Tag Usage Report**: New `get_tag_usage` tool lists every tag with its open and total task counts, sorted by usage descending; `only_unused=True` narrows to cleanup candidates. `update_todo` gains an `add_tags` parameter (append) alongside the existing `tags` (replace). ([#14][i14] / [#52][p52])
- **Bulk Updates**: New `bulk_update_todos` tool applies the same change (`list`, `tags`/`add_tags`, `when`, `deadline`, `heading`, `completed`, `canceled`) to many to-dos in a single Things round-trip via the URL scheme's `json` endpoint. Replaces N sequential calls for weekly-review batch moves. Requires `THINGS_AUTH_TOKEN`. ([#22][i22] / [#53][p53])

### Internal

- **Formatters Refactor**: Centralised the duplicated `things.get`-with-fallback pattern in a new `_lookup_title` helper, and the four-times-duplicated Created/Modified date block in a new `_append_timestamps` helper. Behaviour unchanged — the 67 existing formatter tests all still pass.
- **Acknowledged Things-API Limits**: Recurrence creation ([#42][i42]) and standalone heading creation ([#10][i10]) cannot be implemented via Things' current URL scheme or AppleScript (`repetition rule` is read-only; headings can only be created inside a project's initial `create` operation). Documented upstream so future contributors don't waste time on the same dead ends.

[i47]: https://github.com/hald/things-mcp/issues/47
[i43]: https://github.com/hald/things-mcp/issues/43
[i46]: https://github.com/hald/things-mcp/issues/46
[i34]: https://github.com/hald/things-mcp/issues/34
[i14]: https://github.com/hald/things-mcp/issues/14
[i22]: https://github.com/hald/things-mcp/issues/22
[i42]: https://github.com/hald/things-mcp/issues/42
[i10]: https://github.com/hald/things-mcp/issues/10
[p48]: https://github.com/hald/things-mcp/pull/48
[p49]: https://github.com/hald/things-mcp/pull/49
[p50]: https://github.com/hald/things-mcp/pull/50
[p51]: https://github.com/hald/things-mcp/pull/51
[p52]: https://github.com/hald/things-mcp/pull/52
[p53]: https://github.com/hald/things-mcp/pull/53

## v0.7.3 - 2026-02-13

- **Someday Project Filtering**: Tasks belonging to Someday projects are now filtered out of Today, Upcoming, and Anytime views, matching Things UI behavior. The Someday view also includes tasks from Someday projects that Things.py reports as Anytime. Handles both direct project membership and tasks under headings in Someday projects.
- **Someday Inheritance Display**: Tasks in Someday projects now show `List: Someday (inherited from project)` in formatted output, making the inherited status visible.
- **Integration Test Plan**: Added view-isolation checks, positive-presence tests for Today/Anytime, and Upcoming verification for scheduled items

## v0.7.2 - 2026-01-31

- **Logging Fix**: Changed root logger from DEBUG to INFO to silence verbose third-party library logs
- **Documentation**: Added uvx troubleshooting section for Claude Desktop path issues

## v0.7.1 - 2026-01-28

- **Simplified MCPB**: MCPB package now uses uvx to fetch from PyPI (1KB vs 8KB)
- **Documentation**: Reorganized README with cleaner installation sections, promoted MCPB as one-click install

## v0.7.0 - 2026-01-28

- **Package Restructure**: Restructured as uvx-compatible package (`src/things_mcp/`) with proper entry points for direct execution via `uvx things-mcp`
- **CLI Entry Point**: Added `things-mcp` command as a package entry point
- **Documentation**: Updated README with uvx installation as recommended method

## v0.6.0 - 2026-01-14

- **Creation Date Filtering**: Added `last` parameter to `search_advanced` for filtering by creation date (e.g., '3d' for last 3 days, '1w' for last week)
- **DateTime Scheduling with Reminders**: Extended `when` parameter to support datetime format with reminders (`YYYY-MM-DD@HH:MM`)
- **HTTP Transport**: Added optional HTTP transport mode via environment variables (`THINGS_MCP_TRANSPORT`, `THINGS_MCP_HOST`, `THINGS_MCP_PORT`). Note: HTTP transport requires running the server directly and is not available when installed via the .mcpb package.
- **Background Execution Fix**: Changed URL execution from AppleScript to shell script with `open -g` to prevent Things from coming to foreground
- **Bug Fix**: Fixed `search_advanced` type parameter causing duplicate keyword argument error
- **MCP Integration Test Plan**: Added Claude-executable integration test plan (`docs/mcp_integration_test_plan.md`) for verifying MCP tools against a live Things database

## v0.5.0 - 2025-12-15

- **MCPB Package Format**: Migrated from DXT to MCPB package format for Claude Desktop extensions, using uv for runtime dependency resolution
- **Human-Readable Age Display**: Tasks now show "Age: X ago" and "Last modified: X ago" in natural language (e.g., "3 days ago", "2 weeks ago")

## v0.4.0 - 2025-08-18

- **DXT Package Support**: Added automated packaging system with manifest.json configuration
- **Improved README**: Recommended DXT as preferred installation option

## v0.3.1 - 2025-08-11

- **Heading Support**: Added get_headings() tool to list and filter headings by project
- **Checklist Items**: Include checklist items in todo responses (thanks @JoeDuncko)
- **Enhanced Formatting**: Projects now display associated headings, improved heading data formatting
- **Expanded Test Coverage**: Added comprehensive tests for heading functionality (10 new tests, 63 total)

## v0.2.0 - 2025-08-04

- **FastMCP Migration**: Migrated from basic MCP implementation to FastMCP for cleaner, more maintainable code (thanks @excelsier)
- **Background URL Execution**: Things URLs now execute without bringing the app to foreground for better user experience (thanks @cdzombak)
- **Comprehensive Unit Test Suite**: Added unit tests covering URL construction and data formatting functions
- **Moving Todos Between Projects**: Handle moving projects from one project to another project (thanks @underlow)
- **Enhanced README**: Improved installation instructions with clearer step-by-step process
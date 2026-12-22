# TODO

## Departures from the official Things docs

Found by comparing the code with the URL scheme (culturedcode.com/things/support/articles/2803573), Shortcuts (9596775) and AppleScript (4562654) docs. The AppleScript dictionary that ships with the app, `/Applications/Things3.app/Contents/Resources/Things.sdef`, also defines what AppleScript can do. It defines the `id` property the area code uses.

- **No confirmation from Things.** No write tool passes `x-success` or `x-error`, so tools report success without knowing. `add` returns `x-things-id` and `json` returns `x-things-ids` through `x-success`. Using them would let `add_todo` and `add_project` return the new item's ID.
- **The `json` payload keeps whitespace.** `url_scheme.json_command` uses `json.dumps` with its default separators. The docs say "Remove all whitespace from the JSON, then percent-encode it." Use `separators=(',', ':')`.
- **No batch or length limits.** The docs allow 250 items per 10 seconds, 4,000 characters per string, 10,000 for notes and 100 checklist items. `bulk_update_todos` sends any number of IDs in one URL, and nothing checks lengths.
- **`show_item` and `search_items` open in the background.** The Shortcuts docs say URLs that need Things in the foreground, such as `things:///show?id=today`, can't run that way. With `open -g` these tools may do nothing visible.
- **`show_item` can't use `query`.** The docs say `query` is ignored when `id` is set, and `id` is required. The docstring also leaves out the documented list IDs `tomorrow`, `deadlines`, `repeating`, `all-projects` and `logged-projects`.

## Considered during the simplification pass, not done

- **Move URL attribute naming and token handling into `url_scheme`.** `bulk_update_todos` in `server.py` builds the hyphenated attribute names (`list-id`, `add-tags`, `heading-id`) and the precedence rules (`list_id` over `list`, `heading_id` over `heading`) itself. `url_scheme.update_todo` holds the same mapping for single updates. A `url_scheme.bulk_update_url(ids, **attrs)` helper would keep the mapping in one place. It must keep the current early-return messages and their order.
- **A decorator for the pagination check.** Every read tool starts with the same three lines that call `_validate_pagination` and return `_error_result`. A decorator would change the signatures and descriptions FastMCP generates from each function, so it needs checking against FastMCP first.
- **Record when the `get_today` fallback can go.** `_today_fallback` works around a things.py sort bug (#43) and catches any `TypeError` from `things.today()`. Note which things.py version fixes the bug, so the fallback can be removed then.

## Found in live testing, not done

- **`include_items` doesn't reach the structured output of `get_projects`.** The option only changes the text channel: `things.projects()` is called without it, so `structured_content` never has the projects' to-dos. Check `get_areas` for the same gap.
- **`get_anytime` can be too large for a client.** With no `limit` it returns everything. On a database with about 500 Anytime items that was 325,000 characters of structured content plus 197,000 of text. A default limit would fix it but changes results for existing users.

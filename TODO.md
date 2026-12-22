# TODO

## Bugs

### Updates report success when the auth token is missing

`update_todo` and `update_project` tell the caller "Updated todo with ID: …" even when Things will ignore the change.

- `url_scheme.construct_url` adds `auth-token` to `update` and `update-project` URLs only when `things.token()` returns one. Without a token it sends the URL anyway.
- `execute_url` only checks that `open -g` handed the URL off, not what Things did with it.
- The Things URL scheme docs say `auth-token` "must be specified" for `update` and `update-project`.
- `bulk_update_todos` does check, and returns an error when the token is missing. Its message is wrong in two ways: it names a `THINGS_AUTH_TOKEN` setting that the code never reads (the token comes from the Things database), and its settings path leaves out "Enable Things URLs".
- `things.token()` can also raise: `IndexError` if the settings row is missing, or a sqlite error if the database can't be opened. No caller catches it.

Suggested fix: add a `require_auth_token()` helper in `url_scheme.py` that turns a missing token or an exception into one error, with the message "Things URL auth token unavailable. Enable it in Things → Settings → General → Enable Things URLs → Manage, then retry." Use it in `construct_url` and in `bulk_update_todos`, and have the three tools return the message. Add tests for the no-token and token-raises cases, and update the assertion in `test_things_server.py` that checks the old `THINGS_AUTH_TOKEN` wording.

## Departures from the official Things docs

Found by comparing the code with the URL scheme (culturedcode.com/things/support/articles/2803573), Shortcuts (9596775) and AppleScript (4562654) docs.

- **No confirmation from Things.** No write tool passes `x-success` or `x-error`, so tools report success without knowing. `add` returns `x-things-id` and `json` returns `x-things-ids` through `x-success`. Using them would let `add_todo` and `add_project` return the new item's ID.
- **`execute_url` wraps `open -g` in `osascript -e 'do shell script …'`.** Plain `open -g` does the same job. The wrapper adds two layers of quoting, which is safe today only because `quote(safe='')` encodes every special character. Its fallback can also open the URL a second time if `osascript` fails after `open` has already succeeded, which would create a duplicate item.
- **The `json` payload keeps whitespace.** `url_scheme.json_command` uses `json.dumps` with its default separators. The docs say "Remove all whitespace from the JSON, then percent-encode it." Use `separators=(',', ':')`.
- **No batch or length limits.** The docs allow 250 items per 10 seconds, 4,000 characters per string, 10,000 for notes and 100 checklist items. `bulk_update_todos` sends any number of IDs in one URL, and nothing checks lengths.
- **`show_item` and `search_items` open in the background.** The Shortcuts docs say URLs that need Things in the foreground, such as `things:///show?id=today`, can't run that way. With `open -g` these tools may do nothing visible.
- **`show_item` can't use `query`.** The docs say `query` is ignored when `id` is set, and `id` is required. The docstring also leaves out the documented list IDs `tomorrow`, `deadlines`, `repeating`, `all-projects` and `logged-projects`.
- **Areas use an undocumented AppleScript `id` property.** `add_area` returns `id of newArea`, and `update_area` looks up `area id "…"`. Both work through the Things AppleScript dictionary, but the AppleScript guide never documents `id` and fetches items by name. AppleScript is still the only documented way to create areas, since neither the URL scheme nor Shortcuts can.

## Considered during the simplification pass, not done

- **Move URL attribute naming and token handling into `url_scheme`.** `bulk_update_todos` in `server.py` builds the hyphenated attribute names (`list-id`, `add-tags`, `heading-id`) and the precedence rules (`list_id` over `list`, `heading_id` over `heading`) itself, and calls `things.token()` itself. `url_scheme.update_todo` holds the same mapping for single updates. A `url_scheme.bulk_update_url(ids, **attrs)` helper would keep the mapping in one place. It must keep the current early-return messages and their order. The auth-token fix above touches the same code.
- **A decorator for the pagination check.** Every read tool starts with the same three lines that call `_validate_pagination` and return `_error_result`. A decorator would change the signatures and descriptions FastMCP generates from each function, so it needs checking against FastMCP first.
- **Record when the `get_today` fallback can go.** `_today_fallback` works around a things.py sort bug (#43) and catches any `TypeError` from `things.today()`. Note which things.py version fixes the bug, so the fallback can be removed then.

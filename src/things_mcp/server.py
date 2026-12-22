from collections import Counter
from typing import List
import hmac
import json
import logging
import os
import re
from datetime import datetime, timedelta
import things
from fastmcp import FastMCP
from fastmcp.server.auth import AccessToken, TokenVerifier
from fastmcp.tools import ToolResult
from mcp.types import ToolAnnotations
from .formatters import (
    format_todo, format_project, format_area, format_tag, format_heading,
    format_repeating_template, lookup_cache,
)
from . import url_scheme

logging.basicConfig(level=logging.INFO)

TRANSPORT = os.environ.get("THINGS_MCP_TRANSPORT", "stdio")
HTTP_HOST = os.environ.get("THINGS_MCP_HOST", "127.0.0.1")
HTTP_PORT = int(os.environ.get("THINGS_MCP_PORT", "8000"))
AUTH_TOKEN_ENV = "THINGS_MCP_AUTH_TOKEN"
MIN_AUTH_TOKEN_LENGTH = 32

mcp = FastMCP("Things")

# Tool annotations (MCP spec): a human-readable title plus behavior hints that
# clients use to label tools and decide which need confirmation. Titles follow
# the wording of Things' own Shortcuts actions where one exists
# (https://culturedcode.com/things/support/articles/9596775/).
# Every tool works on the local Things database or app, so none is open-world.
READ = dict(readOnlyHint=True, openWorldHint=False)
# Adds new items; never changes or removes existing ones.
CREATE = dict(readOnlyHint=False, destructiveHint=False, idempotentHint=False, openWorldHint=False)
# Changes existing items in place (e.g. replacing tags, completing, moving);
# Things notes that such edits cannot be undone.
EDIT = dict(readOnlyHint=False, destructiveHint=True, idempotentHint=False, openWorldHint=False)
# Opens a list, item or search in the Things app; changes no data.
SHOW = dict(readOnlyHint=False, destructiveHint=False, idempotentHint=True, openWorldHint=False)


def _annotations(title, hints):
    return ToolAnnotations(title=title, **hints)


class BearerTokenVerifier(TokenVerifier):
    """Accept HTTP requests whose bearer token matches a shared secret.

    FastMCP's StaticTokenVerifier is documented as development-only and looks
    tokens up in a dict; this compares in constant time instead.
    """

    def __init__(self, token: str):
        super().__init__()
        self._token = token.encode()

    async def verify_token(self, token: str) -> AccessToken | None:
        if not hmac.compare_digest(token.encode(), self._token):
            return None
        return AccessToken(token=token, client_id="things-mcp", scopes=[])


def _http_auth_from_env(environ=os.environ) -> BearerTokenVerifier:
    """Build the HTTP auth provider, refusing to start without a strong token.

    HTTP mode exposes read and write access to the whole Things database, so it
    fails closed: any process or host that can reach the port would otherwise
    have full access.
    """
    token = environ.get(AUTH_TOKEN_ENV, "").strip()
    if not token:
        raise SystemExit(
            f"HTTP transport requires {AUTH_TOKEN_ENV}. Generate one with "
            f"`openssl rand -hex 32` and send it as 'Authorization: Bearer <token>'."
        )
    if len(token) < MIN_AUTH_TOKEN_LENGTH:
        raise SystemExit(
            f"{AUTH_TOKEN_ENV} must be at least {MIN_AUTH_TOKEN_LENGTH} characters. "
            f"Generate one with `openssl rand -hex 32`."
        )
    return BearerTokenVerifier(token)


def _get_someday_context():
    """Return (someday_project_ids, heading_to_project) for Someday filtering.

    Returns:
        Tuple of (set of Someday project UUIDs, dict mapping heading UUID to project UUID)
    """
    try:
        someday_project_ids = {p['uuid'] for p in (things.projects(start='Someday') or [])}
    except Exception:
        return set(), {}
    if not someday_project_ids:
        return set(), {}
    try:
        headings = things.tasks(type='heading') or []
    except Exception:
        headings = []
    heading_to_project = {
        h['uuid']: h['project'] for h in headings
        if h.get('project') in someday_project_ids
    }
    return someday_project_ids, heading_to_project


def _is_in_someday_project(todo, someday_project_ids, heading_to_project):
    """Check if a todo belongs to a Someday project, directly or via heading."""
    if todo.get('project') in someday_project_ids:
        return True
    if not todo.get('project') and todo.get('heading'):
        return todo['heading'] in heading_to_project
    return False


def _today_fallback():
    """Re-implementation of ``things.today()`` with a None-safe sort key.

    Workaround for an upstream things-py bug (see things-mcp #43): the
    library's ``today()`` aggregates three task sets and sorts the union
    on ``(today_index, start_date)``. The "unconfirmed overdue" branch
    selects tasks via ``start_date=False`` — i.e. tasks with a deadline
    today but no start date — so ``start_date`` is None for those rows.
    Mixed with the other two branches (which have string start_dates),
    the tuple comparison crashes with
    ``'<' not supported between instances of 'NoneType' and 'str'``.

    We push None start_dates to the end with a sentinel string.
    """
    regular = things.tasks(
        start_date=True, start="Anytime", index="todayIndex", include_items=True
    ) or []
    unconfirmed_scheduled = things.tasks(
        start_date="past", start="Someday", index="todayIndex", include_items=True
    ) or []
    unconfirmed_overdue = things.tasks(
        start_date=False, deadline="past", deadline_suppressed=False, include_items=True
    ) or []
    result = [*regular, *unconfirmed_scheduled, *unconfirmed_overdue]
    result.sort(key=lambda t: (
        t["today_index"] if t.get("today_index") is not None else 0,
        t["start_date"] if t.get("start_date") is not None else "9999-99-99",
    ))
    return result


def filter_someday_project_tasks(todos):
    """Filter out tasks that belong to Someday projects.

    This matches Things UI behavior where tasks from Someday projects
    don't appear in Today, Upcoming, or Anytime views. Handles both
    direct project membership and tasks under headings in Someday projects.

    Args:
        todos: List of todo dictionaries

    Returns:
        Filtered list excluding tasks from Someday projects
    """
    if not todos:
        return todos
    someday_project_ids, heading_to_project = _get_someday_context()
    if not someday_project_ids:
        return todos
    return [todo for todo in todos if not _is_in_someday_project(todo, someday_project_ids, heading_to_project)]


def _validate_pagination(limit, offset):
    """Return an error string if limit/offset are invalid, else None."""
    if limit is not None and limit <= 0:
        return "Error: limit must be a positive integer"
    if offset < 0:
        return "Error: offset must be zero or a positive integer"
    return None


def _page_slice(items, limit, offset):
    """Return (total, page) for limit/offset pagination of a list.

    An offset past the end gives an empty page.
    """
    total = len(items)
    end = total if limit is None else offset + limit
    page = [] if offset >= total else items[offset:end]
    return total, page


def _json_safe(items):
    """Coerce things.py dicts to JSON-safe values (it returns datetime.date objects)."""
    return json.loads(json.dumps(items, default=str))


_UPDATE_TOOL_FOR_TYPE = {'to-do': 'update_todo', 'project': 'update_project', 'area': 'update_area'}


def _wrong_type_error(id: str, expected: str):
    """Return an error message if `id` is not a `expected` item, else None.

    Things silently ignores an update whose ID belongs to another kind of item
    (it shows a "does not exist" alert, which never reaches the caller), so the
    update tools check the type first. If the database can't be read, the check
    is skipped and the update goes ahead as before.
    """
    try:
        item = things.get(id)
    except Exception:
        return None
    if item is None:
        return f"No item with ID {id} found in Things."
    kind = item.get('type')
    if kind == expected:
        return None
    article = 'an' if str(kind)[:1] in 'aeiou' else 'a'
    tool = _UPDATE_TOOL_FOR_TYPE.get(kind)
    if tool:
        return f"ID {id} is {article} {kind}, not a {expected}. Use {tool} to edit it."
    return f"ID {id} is {article} {kind}, not a {expected}. Things' URL scheme can't update {article} {kind}."


def _repeating_template_errors(ids, **fields):
    """Return an error message for each ID that is a repeating item's template,
    if any of `fields` is set.

    The Things URL scheme docs say when, deadline, completed and canceled can't
    be updated on repeating to-dos and projects, and Things doesn't report it.
    Template IDs are easy to come by, since get_upcoming and
    get_repeating_templates list them. If the templates can't be read, the
    check is skipped.
    """
    blocked = [name for name, value in fields.items() if value is not None]
    if not blocked:
        return []
    try:
        templates = {t['uuid'] for t in things.tasks(is_repeating_template=True)}
    except Exception:
        return []
    return [
        f"ID {uid} is the template of a repeating item. Things' URL scheme can't change "
        f"{', '.join(blocked)} on it. Edit it in Things, or update one of the to-dos it generated."
        for uid in ids if uid in templates
    ]


def _skipped_tags_note(*tag_lists):
    """Return a sentence naming requested tags that Things will skip, or ''.

    Things applies only tags that already exist and drops the rest without an
    error. Case differences aren't reported, because the docs don't say whether
    matching is case-sensitive. If the tags can't be read, nothing is reported.
    """
    # Tags are sent comma-separated, so "a,b" reaches Things as two tags.
    requested = [t.strip() for tags in tag_lists for tag in tags or [] for t in tag.split(',') if t.strip()]
    if not requested:
        return ""
    try:
        existing = {t['title'].casefold() for t in things.tags()}
    except Exception:
        return ""
    missing = [t for t in dict.fromkeys(requested) if t.casefold() not in existing]
    if not missing:
        return ""
    return f". Tags not applied because they don't exist in Things: {', '.join(missing)}. Create them in Things first."


def _drop_nested_duplicates(items, top_level_uuids):
    """Drop nested children that also appear higher up in the same result.

    things.py's list views (Anytime, Today) return a project's children both as
    top-level rows and under the project's `items`, and a project's `items` hold
    a to-do under a heading both directly and under the heading's `items`. Only
    the deeper copy goes (the to-do keeps its `heading` field); a child listed
    nowhere higher stays nested. Modifies items in place and returns it.
    """
    for item in items:
        children = item.get('items')
        if isinstance(children, list):
            item['items'] = [c for c in children if c.get('uuid') not in top_level_uuids]
            _drop_nested_duplicates(
                item['items'], top_level_uuids | {c.get('uuid') for c in item['items']})
    return items


def _paginate_format(items, formatter, limit, offset, empty_msg, separator="\n\n---\n\n"):
    """Format a list with optional limit/offset pagination.

    When limit is None and offset is 0, output is byte-identical to the
    pre-pagination behavior (no header). Otherwise a "Showing X-Y of Z
    items" header is prepended so the caller knows there is more to fetch.
    """
    items = items or []
    total, page = _page_slice(items, limit, offset)

    if total == 0:
        return empty_msg
    if limit is None and offset == 0:
        header = ""
    elif offset >= total:
        return f"Showing 0 of {total} items (offset {offset} is past the end)"
    else:
        header = f"Showing {offset + 1}-{offset + len(page)} of {total} items\n\n"

    # The only place formatters run, so the only place the lookup cache is entered.
    with lookup_cache():
        return header + separator.join(formatter(i) for i in page)


def _paginate_result(items, formatter, limit, offset, empty_msg, separator="\n\n---\n\n"):
    """Like _paginate_format, but returns a FastMCP ToolResult that carries
    BOTH the human-readable text (channel 1) AND JSON-safe structured data
    (channel 2) under structured_content.

    This is the pattern for opting a tool into structured output on FastMCP
    4.x while preserving the nicely formatted text. The text is identical to
    what _paginate_format produces; structured_content adds the raw item
    dicts plus pagination metadata so programmatic clients don't have to
    scrape the prose.
    """
    text = _paginate_format(items, formatter, limit, offset, empty_msg, separator)
    items = items or []
    total, page = _page_slice(items, limit, offset)
    top_level_uuids = {i.get('uuid') for i in items}
    safe_items = _drop_nested_duplicates(_json_safe(page), top_level_uuids)
    structured = {
        "items": safe_items,
        "count": len(safe_items),
        "total": total,
        "offset": offset,
        "limit": limit,
    }
    return ToolResult(content=text, structured_content=structured)


def _error_result(msg):
    """ToolResult for an error / early-return path: human-readable text plus a
    structured {"error": msg} so structured-output clients see it too."""
    return ToolResult(content=msg, structured_content={"error": msg})


@mcp.tool(title="Get Inbox", annotations=_annotations("Get Inbox", READ))
async def get_inbox(limit: int = None, offset: int = 0) -> ToolResult:
    """Get todos from Inbox

    Args:
        limit: Maximum number of items to return (default: all)
        offset: Number of items to skip from the start (default: 0)
    """
    err = _validate_pagination(limit, offset)
    if err:
        return _error_result(err)
    todos = things.inbox(include_items=True)
    return _paginate_result(todos, format_todo, limit, offset, "No items found")

@mcp.tool(title="Get Today", annotations=_annotations("Get Today", READ))
async def get_today(limit: int = None, offset: int = 0) -> ToolResult:
    """Get todos due today

    Args:
        limit: Maximum number of items to return (default: all)
        offset: Number of items to skip from the start (default: 0)
    """
    err = _validate_pagination(limit, offset)
    if err:
        return _error_result(err)
    try:
        todos = things.today(include_items=True)
    except TypeError:
        todos = _today_fallback()
    todos = filter_someday_project_tasks(todos or [])
    return _paginate_result(todos, format_todo, limit, offset, "No items found")

@mcp.tool(title="Get Upcoming", annotations=_annotations("Get Upcoming", READ))
async def get_upcoming(limit: int = None, offset: int = 0) -> ToolResult:
    """Get upcoming todos, including the next instance of each repeating todo

    Repeating todos appear as their template (things.py 1.1.0+): no start_date,
    and next_instance_start_date for when Things will generate the next copy.

    Args:
        limit: Maximum number of items to return (default: all)
        offset: Number of items to skip from the start (default: 0)
    """
    err = _validate_pagination(limit, offset)
    if err:
        return _error_result(err)
    todos = things.upcoming(include_items=True)
    todos = filter_someday_project_tasks(todos or [])
    return _paginate_result(todos, format_todo, limit, offset, "No items found")


def _next_instance_sort_key(template):
    """Sort templates by next instance date, those without one last, then title."""
    next_instance = template.get('next_instance_start_date')
    return (next_instance is None, str(next_instance or ''), (template.get('title') or '').lower())


@mcp.tool(title="Get Repeating To-Dos", annotations=_annotations("Get Repeating To-Dos", READ))
async def get_repeating_templates(limit: int = None, offset: int = 0) -> ToolResult:
    """Get the templates of repeating todos: the rule items Things generates each instance from

    Each template carries next_instance_start_date, the date Things will create
    the next real todo. It is absent when Things has no next instance date
    (a paused template, or one that repeats after completion while an instance
    is still open). Templates sort by that date, those without one last, then by
    title. The generated instances are ordinary todos and appear in the other
    list tools; templates appear only here and in get_upcoming.

    Args:
        limit: Maximum number of items to return (default: all)
        offset: Number of items to skip from the start (default: 0)
    """
    err = _validate_pagination(limit, offset)
    if err:
        return _error_result(err)
    templates = things.todos(is_repeating_template=True, include_items=True) or []
    templates.sort(key=_next_instance_sort_key)
    return _paginate_result(
        templates, format_repeating_template, limit, offset, "No repeating todos found"
    )

@mcp.tool(title="Get Anytime", annotations=_annotations("Get Anytime", READ))
async def get_anytime(limit: int = None, offset: int = 0) -> ToolResult:
    """Get todos from Anytime list

    Args:
        limit: Maximum number of items to return (default: all)
        offset: Number of items to skip from the start (default: 0)
    """
    err = _validate_pagination(limit, offset)
    if err:
        return _error_result(err)
    todos = things.anytime(include_items=True)
    todos = filter_someday_project_tasks(todos or [])
    return _paginate_result(todos, format_todo, limit, offset, "No items found")

@mcp.tool(title="Get Someday", annotations=_annotations("Get Someday", READ))
async def get_someday(limit: int = None, offset: int = 0) -> ToolResult:
    """Get todos from Someday list, including tasks in Someday projects

    Args:
        limit: Maximum number of items to return (default: all)
        offset: Number of items to skip from the start (default: 0)
    """
    err = _validate_pagination(limit, offset)
    if err:
        return _error_result(err)
    todos = things.someday(include_items=True)
    if todos is None:
        todos = []
    # Also include tasks that have start="Anytime" but belong to a Someday project
    # (directly or via a heading), since Things.py doesn't inherit project Someday status
    someday_project_ids, heading_to_project = _get_someday_context()
    if someday_project_ids:
        anytime_todos = things.anytime(include_items=True) or []
        existing_uuids = {t['uuid'] for t in todos}
        for todo in anytime_todos:
            if _is_in_someday_project(todo, someday_project_ids, heading_to_project) and todo['uuid'] not in existing_uuids:
                todos.append(todo)
    return _paginate_result(todos, format_todo, limit, offset, "No items found")

_LOGBOOK_PERIOD_RE = re.compile(r'(\d+)([dwmy])')
_LOGBOOK_PERIOD_DAYS = {'d': 1, 'w': 7, 'm': 30, 'y': 365}


def _parse_logbook_period(period: str):
    """Return a timedelta for strings like '7d', '2w', '3m', '1y', or None."""
    match = _LOGBOOK_PERIOD_RE.fullmatch(period.strip().lower())
    if not match:
        return None
    return timedelta(days=int(match.group(1)) * _LOGBOOK_PERIOD_DAYS[match.group(2)])


def _invalid_period_error(period, first_example):
    return _error_result(
        f"Invalid period {period!r}. Use a number followed by d/w/m/y, "
        f"e.g. '{first_example}', '2w', '3m', '1y'."
    )


def _item_datetime(todo, key):
    """Parse a todo's local-time date field (e.g. 'stop_date', 'created') into a
    naive datetime, or None if absent/unparseable."""
    value = todo.get(key)
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value).replace(' ', 'T'))
    except ValueError:
        return None


@mcp.tool(title="Get Logbook", annotations=_annotations("Get Logbook", READ))
async def get_logbook(period: str = "7d", limit: int = 50, offset: int = 0,
                      project_uuid: str = None) -> ToolResult:
    """Get completed and canceled todos from Logbook, defaults to last 7 days, optionally filtered by project

    Args:
        period: Time period to look back (e.g., '3d', '1w', '2m', '1y'). Defaults to '7d'
        limit: Maximum number of entries to return. Defaults to 50
        offset: Number of entries to skip from the start (default: 0)
        project_uuid: Optional UUID of a project to filter by; includes items
            under the project's headings
    """
    err = _validate_pagination(limit, offset)
    if err:
        return _error_result(err)
    # things.last(period, status='completed') filters on creationDate, not
    # stopDate — so tasks created before the window but completed inside it
    # are invisible (which is most tasks in real use). Fetch all logged
    # tasks and filter on stop_date in Python. The Logbook holds both
    # completed and canceled tasks, so query both statuses.
    delta = _parse_logbook_period(period)
    if delta is None:
        return _invalid_period_error(period, '7d')

    cutoff = datetime.now() - delta
    # things.py compares stop_date as a local date, so this day-level bound
    # only drops tasks the exact datetime check below would drop anyway.
    since = f">={cutoff.date().isoformat()}"
    logged = []
    for status in ('completed', 'canceled'):
        logged.extend(things.tasks(status=status, include_items=True,
                                   project=project_uuid, stop_date=since) or [])
    in_window = []
    for todo in logged:
        stopped = _item_datetime(todo, 'stop_date')
        if stopped is not None and stopped >= cutoff:
            in_window.append((stopped, todo))
    in_window.sort(key=lambda pair: pair[0], reverse=True)
    todos = [t for _, t in in_window]

    return _paginate_result(todos, format_todo, limit, offset, "No items found")

@mcp.tool(title="Get Trash", annotations=_annotations("Get Trash", READ))
async def get_trash(limit: int = None, offset: int = 0) -> ToolResult:
    """Get trashed todos

    Args:
        limit: Maximum number of items to return (default: all)
        offset: Number of items to skip from the start (default: 0)
    """
    err = _validate_pagination(limit, offset)
    if err:
        return _error_result(err)
    todos = things.trash(include_items=True)
    return _paginate_result(todos, format_todo, limit, offset, "No items found")

@mcp.tool(title="Get To-Dos", annotations=_annotations("Get To-Dos", READ))
async def get_todos(project_uuid: str = None, include_items: bool = True,
                    limit: int = None, offset: int = 0) -> ToolResult:
    """Get todos from Things, optionally filtered by project

    Returns both human-readable text and structured JSON (the raw todo dicts
    plus pagination metadata) so MCP clients can consume either form.

    Args:
        project_uuid: Optional UUID of a specific project to get todos from
        include_items: Include checklist items
        limit: Maximum number of items to return (default: all)
        offset: Number of items to skip from the start (default: 0)
    """
    err = _validate_pagination(limit, offset)
    if err:
        return _error_result(err)
    if project_uuid:
        project = things.get(project_uuid)
        if not project or project.get('type') != 'project':
            return _error_result(f"Error: Invalid project UUID '{project_uuid}'")

    todos = things.todos(project=project_uuid, start=None, include_items=include_items)
    return _paginate_result(todos, format_todo, limit, offset, "No todos found")

@mcp.tool(title="Get Projects", annotations=_annotations("Get Projects", READ))
async def get_projects(include_items: bool = False, limit: int = None, offset: int = 0) -> ToolResult:
    """Get all projects from Things

    Args:
        include_items: Include tasks within projects
        limit: Maximum number of items to return (default: all)
        offset: Number of items to skip from the start (default: 0)
    """
    err = _validate_pagination(limit, offset)
    if err:
        return _error_result(err)
    projects = things.projects(include_items=include_items)
    return _paginate_result(
        projects, lambda p: format_project(p, include_items),
        limit, offset, "No projects found"
    )

@mcp.tool(title="Get Areas", annotations=_annotations("Get Areas", READ))
async def get_areas(include_items: bool = False, limit: int = None, offset: int = 0) -> ToolResult:
    """Get all areas from Things

    Args:
        include_items: Include projects and tasks within areas
        limit: Maximum number of items to return (default: all)
        offset: Number of items to skip from the start (default: 0)
    """
    err = _validate_pagination(limit, offset)
    if err:
        return _error_result(err)
    areas = things.areas(include_items=include_items)
    return _paginate_result(
        areas, lambda a: format_area(a, include_items),
        limit, offset, "No areas found"
    )

@mcp.tool(title="Get Tags", annotations=_annotations("Get Tags", READ))
async def get_tags(include_items: bool = False, limit: int = None, offset: int = 0) -> ToolResult:
    """Get all tags

    Args:
        include_items: Include items tagged with each tag
        limit: Maximum number of items to return (default: all)
        offset: Number of items to skip from the start (default: 0)
    """
    err = _validate_pagination(limit, offset)
    if err:
        return _error_result(err)
    tags = things.tags(include_items=include_items)
    return _paginate_result(
        tags, lambda t: format_tag(t, include_items),
        limit, offset, "No tags found"
    )

@mcp.tool(title="Get Tagged Items", annotations=_annotations("Get Tagged Items", READ))
async def get_tagged_items(tag: str, limit: int = None, offset: int = 0) -> ToolResult:
    """Get items with a specific tag

    Args:
        tag: Tag title to filter by
        limit: Maximum number of items to return (default: all)
        offset: Number of items to skip from the start (default: 0)
    """
    err = _validate_pagination(limit, offset)
    if err:
        return _error_result(err)
    todos = things.todos(tag=tag, include_items=True)
    return _paginate_result(todos, format_todo, limit, offset, f"No items found with tag '{tag}'")

@mcp.tool(title="Get Tag Usage", annotations=_annotations("Get Tag Usage", READ))
async def get_tag_usage(only_unused: bool = False) -> str:
    """Report how many items use each tag, sorted by usage (highest first).

    Useful for cleaning up tags that accumulate over time. Identify
    rarely-used or unused tags first; then either remove them from any
    remaining items (via update_todo's tags parameter) or delete the
    tag manually in Things — the URL scheme does not support tag
    deletion or renaming.

    Args:
        only_unused: If true, return only tags with zero items.
    """
    tags = things.tags()
    if not tags:
        return "No tags found"

    open_counts, all_counts = Counter(), Counter()
    for item in things.tasks(status=None) or []:
        is_open = item.get('type') == 'to-do' and item.get('status') == 'incomplete'
        for title in item.get('tags') or []:
            all_counts[title] += 1
            if is_open:
                open_counts[title] += 1
    rows = [(tag['title'], open_counts[tag['title']], all_counts[tag['title']]) for tag in tags]

    if only_unused:
        rows = [r for r in rows if r[2] == 0]
        if not rows:
            return "No unused tags"
        rows.sort(key=lambda r: r[0].lower())
    else:
        rows.sort(key=lambda r: (-r[2], r[0].lower()))

    return "\n".join(f"{name}: {open_c} open, {all_c} total" for name, open_c, all_c in rows)

@mcp.tool(title="Get Headings", annotations=_annotations("Get Headings", READ))
async def get_headings(project_uuid: str = None, limit: int = None, offset: int = 0) -> ToolResult:
    """Get headings from Things

    Args:
        project_uuid: Optional UUID of a specific project to get headings from
        limit: Maximum number of items to return (default: all)
        offset: Number of items to skip from the start (default: 0)
    """
    err = _validate_pagination(limit, offset)
    if err:
        return _error_result(err)
    if project_uuid:
        project = things.get(project_uuid)
        if not project or project.get('type') != 'project':
            return _error_result(f"Error: Invalid project UUID '{project_uuid}'")
        headings = things.tasks(type='heading', project=project_uuid)
    else:
        headings = things.tasks(type='heading')

    return _paginate_result(headings, format_heading, limit, offset, "No headings found")

@mcp.tool(title="Find To-Dos", annotations=_annotations("Find To-Dos", READ))
async def search_todos(query: str, limit: int = None, offset: int = 0) -> ToolResult:
    """Search todos by title or notes

    Args:
        query: Search term to look for in todo titles and notes
        limit: Maximum number of items to return (default: all)
        offset: Number of items to skip from the start (default: 0)
    """
    err = _validate_pagination(limit, offset)
    if err:
        return _error_result(err)
    todos = things.search(query, include_items=True)
    return _paginate_result(todos, format_todo, limit, offset, f"No todos found matching '{query}'")

@mcp.tool(title="Find Items", annotations=_annotations("Find Items", READ))
async def search_advanced(
    status: str = None,
    start_date: str = None,
    stop_date: str = None,
    deadline: str = None,
    tag: str = None,
    area: str = None,
    project: str = None,
    type: str = None,
    last: str = None,
    limit: int = None,
    offset: int = 0
) -> ToolResult:
    """Advanced todo search with multiple filters

    Args:
        status: Filter by todo status (incomplete, completed, canceled)
        start_date: Filter by start date (YYYY-MM-DD)
        stop_date: Filter by completion/cancellation date (YYYY-MM-DD with optional
            operator, e.g. '>=2024-01-01', or 'past'/'future')
        deadline: Filter by deadline (YYYY-MM-DD)
        tag: Filter by tag
        area: Filter by area UUID
        project: Filter by project UUID (includes items under the project's headings)
        type: Filter by item type (to-do, project, heading)
        last: Filter by creation date (e.g., '3d' for last 3 days, '1w' for last week, '1y' for last year)
        limit: Maximum number of items to return (default: all)
        offset: Number of items to skip from the start (default: 0)
    """
    err = _validate_pagination(limit, offset)
    if err:
        return _error_result(err)
    filters = dict(status=status, start_date=start_date, stop_date=stop_date,
                   deadline=deadline, tag=tag, area=area, project=project, last=last)
    search_params = {k: v for k, v in filters.items() if v}

    if type:
        # Use things.tasks() when type is specified since things.todos()
        # hardcodes type="to-do"
        todos = things.tasks(type=type, include_items=True, **search_params)
    else:
        todos = things.todos(include_items=True, **search_params)
    return _paginate_result(todos, format_todo, limit, offset, "No matching todos found")

@mcp.tool(title="Get Recent Items", annotations=_annotations("Get Recent Items", READ))
async def get_recent(period: str, limit: int = None, offset: int = 0) -> ToolResult:
    """Get open (incomplete) items created within a rolling time window, newest first

    Args:
        period: How far back from now to look (e.g., '1d' = the last 24 hours, '1w', '2m', '1y')
        limit: Maximum number of items to return (default: all)
        offset: Number of items to skip from the start (default: 0)
    """
    err = _validate_pagination(limit, offset)
    if err:
        return _error_result(err)
    delta = _parse_logbook_period(period)
    if delta is None:
        return _invalid_period_error(period, '1d')
    # things.last() compares the local-time creation date against SQLite's
    # UTC 'now', so its window is skewed by the UTC offset (west of UTC, '1d'
    # misses items from earlier in the day). It also rejects months. Over-fetch
    # by a day and filter on 'created' (local time) in Python.
    todos = things.last(f"{delta.days + 1}d", include_items=True) or []
    cutoff = datetime.now() - delta
    todos = [t for t in todos
             if (created := _item_datetime(t, 'created')) is not None and created >= cutoff]
    return _paginate_result(todos, format_todo, limit, offset, f"No items found in the last {period}")

@mcp.tool(title="Create To-Do", annotations=_annotations("Create To-Do", CREATE))
async def add_todo(
    title: str,
    notes: str = None,
    when: str = None,
    deadline: str = None,
    tags: List[str] = None,
    checklist_items: List[str] = None,
    list_id: str = None,
    list_title: str = None,
    heading: str = None,
    heading_id: str = None
) -> str:
    """Create a new todo in Things

    Args:
        title: Title of the todo
        notes: Notes for the todo
        when: When to schedule the todo (today, tomorrow, evening, anytime, someday, YYYY-MM-DD,
            or an English phrase such as "next tuesday" or "in 3 days").
            Use YYYY-MM-DD@HH:MM format to add a reminder (e.g., 2024-01-15@14:30)
        deadline: Deadline for the todo (YYYY-MM-DD)
        tags: Tags to apply to the todo. Only tags that already exist in Things are applied
        checklist_items: Checklist items to add
        list_id: ID of project/area to add to
        list_title: Title of project/area to add to
        heading: Heading title to add under
        heading_id: Heading ID to add under (takes precedence over heading)
    """
    url = url_scheme.add_todo(
        title=title,
        notes=notes,
        when=when,
        deadline=deadline,
        tags=tags,
        checklist_items=checklist_items,
        list_id=list_id,
        list_title=list_title,
        heading=heading,
        heading_id=heading_id
    )
    url_scheme.execute_url(url)
    return f"Created new todo: {title}" + _skipped_tags_note(tags)

@mcp.tool(title="Create Area", annotations=_annotations("Create Area", CREATE))
async def add_area(title: str) -> str:
    """Create a new Area in Things 3

    Areas are top-level containers in Things 3 (e.g. "Work", "Personal", "Backlog").
    The Things URL scheme cannot create Areas, so this uses AppleScript.

    Args:
        title: Title of the area
    """
    area_id = url_scheme.add_area(title=title)
    return f"Created new area: {title} (id: {area_id})"

@mcp.tool(title="Edit Area", annotations=_annotations("Edit Area", EDIT))
async def update_area(id: str, title: str = None, tags: List[str] = None) -> str:
    """Update an existing Area in Things 3 (rename and/or set tags)

    The Things URL scheme has no area operations, so this uses AppleScript.
    Only the fields you provide are changed.

    Note: there is no delete_area tool by design — deleting an Area in Things
    also deletes every project it contains, which is destructive and cannot be
    undone. Areas can be created, read, and updated here, but not deleted.

    Args:
        id: UUID of the area to update
        title: New name for the area
        tags: Tags to set on the area (replaces existing tags; only tags that
            already exist in Things are applied)
    """
    if title is None and tags is None:
        return "No changes specified — pass title and/or tags."
    url_scheme.update_area(area_id=id, title=title, tags=tags)
    changed = []
    if title is not None:
        changed.append(f"title={title!r}")
    if tags is not None:
        changed.append(f"tags={tags}")
    return f"Updated area {id}: {', '.join(changed)}" + _skipped_tags_note(tags)

@mcp.tool(title="Create Project", annotations=_annotations("Create Project", CREATE))
async def add_project(
    title: str,
    notes: str = None,
    when: str = None,
    deadline: str = None,
    tags: List[str] = None,
    area_id: str = None,
    area_title: str = None,
    todos: List[str] = None
) -> str:
    """Create a new project in Things

    Args:
        title: Title of the project
        notes: Notes for the project
        when: When to schedule the project (today, tomorrow, evening, anytime, someday, YYYY-MM-DD,
            or an English phrase such as "next tuesday" or "in 3 days").
            Use YYYY-MM-DD@HH:MM format to add a reminder (e.g., 2024-01-15@14:30)
        deadline: Deadline for the project (YYYY-MM-DD)
        tags: Tags to apply to the project. Only tags that already exist in Things are applied
        area_id: ID of area to add to
        area_title: Title of area to add to
        todos: Initial todos to create in the project
    """
    url = url_scheme.add_project(
        title=title,
        notes=notes,
        when=when,
        deadline=deadline,
        tags=tags,
        area_id=area_id,
        area_title=area_title,
        todos=todos
    )
    url_scheme.execute_url(url)
    return f"Created new project: {title}" + _skipped_tags_note(tags)

@mcp.tool(title="Edit To-Do", annotations=_annotations("Edit To-Do", EDIT))
async def update_todo(
    id: str,
    title: str = None,
    notes: str = None,
    when: str = None,
    deadline: str = None,
    tags: List[str] = None,
    add_tags: List[str] = None,
    completed: bool = None,
    canceled: bool = None,
    list: str = None,
    list_id: str = None,
    heading: str = None,
    heading_id: str = None,
    checklist_items: List[str] = None,
    prepend_checklist_items: List[str] = None,
    append_checklist_items: List[str] = None,
) -> str:
    """Update an existing todo in Things

    Args:
        id: ID of the todo to update
        title: New title
        notes: New notes
        when: New schedule (today, tomorrow, evening, anytime, someday, YYYY-MM-DD,
            or an English phrase such as "next tuesday" or "in 3 days").
            Use YYYY-MM-DD@HH:MM format to add a reminder (e.g., 2024-01-15@14:30)
        deadline: New deadline (YYYY-MM-DD)
        tags: New tags (replaces all existing tags). Only tags that already exist in Things are applied
        add_tags: Tags to append without removing existing tags. Only tags that already exist in Things are applied
        completed: Mark as completed
        canceled: Mark as canceled
        list: The title of a project or area to move the to-do into
        list_id: The ID of a project or area to move the to-do into (takes precedence over list)
        heading: The heading title to move the to-do under
        heading_id: The heading ID to move the to-do under (takes precedence over heading)
        checklist_items: Replace the entire checklist with these items. Pass an
            empty list to clear the checklist.
        prepend_checklist_items: Add these items to the start of the existing checklist
        append_checklist_items: Add these items to the end of the existing checklist
    """
    if error := _wrong_type_error(id, 'to-do'):
        return error
    if errors := _repeating_template_errors(
            [id], when=when, deadline=deadline, completed=completed, canceled=canceled):
        return errors[0]
    try:
        url = url_scheme.update_todo(
            id=id,
            title=title,
            notes=notes,
            when=when,
            deadline=deadline,
            tags=tags,
            add_tags=add_tags,
            completed=completed,
            canceled=canceled,
            list=list,
            list_id=list_id,
            heading=heading,
            heading_id=heading_id,
            checklist_items=checklist_items,
            prepend_checklist_items=prepend_checklist_items,
            append_checklist_items=append_checklist_items,
        )
    except url_scheme.AuthTokenUnavailable as e:
        return str(e)
    url_scheme.execute_url(url)
    return f"Updated todo with ID: {id}" + _skipped_tags_note(tags, add_tags)

@mcp.tool(title="Edit To-Dos", annotations=_annotations("Edit To-Dos", EDIT))
async def bulk_update_todos(
    ids: List[str],
    list: str = None,
    list_id: str = None,
    tags: List[str] = None,
    add_tags: List[str] = None,
    when: str = None,
    deadline: str = None,
    heading: str = None,
    heading_id: str = None,
    completed: bool = None,
    canceled: bool = None,
) -> str:
    """Apply the same change to many to-dos in a single Things round-trip.

    Use for weekly-review style operations — e.g. "move every grocery item
    in my inbox to Shopping List", "tag this batch with 'next-quarter'",
    "complete all of these". One URL invocation replaces N sequential
    update_todo calls, which makes 20-task moves feel instant instead of
    taking minutes.

    All non-None parameters apply to every id in 'ids'. For per-item
    changes use update_todo individually.

    Args:
        ids: UUIDs of todos to update
        list: Project/area title to move all into
        list_id: Project/area UUID to move all into (takes precedence over list)
        tags: Replace tags on all (existing tags removed). Only tags that already exist in Things are applied
        add_tags: Append tags to all (existing tags preserved). Only tags that already exist in Things are applied
        when: Reschedule all (today, tomorrow, evening, anytime, someday, YYYY-MM-DD,
            or an English phrase such as "next tuesday" or "in 3 days")
        deadline: Set deadline on all (YYYY-MM-DD)
        heading: Move all under this heading title
        heading_id: Move all under this heading UUID (takes precedence over heading)
        completed: Mark all completed
        canceled: Mark all canceled
    """
    if not ids:
        return "No items to update"

    attributes: dict = {}
    if list_id is not None:
        attributes['list-id'] = list_id
    elif list is not None:
        attributes['list'] = list
    if tags is not None:
        attributes['tags'] = tags
    if add_tags is not None:
        attributes['add-tags'] = add_tags
    if when is not None:
        attributes['when'] = when
    if deadline is not None:
        attributes['deadline'] = deadline
    if heading_id is not None:
        attributes['heading-id'] = heading_id
    elif heading is not None:
        attributes['heading'] = heading
    if completed is not None:
        attributes['completed'] = completed
    if canceled is not None:
        attributes['canceled'] = canceled

    if not attributes:
        return "No changes specified — pass at least one attribute (list, tags, when, …)."

    errors = [e for e in (_wrong_type_error(uid, 'to-do') for uid in ids) if e]
    errors += _repeating_template_errors(
        ids, when=when, deadline=deadline, completed=completed, canceled=canceled)
    if errors:
        return "Nothing was updated.\n" + "\n".join(errors)

    try:
        token = url_scheme.require_auth_token()
    except url_scheme.AuthTokenUnavailable as e:
        return str(e)

    payload = [
        {"type": "to-do", "operation": "update", "id": uid, "attributes": attributes}
        for uid in ids
    ]
    url = url_scheme.json_command(payload, auth_token=token)
    url_scheme.execute_url(url)
    return f"Submitted bulk update for {len(ids)} todos" + _skipped_tags_note(tags, add_tags)

@mcp.tool(title="Edit Project", annotations=_annotations("Edit Project", EDIT))
async def update_project(
    id: str,
    title: str = None,
    notes: str = None,
    when: str = None,
    deadline: str = None,
    tags: List[str] = None,
    completed: bool = None,
    canceled: bool = None,
    area: str = None,
    area_id: str = None,
) -> str:
    """Update an existing project in Things

    Args:
        id: ID of the project to update
        title: New title
        notes: New notes
        when: New schedule (today, tomorrow, evening, anytime, someday, YYYY-MM-DD,
            or an English phrase such as "next tuesday" or "in 3 days").
            Use YYYY-MM-DD@HH:MM format to add a reminder (e.g., 2024-01-15@14:30)
        deadline: New deadline (YYYY-MM-DD)
        tags: New tags. Only tags that already exist in Things are applied
        completed: Mark as completed
        canceled: Mark as canceled
        area: The title of an area to move the project into
        area_id: The ID of an area to move the project into (takes precedence over area)
    """
    if error := _wrong_type_error(id, 'project'):
        return error
    if errors := _repeating_template_errors(
            [id], when=when, deadline=deadline, completed=completed, canceled=canceled):
        return errors[0]
    try:
        url = url_scheme.update_project(
            id=id,
            title=title,
            notes=notes,
            when=when,
            deadline=deadline,
            tags=tags,
            completed=completed,
            canceled=canceled,
            area=area,
            area_id=area_id,
        )
    except url_scheme.AuthTokenUnavailable as e:
        return str(e)
    url_scheme.execute_url(url)
    return f"Updated project with ID: {id}" + _skipped_tags_note(tags)

@mcp.tool(title="Show Items", annotations=_annotations("Show Items", SHOW))
async def show_item(
    id: str,
    query: str = None,
    filter_tags: List[str] = None
) -> str:
    """Show a specific item or list in Things

    Args:
        id: ID of item to show, or one of: inbox, today, upcoming, anytime, someday, logbook
        query: Optional query to filter by
        filter_tags: Optional tags to filter by
    """
    url = url_scheme.show(
        id=id,
        query=query,
        filter_tags=filter_tags
    )
    url_scheme.execute_url(url)
    return f"Showing item: {id}"

@mcp.tool(title="Search in Things", annotations=_annotations("Search in Things", SHOW))
async def search_items(query: str) -> str:
    """Search for items in Things

    Args:
        query: Search query
    """
    url = url_scheme.search(query)
    url_scheme.execute_url(url)
    return f"Searching for '{query}'"


def main():
    """Main entry point for the Things MCP server."""
    if TRANSPORT == "http":
        mcp.auth = _http_auth_from_env()
        mcp.run(transport="http", host=HTTP_HOST, port=HTTP_PORT)
    else:
        mcp.run()


if __name__ == "__main__":
    main()

import json as _json
import urllib.parse
import subprocess
import things
from typing import Optional, Dict, Any, List

# When parameter accepted values:
# - Keywords: "today", "tomorrow", "evening", "anytime", "someday"
# - Date string: "yyyy-mm-dd" (e.g., "2024-01-15") or natural language ("in 3 days", "next tuesday")
# - DateTime string: "yyyy-mm-dd@HH:MM" (e.g., "2024-01-15@14:30") - adds a reminder at that time


def format_when_with_reminder(date: str, time: str) -> str:
    """Format a date and time into a Things datetime string for reminders.

    Args:
        date: Date in yyyy-mm-dd format, or "today"/"tomorrow"/natural language
        time: Time in HH:MM (24h) or H:MMPM (12h) format (e.g., "14:30" or "2:30PM")

    Returns:
        Formatted datetime string (e.g., "2024-01-15@14:30")

    Example:
        >>> format_when_with_reminder("2024-01-15", "14:30")
        '2024-01-15@14:30'
        >>> format_when_with_reminder("tomorrow", "9:00AM")
        'tomorrow@9:00AM'
    """
    return f"{date}@{time}"

def execute_url(url: str) -> None:
    """Execute a Things URL without bringing Things to the foreground."""
    try:
        subprocess.run([
            'osascript', '-e',
            f'do shell script "open -g \\"{url}\\""'
        ], check=True, capture_output=True, text=True)
    except subprocess.CalledProcessError:
        subprocess.run(['open', '-g', url], check=True)


def _applescript_escape(s: str) -> str:
    """Escape a string for use inside an AppleScript string literal.

    Backslashes first, then double quotes, so user input cannot close the
    literal and inject AppleScript.
    """
    return s.replace('\\', '\\\\').replace('"', '\\"')


def add_area(title: str) -> str:
    """Create a new Area in Things 3 via AppleScript.

    The Things URL scheme has no add-area command, so we use AppleScript instead.
    Returns the new Area's UUID.
    """
    escaped_title = _applescript_escape(title)
    applescript = (
        'tell application "Things3"\n'
        f'  set newArea to make new area with properties {{name:"{escaped_title}"}}\n'
        '  return id of newArea\n'
        'end tell'
    )
    result = subprocess.run(
        ['osascript', '-e', applescript],
        check=True, capture_output=True, text=True
    )
    return result.stdout.strip()


def update_area(area_id: str, title: Optional[str] = None,
                tags: Optional[list[str]] = None) -> None:
    """Update an existing Area in Things 3 via AppleScript.

    The Things URL scheme has no area operations, so we use AppleScript.
    Only the parameters that are provided are changed.

    Note: there is deliberately no delete_area. Deleting an Area in Things
    moves every project and to-do in it to the Trash, so one call could
    empty a whole area of the user's lists.

    Args:
        area_id: UUID of the area to update
        title: New name for the area
        tags: Tags to set on the area (replaces existing; Things only applies
            tags that already exist)
    """
    statements = []
    if title is not None:
        statements.append(f'set name of theArea to "{_applescript_escape(title)}"')
    if tags is not None:
        statements.append(f'set tag names of theArea to "{_applescript_escape(",".join(tags))}"')
    if not statements:
        return

    body = '\n  '.join(statements)
    applescript = (
        'tell application "Things3"\n'
        f'  set theArea to area id "{_applescript_escape(area_id)}"\n'
        f'  {body}\n'
        'end tell'
    )
    subprocess.run(
        ['osascript', '-e', applescript],
        check=True, capture_output=True, text=True
    )


AUTH_TOKEN_UNAVAILABLE = (
    "Things URL auth token unavailable. Enable it in Things → Settings → "
    "General → Enable Things URLs → Manage, then retry."
)


class AuthTokenUnavailable(Exception):
    """The Things URL scheme auth token is missing or could not be read."""


def require_auth_token() -> str:
    """Return the Things URL scheme auth token, or raise AuthTokenUnavailable.

    Things ignores update commands that lack the token, and the URL handoff
    cannot detect that, so callers must stop before sending.
    """
    try:
        token = things.token()
    except Exception as e:
        raise AuthTokenUnavailable(AUTH_TOKEN_UNAVAILABLE) from e
    if not token:
        raise AuthTokenUnavailable(AUTH_TOKEN_UNAVAILABLE)
    return token


def construct_url(command: str, params: Dict[str, Any]) -> str:
    """Construct a Things URL from command and parameters.

    Raises AuthTokenUnavailable for update commands when there is no token.
    """
    url = f"things:///{command}"
    params = dict(params)

    if command in ['update', 'update-project']:
        params['auth-token'] = require_auth_token()

    if params:
        encoded_params = []
        for key, value in params.items():
            if value is None:
                continue
            if isinstance(value, bool):
                value = str(value).lower()
            elif isinstance(value, list):
                value = ','.join(str(v) for v in value)
            # safe='' so '/' inside values (e.g. "2/13" in a title) is percent-encoded
            # as %2F. urllib.parse.quote's default safe='/' would leave it as a literal
            # slash, which Things parses as a path delimiter and silently truncates.
            encoded_params.append(f"{key}={urllib.parse.quote(str(value), safe='')}")

        url += "?" + "&".join(encoded_params)

    return url

def add_todo(title: str, notes: Optional[str] = None, when: Optional[str] = None,
             deadline: Optional[str] = None, tags: Optional[list[str]] = None,
             checklist_items: Optional[list[str]] = None, list_id: Optional[str] = None,
             list_title: Optional[str] = None, heading: Optional[str] = None,
             heading_id: Optional[str] = None,
             completed: Optional[bool] = None) -> str:
    """Construct URL to add a new todo.

    Args:
        title: Title of the todo
        notes: Notes for the todo
        when: Schedule the todo. Accepts:
            - Keywords: "today", "tomorrow", "evening", "anytime", "someday"
            - Date: "yyyy-mm-dd" or natural language ("in 3 days", "next tuesday")
            - DateTime (adds reminder): "yyyy-mm-dd@HH:MM" (e.g., "2024-01-15@14:30")
        deadline: Deadline date (yyyy-mm-dd)
        tags: List of tag names
        checklist_items: List of checklist item titles
        list_id: UUID of project/area to add to
        list_title: Title of project/area to add to
        heading: Heading title within project
        heading_id: UUID of heading within project
        completed: Mark as completed on creation
    """
    params = {
        'title': title,
        'notes': notes,
        'when': when,
        'deadline': deadline,
        'checklist-items': '\n'.join(checklist_items) if checklist_items else None,
        'list-id': list_id,
        'list': list_title,
        'heading': heading,
        'heading-id': heading_id,
        'completed': completed
    }

    if tags:
        params['tags'] = ','.join(tags)
    return construct_url('add', params)

def add_project(title: str, notes: Optional[str] = None, when: Optional[str] = None,
                deadline: Optional[str] = None, tags: Optional[list[str]] = None,
                area_id: Optional[str] = None, area_title: Optional[str] = None,
                todos: Optional[list[str]] = None) -> str:
    """Construct URL to add a new project.

    Args:
        title: Title of the project
        notes: Notes for the project
        when: Schedule the project. Accepts:
            - Keywords: "today", "tomorrow", "evening", "anytime", "someday"
            - Date: "yyyy-mm-dd" or natural language ("in 3 days", "next tuesday")
            - DateTime (adds reminder): "yyyy-mm-dd@HH:MM" (e.g., "2024-01-15@14:30")
        deadline: Deadline date (yyyy-mm-dd)
        tags: List of tag names
        area_id: UUID of area to add to
        area_title: Title of area to add to
        todos: List of todo titles to create in the project
    """
    params = {
        'title': title,
        'notes': notes,
        'when': when,
        'deadline': deadline,
        'area-id': area_id,
        'area': area_title,
        'to-dos': '\n'.join(todos) if todos else None
    }

    if tags:
        params['tags'] = ','.join(tags)

    return construct_url('add-project', params)

def update_todo(id: str, title: Optional[str] = None, notes: Optional[str] = None,
                when: Optional[str] = None, deadline: Optional[str] = None,
                tags: Optional[list[str]] = None,
                add_tags: Optional[list[str]] = None,
                completed: Optional[bool] = None,
                canceled: Optional[bool] = None, list: Optional[str] = None,
                list_id: Optional[str] = None, heading: Optional[str] = None,
                heading_id: Optional[str] = None,
                checklist_items: Optional[list[str]] = None,
                prepend_checklist_items: Optional[list[str]] = None,
                append_checklist_items: Optional[list[str]] = None) -> str:
    """Construct URL to update an existing todo.

    Args:
        id: UUID of the todo to update
        title: New title
        notes: New notes
        when: Reschedule the todo. Accepts:
            - Keywords: "today", "tomorrow", "evening", "anytime", "someday"
            - Date: "yyyy-mm-dd" or natural language ("in 3 days", "next tuesday")
            - DateTime (adds reminder): "yyyy-mm-dd@HH:MM" (e.g., "2024-01-15@14:30")
        deadline: New deadline (yyyy-mm-dd)
        tags: New tags (replaces existing)
        add_tags: Tags to append to the existing list (does not remove existing)
        completed: Mark as completed
        canceled: Mark as canceled
        list: Title of project/area to move to
        list_id: UUID of project/area to move to (takes precedence over list)
        heading: Heading title to move under
        heading_id: UUID of heading to move under (takes precedence over heading)
        checklist_items: Replace the entire checklist with these items. Pass an
            empty list to clear the checklist.
        prepend_checklist_items: Add these items to the start of the checklist
        append_checklist_items: Add these items to the end of the checklist
    """
    params = {
        'id': id,
        'title': title,
        'notes': notes,
        'when': when,
        'deadline': deadline,
        'tags': tags,
        'add-tags': add_tags,
        'completed': completed,
        'canceled': canceled,
        'list': list,
        'list-id': list_id,
        'heading': heading,
        'heading-id': heading_id,
        # Tested against None, not truthiness: checklist-items replaces the whole
        # checklist, so an empty list is the only way to clear it and has to reach
        # Things as 'checklist-items='. Truthiness would collapse [] to None and
        # construct_url would drop it, silently leaving the checklist in place.
        # prepend/append have no such case, since adding nothing is a no-op anyway.
        'checklist-items': '\n'.join(checklist_items) if checklist_items is not None else None,
        'prepend-checklist-items': '\n'.join(prepend_checklist_items) if prepend_checklist_items else None,
        'append-checklist-items': '\n'.join(append_checklist_items) if append_checklist_items else None,
    }
    return construct_url('update', params)

def update_project(id: str, title: Optional[str] = None, notes: Optional[str] = None,
                   when: Optional[str] = None, deadline: Optional[str] = None,
                   tags: Optional[list[str]] = None, completed: Optional[bool] = None,
                   canceled: Optional[bool] = None, area: Optional[str] = None,
                   area_id: Optional[str] = None) -> str:
    """Construct URL to update an existing project.

    Args:
        id: UUID of the project to update
        title: New title
        notes: New notes
        when: Reschedule the project. Accepts:
            - Keywords: "today", "tomorrow", "evening", "anytime", "someday"
            - Date: "yyyy-mm-dd" or natural language ("in 3 days", "next tuesday")
            - DateTime (adds reminder): "yyyy-mm-dd@HH:MM" (e.g., "2024-01-15@14:30")
        deadline: New deadline (yyyy-mm-dd)
        tags: New tags (replaces existing)
        completed: Mark as completed
        canceled: Mark as canceled
        area: Title of an area to move the project into
        area_id: UUID of an area to move the project into (takes precedence over area)
    """
    params = {
        'id': id,
        'title': title,
        'notes': notes,
        'when': when,
        'deadline': deadline,
        'tags': tags,
        'completed': completed,
        'canceled': canceled,
        'area-id': area_id,
        'area': area,
    }
    return construct_url('update-project', params)

def json_command(payload: List[Dict[str, Any]], auth_token: Optional[str] = None) -> str:
    """Construct a URL for Things' multi-operation 'json' endpoint.

    Each entry in payload follows the shape:
        {"type": "to-do", "operation": "create" | "update", "id"?: "<uuid>",
         "attributes": {... using hyphenated attribute names ...}}

    auth-token is required by Things whenever payload contains an 'update'
    operation; we include it whenever supplied so callers don't have to
    pre-classify the batch.
    """
    parts = [f"data={urllib.parse.quote(_json.dumps(payload), safe='')}"]
    if auth_token:
        parts.append(f"auth-token={urllib.parse.quote(auth_token, safe='')}")
    return "things:///json?" + "&".join(parts)


def show(id: str, query: Optional[str] = None, filter_tags: Optional[list[str]] = None) -> str:
    """Construct URL to show a specific item or list."""
    params = {
        'id': id,
        'query': query,
        'filter': filter_tags
    }
    return construct_url('show', params)

def search(query: str) -> str:
    """Construct URL to perform a search."""
    return construct_url('search', {'query': query})

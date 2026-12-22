from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime

import things

# Set by lookup_cache(): memoizes things.get() for the length of one tool call,
# so a page of todos sharing a project or area fetches it once.
_get_cache: ContextVar = ContextVar('_get_cache', default=None)


@contextmanager
def lookup_cache():
    """Memoize things.get() lookups made inside this block."""
    token = _get_cache.set({})
    try:
        yield
    finally:
        _get_cache.reset(token)


def _get(uuid):
    """things.get(uuid), memoized inside lookup_cache(). Exceptions are not cached."""
    cache = _get_cache.get()
    if cache is None:
        return things.get(uuid)
    if uuid not in cache:
        cache[uuid] = things.get(uuid)
    return cache[uuid]


def _safe_get(uuid):
    """Fetch an item by uuid, or None if the uuid is empty or the lookup fails."""
    if not uuid:
        return None
    try:
        return _get(uuid)
    except Exception:
        return None


def _title(obj):
    return obj['title'] if obj and obj.get('title') else None


def _calculate_age(date_str: str) -> str:
    """Helper function to calculate human-readable age from a date string.

    Args:
        date_str: ISO format date string

    Returns:
        Human-readable age string (e.g., "3 days ago", "2 weeks ago")

    Raises:
        ValueError: If date string cannot be parsed
        TypeError: If date_str is not a string
    """
    date_obj = datetime.fromisoformat(str(date_str))
    age = datetime.now() - date_obj
    days = age.days

    if days == 0:
        return "today"
    elif days == 1:
        return "1 day ago"
    elif days < 7:
        return f"{days} days ago"
    elif days < 30:
        weeks = days // 7
        return f"{weeks} week{'s' if weeks > 1 else ''} ago"
    elif days < 365:
        months = days // 30
        return f"{months} month{'s' if months > 1 else ''} ago"
    else:
        years = days // 365
        return f"{years} year{'s' if years > 1 else ''} ago"


def _lookup_title(uuid):
    """Fetch an item by uuid and return its title, or None if missing/broken."""
    return _title(_safe_get(uuid))


def _resolve_parent_project(todo):
    """Return a todo's project, or None.

    A todo under a heading may have no project field of its own; its project
    is the heading's project.
    """
    if todo.get('project'):
        return _safe_get(todo['project'])
    if todo.get('heading'):
        heading = _safe_get(todo['heading'])
        if heading and heading.get('project'):
            return _safe_get(heading['project'])
    return None


def _append_timestamps(text: str, item: dict) -> str:
    """Append 'Created/Age' and 'Modified/Last modified' lines if present.

    Shared by format_todo, format_project, format_area and format_heading.
    """
    if item.get('created'):
        text += f"\nCreated: {item['created']}"
        try:
            text += f"\nAge: {_calculate_age(item['created'])}"
        except (ValueError, TypeError):
            pass
    if item.get('modified'):
        text += f"\nModified: {item['modified']}"
        try:
            text += f"\nLast modified: {_calculate_age(item['modified'])}"
        except (ValueError, TypeError):
            pass
    return text


def format_todo(todo: dict) -> str:
    """Helper function to format a single todo into a readable string."""
    todo_text = f"Title: {todo['title']}"
    todo_text += f"\nUUID: {todo['uuid']}"
    todo_text += f"\nType: {todo['type']}"

    if todo.get('status'):
        todo_text += f"\nStatus: {todo['status']}"

    parent_project = _resolve_parent_project(todo)

    # A repeating to-do's template (things.py 1.1.0+) has no start_date; its
    # next_instance_start_date says when Things will generate the next copy.
    # Things stores templates with start "Someday", but the app shows them in
    # Upcoming, so the next instance date replaces the List line. The key is
    # present (possibly None) only when the caller passed a template.
    if 'next_instance_start_date' in todo:
        next_instance = todo['next_instance_start_date']
        if next_instance:
            todo_text += f"\nRepeating: next instance {next_instance}"
        else:
            todo_text += "\nRepeating: no next instance scheduled"
    elif todo.get('start'):
        effective_start = todo['start']
        if effective_start != 'Someday' and parent_project and parent_project.get('start') == 'Someday':
            effective_start = 'Someday'
            todo_text += f"\nList: {effective_start} (inherited from project)"
        else:
            todo_text += f"\nList: {effective_start}"

    if todo.get('start_date'):
        todo_text += f"\nStart Date: {todo['start_date']}"
    if todo.get('reminder_time'):
        todo_text += f"\nReminder: {todo['reminder_time']}"
    if todo.get('deadline'):
        todo_text += f"\nDeadline: {todo['deadline']}"
    if todo.get('stop_date'):
        todo_text += f"\nCompleted: {todo['stop_date']}"

    todo_text = _append_timestamps(todo_text, todo)

    if todo.get('notes'):
        todo_text += f"\nNotes: {todo['notes']}"

    if parent_project:
        todo_text += f"\nProject: {parent_project['title']}"

    heading_title = _lookup_title(todo.get('heading'))
    if heading_title:
        todo_text += f"\nHeading: {heading_title}"

    area_title = _lookup_title(todo.get('area'))
    if area_title:
        todo_text += f"\nArea: {area_title}"

    if todo.get('tags'):
        todo_text += f"\nTags: {', '.join(todo['tags'])}"

    if isinstance(todo.get('checklist'), list):
        todo_text += "\nChecklist:"
        for item in todo['checklist']:
            checkbox = "✓" if item.get('status') == 'completed' else "☐"
            todo_text += f"\n  {checkbox} {item['title']}"

    return todo_text


def format_repeating_template(template: dict) -> str:
    """Format a repeating to-do's template, as returned by
    ``things.tasks(is_repeating_template=True)`` (things.py 1.1.0+).

    things.py omits ``next_instance_start_date`` when Things has no next
    instance date for the template (a paused template, or one that repeats after
    completion while an instance is still open). Put the key back so format_todo
    knows it has a template and says so instead of showing the stored "Someday" list.
    """
    return format_todo({
        **template,
        'next_instance_start_date': template.get('next_instance_start_date'),
    })


def format_project(project: dict, include_items: bool = False) -> str:
    """Helper function to format a single project."""
    project_text = f"Title: {project['title']}\nUUID: {project['uuid']}"

    area_title = _lookup_title(project.get('area'))
    if area_title:
        project_text += f"\nArea: {area_title}"

    if project.get('notes'):
        project_text += f"\nNotes: {project['notes']}"

    if project.get('tags'):
        project_text += f"\nTags: {', '.join(project['tags'])}"

    project_text = _append_timestamps(project_text, project)

    headings = things.tasks(type='heading', project=project['uuid'])
    if headings:
        project_text += "\n\nHeadings:"
        for heading in headings:
            project_text += f"\n- {heading['title']}"

    if include_items:
        todos = things.todos(project=project['uuid'])
        if todos:
            project_text += "\n\nTasks:"
            for todo in todos:
                project_text += f"\n- {todo['title']}"

    return project_text


def format_area(area: dict, include_items: bool = False) -> str:
    """Helper function to format a single area."""
    area_text = f"Title: {area['title']}\nUUID: {area['uuid']}"

    if area.get('notes'):
        area_text += f"\nNotes: {area['notes']}"

    if area.get('tags'):
        area_text += f"\nTags: {', '.join(area['tags'])}"

    area_text = _append_timestamps(area_text, area)

    if include_items:
        projects = things.projects(area=area['uuid'])
        if projects:
            area_text += "\n\nProjects:"
            for project in projects:
                area_text += f"\n- {project['title']}"

        todos = things.todos(area=area['uuid'])
        if todos:
            area_text += "\n\nTasks:"
            for todo in todos:
                area_text += f"\n- {todo['title']}"

    return area_text


def format_tag(tag: dict, include_items: bool = False) -> str:
    """Helper function to format a single tag."""
    tag_text = f"Title: {tag['title']}\nUUID: {tag['uuid']}"

    if tag.get('shortcut'):
        tag_text += f"\nShortcut: {tag['shortcut']}"

    if include_items:
        todos = things.todos(tag=tag['title'])
        if todos:
            tag_text += "\n\nTagged Items:"
            for todo in todos:
                tag_text += f"\n- {todo['title']}"

    return tag_text


def format_heading(heading: dict, include_items: bool = False) -> str:
    """Helper function to format a single heading."""
    heading_text = f"Title: {heading['title']}\nUUID: {heading['uuid']}"
    heading_text += "\nType: heading"

    if heading.get('project'):
        project_title = heading.get('project_title') or _lookup_title(heading.get('project'))
        if project_title:
            heading_text += f"\nProject: {project_title}"

    heading_text = _append_timestamps(heading_text, heading)

    if heading.get('notes'):
        heading_text += f"\nNotes: {heading['notes']}"

    if include_items:
        todos = things.todos(heading=heading['uuid'])
        if todos:
            heading_text += "\n\nTasks under heading:"
            for todo in todos:
                heading_text += f"\n- {todo['title']}"

    return heading_text

import json
import urllib.parse
from unittest.mock import call
from datetime import datetime, timedelta
import pytest
from tests._helpers import tool_text
from things_mcp.server import (
    get_todos, get_today, get_inbox, search_todos, search_advanced,
    get_logbook, _parse_logbook_period, _today_fallback, get_tag_usage, get_recent,
    bulk_update_todos, update_todo, update_project, get_anytime,
    add_todo, add_project, update_area, get_projects, get_areas, get_tags,
)
from things_mcp.url_scheme import AUTH_TOKEN_UNAVAILABLE


@pytest.fixture
def typed_items(mocker):
    """things.get for the update tools' type check: IDs starting with 'p' are projects, others to-dos."""
    return mocker.patch(
        'things.get',
        side_effect=lambda uid: {'uuid': uid, 'type': 'project' if uid.startswith('p') else 'to-do'},
    )


@pytest.mark.asyncio
async def test_get_todos_includes_checklist(mocker, mock_todo):
    mock_things_todos = mocker.patch('things.todos')
    mock_things_todos.return_value = [mock_todo]

    result = await get_todos(include_items=True)

    # get_todos now returns a ToolResult: human-readable text in channel 1...
    text = result.content[0].text
    assert "Checklist:" in text
    assert "First item" in text
    mock_things_todos.assert_called_once_with(project=None, start=None, include_items=True)


@pytest.mark.asyncio
async def test_get_todos_returns_structured_content(mocker, mock_todo):
    """get_todos also exposes structured JSON (channel 2) for programmatic clients."""
    mocker.patch('things.todos', return_value=[mock_todo])

    result = await get_todos(include_items=True)

    sc = result.structured_content
    assert sc["count"] == 1
    assert sc["total"] == 1
    assert sc["items"][0]["uuid"] == mock_todo["uuid"]
    # raw things.py dicts (which can contain date objects) are JSON-safe
    import json as _json
    _json.dumps(sc)  # must not raise


@pytest.mark.asyncio
async def test_structured_content_coerces_dates_to_strings(mocker):
    """things.py returns datetime.date objects; structured_content must carry them as ISO strings."""
    from datetime import date
    mocker.patch('things.todos', return_value=[
        {'uuid': 'd1', 'title': 'Dated', 'type': 'to-do', 'status': 'incomplete',
         'start_date': date(2030, 1, 15), 'stop_date': datetime(2030, 1, 16, 9, 30)},
    ])

    result = await get_todos()

    item = result.structured_content["items"][0]
    assert item["start_date"] == "2030-01-15"
    assert item["stop_date"] == "2030-01-16 09:30:00"
    json.dumps(result.structured_content)


@pytest.mark.asyncio
async def test_page_formatting_looks_up_shared_parents_once(mocker):
    """Todos sharing a project and area trigger one things.get per uuid within a tool call."""
    mocker.patch('things.todos', return_value=[
        {'uuid': f't{i}', 'title': f'T{i}', 'type': 'to-do', 'status': 'incomplete',
         'project': 'p1', 'area': 'a1'} for i in range(3)
    ])
    mock_get = mocker.patch('things.get', side_effect=lambda uuid, *a, **kw: {'uuid': uuid, 'title': uuid.upper()})

    text = tool_text(await get_todos())

    assert text.count("Project: P1") == 3
    assert text.count("Area: A1") == 3
    assert sorted(c.args[0] for c in mock_get.call_args_list) == ['a1', 'p1']


@pytest.mark.asyncio
async def test_lookup_cache_does_not_persist_between_calls(mocker):
    """A second tool call re-reads items, so edits made in Things between calls show up."""
    mocker.patch('things.todos', return_value=[
        {'uuid': 't1', 'title': 'T1', 'type': 'to-do', 'status': 'incomplete', 'project': 'p1'},
    ])
    mock_get = mocker.patch('things.get', side_effect=[{'title': 'Old name'}, {'title': 'New name'}])

    first = tool_text(await get_todos())
    second = tool_text(await get_todos())

    assert "Project: Old name" in first
    assert "Project: New name" in second
    assert mock_get.call_count == 2


@pytest.mark.asyncio
async def test_structured_content_drops_nested_children_listed_at_top_level(mocker):
    """Issue #61: a project's children appear once, at the top level, not again under items."""
    child_a = {'uuid': 'c1', 'title': 'Child A', 'type': 'to-do', 'status': 'incomplete', 'project': 'p1'}
    child_b = {'uuid': 'c2', 'title': 'Child B', 'type': 'to-do', 'status': 'incomplete', 'project': 'p1'}
    hidden = {'uuid': 'c3', 'title': 'Not in this list', 'type': 'to-do', 'status': 'incomplete', 'project': 'p1'}
    project = {'uuid': 'p1', 'title': 'Proj', 'type': 'project', 'status': 'incomplete',
               'items': [dict(child_a), dict(child_b), dict(hidden)]}
    mocker.patch('things.anytime', return_value=[project, child_a, child_b])
    mocker.patch('things.projects', return_value=[])

    result = await get_anytime()

    items = result.structured_content["items"]
    assert [i["uuid"] for i in items] == ['p1', 'c1', 'c2']
    assert [c["uuid"] for c in items[0]["items"]] == ['c3']
    assert result.structured_content["total"] == 3
    # things.py's own dicts are not modified
    assert len(project['items']) == 3


@pytest.mark.asyncio
async def test_get_todos_structured_reflects_pagination(mocker):
    """structured_content paginates in lockstep with the text and reports totals."""
    mocker.patch('things.todos', return_value=[
        {'uuid': str(i), 'title': f'T{i}', 'type': 'to-do', 'status': 'open'} for i in range(5)
    ])

    result = await get_todos(limit=2, offset=1)

    sc = result.structured_content
    assert sc["total"] == 5
    assert sc["count"] == 2
    assert [it["uuid"] for it in sc["items"]] == ["1", "2"]
    assert "Showing 2-3 of 5 items" in result.content[0].text


@pytest.mark.asyncio
async def test_get_todos_invalid_project_uuid_structured_error(mocker):
    mocker.patch('things.get', return_value=None)
    result = await get_todos(project_uuid="bad")
    assert "Invalid project UUID" in result.content[0].text
    assert "error" in result.structured_content


@pytest.mark.asyncio
async def test_get_today_includes_checklist(mocker, mock_todo):
    mock_today = mocker.patch('things.today')
    mock_today.return_value = [mock_todo]

    result = tool_text(await get_today())

    assert "Checklist:" in result
    assert "First item" in result
    mock_today.assert_called_once_with(include_items=True)


@pytest.mark.asyncio
async def test_get_today_recovers_from_things_py_sort_typeerror(mocker, mock_todo):
    """Regression for #43: when things.today() crashes on the upstream
    None-vs-str sort, get_today should fall back to a local safe aggregation."""
    mocker.patch(
        'things.today',
        side_effect=TypeError("'<' not supported between instances of 'NoneType' and 'str'"),
    )
    mock_tasks = mocker.patch('things.tasks')
    # First call (regular_today_tasks) has a dated task; second (unconfirmed_scheduled)
    # is empty; third (unconfirmed_overdue) yields a deadline-only task with start_date=None.
    overdue = {
        'uuid': 'overdue-uuid',
        'title': 'Overdue with no start_date',
        'type': 'to-do',
        'status': 'open',
        'today_index': 0,
        'start_date': None,
        'deadline': '2026-06-04',
    }
    mock_tasks.side_effect = [[mock_todo], [], [overdue]]

    result = tool_text(await get_today())

    assert "Test Todo" in result
    assert "Overdue with no start_date" in result


def test_today_fallback_sort_handles_none_start_date(mocker):
    """The fallback must not raise TypeError when start_date is None."""
    dated = {'uuid': 'a', 'title': 'A', 'today_index': 1, 'start_date': '2026-06-04'}
    undated = {'uuid': 'b', 'title': 'B', 'today_index': 0, 'start_date': None}
    mock_tasks = mocker.patch('things.tasks')
    mock_tasks.side_effect = [[dated], [], [undated]]

    result = _today_fallback()

    # Undated row sorts after the dated one because we push None to the end.
    assert [r['uuid'] for r in result] == ['b', 'a']


@pytest.mark.asyncio
async def test_search_todos_includes_checklist(mocker, mock_todo):
    mock_search = mocker.patch('things.search')
    mock_search.return_value = [mock_todo]

    result = tool_text(await search_todos("Test"))

    assert "Checklist:" in result
    assert "First item" in result
    mock_search.assert_called_once_with("Test", include_items=True)


@pytest.mark.asyncio
async def test_search_advanced_with_type_project(mocker, mock_project):
    """Test search_advanced with type='project' uses things.tasks()."""
    mock_things_tasks = mocker.patch('things.tasks')
    mock_things_tasks.return_value = [mock_project]

    result = tool_text(await search_advanced(type="project"))

    # Should call things.tasks() with type parameter, not things.todos()
    mock_things_tasks.assert_called_once_with(
        type="project", include_items=True
    )
    assert "Test Project" in result


@pytest.mark.asyncio
async def test_search_advanced_without_type(mocker, mock_todo):
    """Test search_advanced without type still uses things.todos()."""
    mock_things_todos = mocker.patch('things.todos')
    mock_things_todos.return_value = [mock_todo]

    result = tool_text(await search_advanced(status="incomplete"))

    # Should call things.todos() when no type specified
    mock_things_todos.assert_called_once_with(
        include_items=True, status="incomplete"
    )
    assert "Test Todo" in result


# --- get_logbook (#46): filter by stop_date, not creation date ----------------

def _completed(uuid, title, stop_date):
    return {
        'uuid': uuid,
        'title': title,
        'type': 'to-do',
        'status': 'completed',
        'stop_date': stop_date,
    }


def _canceled(uuid, title, stop_date):
    return {
        'uuid': uuid,
        'title': title,
        'type': 'to-do',
        'status': 'canceled',
        'stop_date': stop_date,
    }


def _mock_logbook_tasks(mocker, completed=(), canceled=()):
    """Wire up things.tasks to answer per-status queries like the real API.

    get_logbook queries status='completed' and status='canceled' separately,
    so a plain return_value would hand the same list to both queries.
    """
    by_status = {'completed': list(completed), 'canceled': list(canceled)}
    return mocker.patch(
        'things.tasks',
        side_effect=lambda status=None, **kw: list(by_status.get(status, [])),
    )


def test_parse_logbook_period_accepts_dwmy():
    assert _parse_logbook_period('7d') == timedelta(days=7)
    assert _parse_logbook_period('2w') == timedelta(days=14)
    assert _parse_logbook_period('3m') == timedelta(days=90)
    assert _parse_logbook_period('1y') == timedelta(days=365)


def test_parse_logbook_period_rejects_garbage():
    assert _parse_logbook_period('') is None
    assert _parse_logbook_period('week') is None
    assert _parse_logbook_period('7') is None
    assert _parse_logbook_period('-3d') is None


@pytest.mark.asyncio
async def test_get_logbook_includes_tasks_completed_in_window_even_if_created_earlier(mocker):
    """Regression for #46: tasks created long ago but completed recently must appear."""
    today = datetime.now().date().isoformat()
    long_ago_completed_recently = _completed('a', 'Old task done today', today)
    _mock_logbook_tasks(mocker, completed=[long_ago_completed_recently])

    result = tool_text(await get_logbook(period='7d'))

    assert 'Old task done today' in result


@pytest.mark.asyncio
async def test_get_logbook_excludes_tasks_completed_before_window(mocker):
    long_ago = (datetime.now() - timedelta(days=60)).date().isoformat()
    today = datetime.now().date().isoformat()
    _mock_logbook_tasks(mocker, completed=[
        _completed('a', 'Within window', today),
        _completed('b', 'Outside window', long_ago),
    ])

    result = tool_text(await get_logbook(period='7d'))

    assert 'Within window' in result
    assert 'Outside window' not in result


@pytest.mark.asyncio
async def test_get_logbook_sorts_newest_completion_first(mocker):
    today = datetime.now().date().isoformat()
    yesterday = (datetime.now() - timedelta(days=1)).date().isoformat()
    two_days_ago = (datetime.now() - timedelta(days=2)).date().isoformat()
    _mock_logbook_tasks(mocker, completed=[
        _completed('a', 'Two days ago', two_days_ago),
        _completed('b', 'Today', today),
        _completed('c', 'Yesterday', yesterday),
    ])

    result = tool_text(await get_logbook(period='7d'))

    assert result.index('Today') < result.index('Yesterday') < result.index('Two days ago')


@pytest.mark.asyncio
async def test_get_logbook_respects_limit(mocker):
    today = datetime.now().date().isoformat()
    _mock_logbook_tasks(mocker, completed=[
        _completed(f'u{i}', f'Task {i}', today) for i in range(10)
    ])

    result = tool_text(await get_logbook(period='7d', limit=3))

    assert sum(1 for line in result.split('\n') if line.startswith('Title:')) == 3


@pytest.mark.asyncio
async def test_get_logbook_invalid_period(mocker):
    mocker.patch('things.tasks', return_value=[])

    result = tool_text(await get_logbook(period='lol'))

    assert 'Invalid period' in result


@pytest.mark.asyncio
async def test_get_logbook_queries_completed_and_canceled(mocker):
    """The Logbook holds both statuses, so both must be fetched."""
    mock_tasks = _mock_logbook_tasks(mocker)

    await get_logbook(period='7d')

    statuses = [call.kwargs.get('status') for call in mock_tasks.call_args_list]
    assert statuses == ['completed', 'canceled']
    assert all(call.kwargs.get('include_items') for call in mock_tasks.call_args_list)


@pytest.mark.asyncio
async def test_get_logbook_includes_canceled_items(mocker):
    """Canceled items appear in the Things Logbook and must appear here too."""
    today = datetime.now().date().isoformat()
    _mock_logbook_tasks(mocker, canceled=[_canceled('a', 'Dropped task', today)])

    result = tool_text(await get_logbook(period='7d'))

    assert 'Dropped task' in result
    assert 'Status: canceled' in result


@pytest.mark.asyncio
async def test_get_logbook_merges_statuses_sorted_by_stop_date(mocker):
    today = datetime.now().date().isoformat()
    yesterday = (datetime.now() - timedelta(days=1)).date().isoformat()
    two_days_ago = (datetime.now() - timedelta(days=2)).date().isoformat()
    _mock_logbook_tasks(
        mocker,
        completed=[
            _completed('a', 'Done two days ago', two_days_ago),
            _completed('b', 'Done today', today),
        ],
        canceled=[_canceled('c', 'Dropped yesterday', yesterday)],
    )

    result = tool_text(await get_logbook(period='7d'))

    assert result.index('Done today') < result.index('Dropped yesterday') < result.index('Done two days ago')


@pytest.mark.asyncio
async def test_get_logbook_period_filter_applies_to_canceled_items(mocker):
    long_ago = (datetime.now() - timedelta(days=60)).date().isoformat()
    today = datetime.now().date().isoformat()
    _mock_logbook_tasks(mocker, canceled=[
        _canceled('a', 'Dropped recently', today),
        _canceled('b', 'Dropped long ago', long_ago),
    ])

    result = tool_text(await get_logbook(period='7d'))

    assert 'Dropped recently' in result
    assert 'Dropped long ago' not in result


# --- get_tag_usage (#14) ------------------------------------------------------

def _set_tag_data(mocker, *, tags, open_counts, all_counts):
    """Wire up things.tags / things.tasks for tag-usage tests.

    open_counts and all_counts are dicts keyed by tag title. Each tag gets
    open_counts[tag] open to-dos plus enough completed items to reach
    all_counts[tag], returned from the single things.tasks(status=None) fetch.
    """
    mocker.patch('things.tags', return_value=[{'title': t, 'uuid': f'u-{t}'} for t in tags])
    items = []
    for t in tags:
        n_open = open_counts.get(t, 0)
        items += [{'type': 'to-do', 'status': 'incomplete', 'tags': [t]}] * n_open
        items += [{'type': 'to-do', 'status': 'completed', 'tags': [t]}] * (all_counts.get(t, 0) - n_open)
    mocker.patch('things.tasks', return_value=items)


@pytest.mark.asyncio
async def test_get_tag_usage_sorts_by_total_desc(mocker):
    _set_tag_data(
        mocker,
        tags=['work', 'home', 'shopping'],
        open_counts={'work': 5, 'home': 2, 'shopping': 0},
        all_counts={'work': 30, 'home': 10, 'shopping': 0},
    )

    result = await get_tag_usage()

    lines = result.split('\n')
    assert lines[0].startswith('work:')
    assert lines[1].startswith('home:')
    assert lines[2].startswith('shopping:')
    assert '5 open, 30 total' in lines[0]


@pytest.mark.asyncio
async def test_get_tag_usage_only_unused(mocker):
    _set_tag_data(
        mocker,
        tags=['work', 'old-tag-1', 'old-tag-2'],
        open_counts={'work': 5, 'old-tag-1': 0, 'old-tag-2': 0},
        all_counts={'work': 30, 'old-tag-1': 0, 'old-tag-2': 0},
    )

    result = await get_tag_usage(only_unused=True)

    assert 'old-tag-1' in result
    assert 'old-tag-2' in result
    assert 'work' not in result


@pytest.mark.asyncio
async def test_get_tag_usage_empty(mocker):
    mocker.patch('things.tags', return_value=[])
    result = await get_tag_usage()
    assert result == 'No tags found'


# --- bulk_update_todos (#22) --------------------------------------------------

def _captured_json_payload(mock_execute_url):
    """Pull the json payload out of the URL handed to execute_url."""
    url = mock_execute_url.call_args[0][0]
    qs = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
    return json.loads(qs['data'][0])


@pytest.mark.asyncio
async def test_bulk_update_todos_empty_ids(mocker):
    mocker.patch('things_mcp.server.url_scheme.execute_url')
    result = await bulk_update_todos(ids=[], list="Shopping")
    assert "No items to update" in result


@pytest.mark.asyncio
async def test_bulk_update_todos_no_changes(mocker):
    mocker.patch('things.token', return_value='tok')
    mocker.patch('things_mcp.server.url_scheme.execute_url')
    result = await bulk_update_todos(ids=["u1"])
    assert "No changes specified" in result


@pytest.mark.asyncio
async def test_bulk_update_todos_missing_token(mocker, typed_items):
    mocker.patch('things.token', return_value=None)
    mock_execute = mocker.patch('things_mcp.server.url_scheme.execute_url')
    result = await bulk_update_todos(ids=["u1"], list="Shopping")
    assert result == AUTH_TOKEN_UNAVAILABLE
    mock_execute.assert_not_called()


# --- auth token missing on single updates -------------------------------------

@pytest.mark.asyncio
@pytest.mark.parametrize("token_patch", [
    {"return_value": None},
    {"return_value": ""},
    {"side_effect": IndexError("no settings row")},
], ids=["none", "empty", "raises"])
@pytest.mark.parametrize("tool, kwargs", [
    (update_todo, {"id": "u1", "title": "New"}),
    (update_project, {"id": "p1", "title": "New"}),
    (bulk_update_todos, {"ids": ["u1"], "list": "Shopping"}),
], ids=["update_todo", "update_project", "bulk_update_todos"])
async def test_update_tools_stop_without_auth_token(mocker, typed_items, tool, kwargs, token_patch):
    """Without a token Things ignores the update, so the tool must not send it or claim success."""
    mocker.patch('things.token', **token_patch)
    mock_execute = mocker.patch('things_mcp.server.url_scheme.execute_url')

    result = await tool(**kwargs)

    assert result == AUTH_TOKEN_UNAVAILABLE
    mock_execute.assert_not_called()


@pytest.mark.asyncio
async def test_update_todo_sends_token_when_present(mocker, typed_items):
    mocker.patch('things.token', return_value='tok')
    mock_execute = mocker.patch('things_mcp.server.url_scheme.execute_url')

    result = await update_todo(id="u1", title="New")

    assert result == "Updated todo with ID: u1"
    assert "auth-token=tok" in mock_execute.call_args[0][0]


@pytest.mark.asyncio
async def test_bulk_update_todos_moves_many_in_one_call(mocker, typed_items):
    mocker.patch('things.token', return_value='tok')
    mock_exec = mocker.patch('things_mcp.server.url_scheme.execute_url')

    result = await bulk_update_todos(
        ids=["u1", "u2", "u3"], list_id="shopping-uuid"
    )

    # Exactly one URL invocation, not N
    assert mock_exec.call_count == 1
    assert "3 todos" in result
    payload = _captured_json_payload(mock_exec)
    assert len(payload) == 3
    assert all(p["operation"] == "update" for p in payload)
    assert [p["id"] for p in payload] == ["u1", "u2", "u3"]
    assert all(p["attributes"] == {"list-id": "shopping-uuid"} for p in payload)


@pytest.mark.asyncio
async def test_bulk_update_todos_list_id_overrides_list_title(mocker, typed_items):
    mocker.patch('things.token', return_value='tok')
    mock_exec = mocker.patch('things_mcp.server.url_scheme.execute_url')

    await bulk_update_todos(ids=["u1"], list="By Title", list_id="by-uuid")

    payload = _captured_json_payload(mock_exec)
    assert payload[0]["attributes"] == {"list-id": "by-uuid"}
    assert "list" not in payload[0]["attributes"]


@pytest.mark.asyncio
async def test_bulk_update_todos_complete_and_tag(mocker, typed_items):
    mocker.patch('things.tags', return_value=[{'title': 'reviewed'}])
    mocker.patch('things.token', return_value='tok')
    mock_exec = mocker.patch('things_mcp.server.url_scheme.execute_url')

    await bulk_update_todos(
        ids=["u1", "u2"], completed=True, add_tags=["reviewed"]
    )

    payload = _captured_json_payload(mock_exec)
    for p in payload:
        assert p["attributes"]["completed"] is True
        assert p["attributes"]["add-tags"] == ["reviewed"]


# --- pagination: limit / offset across read tools (#41) -----------------------

def _ptodo(uuid, title):
    return {'uuid': uuid, 'title': title, 'type': 'to-do', 'status': 'open'}


@pytest.mark.asyncio
async def test_pagination_no_params_preserves_legacy_output(mocker):
    """No limit/offset → no 'Showing' header, byte-identical to old behavior."""
    mocker.patch('things.inbox', return_value=[_ptodo('a', 'Alpha'), _ptodo('b', 'Beta')])
    result = tool_text(await get_inbox())
    assert 'Showing' not in result
    assert 'Alpha' in result and 'Beta' in result


@pytest.mark.asyncio
async def test_pagination_limit_truncates_with_header(mocker):
    mocker.patch('things.inbox', return_value=[_ptodo(str(i), f'T{i}') for i in range(5)])
    result = tool_text(await get_inbox(limit=2))
    assert 'Showing 1-2 of 5 items' in result
    assert 'T0' in result and 'T1' in result and 'T2' not in result


@pytest.mark.asyncio
async def test_pagination_offset_skips(mocker):
    mocker.patch('things.inbox', return_value=[_ptodo(str(i), f'T{i}') for i in range(5)])
    result = tool_text(await get_inbox(limit=2, offset=2))
    assert 'Showing 3-4 of 5 items' in result
    assert 'T2' in result and 'T3' in result
    assert 'T0' not in result and 'T4' not in result


@pytest.mark.asyncio
async def test_pagination_offset_past_end_is_distinct_from_empty(mocker):
    mocker.patch('things.inbox', return_value=[_ptodo('a', 'Alpha')])
    result = tool_text(await get_inbox(offset=5))
    assert 'offset 5 is past the end' in result


@pytest.mark.asyncio
async def test_pagination_rejects_nonpositive_limit_before_fetch(mocker):
    inbox = mocker.patch('things.inbox')
    result = tool_text(await get_inbox(limit=0))
    assert 'limit must be' in result
    inbox.assert_not_called()


@pytest.mark.asyncio
async def test_pagination_rejects_negative_offset_before_fetch(mocker):
    inbox = mocker.patch('things.inbox')
    result = tool_text(await get_inbox(offset=-1))
    assert 'offset must be' in result
    inbox.assert_not_called()


@pytest.mark.asyncio
async def test_pagination_applies_after_someday_filtering(mocker):
    """get_today filters Someday-project tasks BEFORE paginating, so the
    total in the header reflects the filtered count."""
    mocker.patch('things.today', return_value=[_ptodo(str(i), f'T{i}') for i in range(4)])
    mocker.patch(
        'things_mcp.server.filter_someday_project_tasks',
        side_effect=lambda todos: [t for t in todos if t['title'] != 'T0'],
    )
    result = tool_text(await get_today(limit=2))
    assert 'Showing 1-2 of 3 items' in result
    assert 'T1' in result and 'T2' in result and 'T0' not in result


@pytest.mark.asyncio
async def test_get_logbook_supports_offset(mocker):
    today = datetime.now().date().isoformat()
    _mock_logbook_tasks(
        mocker,
        completed=[_completed(f'u{i}', f'L{i}', today) for i in range(4)],
        canceled=[_canceled('u4', 'L4', today)],
    )
    result = tool_text(await get_logbook(period='7d', limit=2, offset=2))
    assert 'Showing 3-4 of 5 items' in result


# --- project-scoped logbook / search_advanced filters (#58) -------------------

@pytest.mark.asyncio
async def test_get_logbook_passes_project_uuid_to_things_tasks(mocker):
    """project_uuid narrows the completed-task scan at the things-py layer."""
    today = datetime.now().date().isoformat()
    mock_tasks = mocker.patch('things.tasks', return_value=[
        _completed('a', 'Kitchen reno task', today),
    ])

    result = tool_text(await get_logbook(period='7d', project_uuid='project-uuid'))

    since = f">={(datetime.now() - timedelta(days=7)).date().isoformat()}"
    assert mock_tasks.call_args_list == [
        call(status='completed', include_items=True, project='project-uuid', stop_date=since),
        call(status='canceled', include_items=True, project='project-uuid', stop_date=since),
    ]
    assert 'Kitchen reno task' in result


@pytest.mark.asyncio
async def test_get_logbook_without_project_uuid_scans_all_projects(mocker):
    """Default (project_uuid=None) preserves the unfiltered full-logbook scan."""
    today = datetime.now().date().isoformat()
    mock_tasks = mocker.patch('things.tasks', return_value=[
        _completed('a', 'Any task', today),
    ])

    result = tool_text(await get_logbook(period='7d'))

    since = f">={(datetime.now() - timedelta(days=7)).date().isoformat()}"
    assert mock_tasks.call_args_list == [
        call(status='completed', include_items=True, project=None, stop_date=since),
        call(status='canceled', include_items=True, project=None, stop_date=since),
    ]
    assert 'Any task' in result


@pytest.mark.asyncio
async def test_search_advanced_forwards_project(mocker, mock_todo):
    mock_things_todos = mocker.patch('things.todos', return_value=[mock_todo])

    result = tool_text(await search_advanced(status='completed', project='project-uuid'))

    mock_things_todos.assert_called_once_with(
        include_items=True, status='completed', project='project-uuid'
    )
    assert 'Test Todo' in result


@pytest.mark.asyncio
async def test_search_advanced_forwards_stop_date(mocker, mock_todo):
    mock_things_todos = mocker.patch('things.todos', return_value=[mock_todo])

    result = tool_text(await search_advanced(status='completed', stop_date='>2024-01-01'))

    mock_things_todos.assert_called_once_with(
        include_items=True, status='completed', stop_date='>2024-01-01'
    )
    assert 'Test Todo' in result


@pytest.mark.asyncio
async def test_search_advanced_forwards_project_and_stop_date_with_type(mocker, mock_todo):
    """project/stop_date reach things.tasks() on the type= code path too."""
    mock_things_tasks = mocker.patch('things.tasks', return_value=[mock_todo])

    result = tool_text(await search_advanced(
        type='to-do', status='completed',
        project='project-uuid', stop_date='2024-01-15',
    ))

    mock_things_tasks.assert_called_once_with(
        type='to-do', include_items=True, status='completed',
        project='project-uuid', stop_date='2024-01-15'
    )
    assert 'Test Todo' in result


def _created(uuid, title, created):
    return {
        'uuid': uuid,
        'title': title,
        'type': 'to-do',
        'status': 'incomplete',
        'created': created,
    }


@pytest.mark.asyncio
async def test_get_recent_uses_rolling_window_in_local_time(mocker):
    """'1d' means the last 24 hours, regardless of the machine's UTC offset.

    things.last() compares local creation times against UTC 'now', so the
    server over-fetches by a day and filters on 'created' itself.
    """
    now = datetime.now()
    fmt = '%Y-%m-%d %H:%M:%S'
    mock_last = mocker.patch('things.last', return_value=[
        _created('a', 'Created 1h ago', (now - timedelta(hours=1)).strftime(fmt)),
        _created('b', 'Created 18h ago', (now - timedelta(hours=18)).strftime(fmt)),
        _created('c', 'Created 30h ago', (now - timedelta(hours=30)).strftime(fmt)),
    ])

    result = await get_recent(period='1d')
    text = tool_text(result)

    mock_last.assert_called_once_with('2d', include_items=True)
    assert 'Created 1h ago' in text
    assert 'Created 18h ago' in text
    assert 'Created 30h ago' not in text
    assert result.structured_content['total'] == 2


@pytest.mark.asyncio
async def test_get_recent_accepts_months(mocker):
    """'2m' is advertised in the docstring; things.last() itself rejects it."""
    mock_last = mocker.patch('things.last', return_value=[])

    await get_recent(period='2m')

    mock_last.assert_called_once_with('61d', include_items=True)


@pytest.mark.asyncio
async def test_get_recent_rejects_invalid_period(mocker):
    mock_last = mocker.patch('things.last')

    result = tool_text(await get_recent(period='soon'))

    assert 'Invalid period' in result
    mock_last.assert_not_called()


# --- update tools check the item type (issue #55) -----------------------------

@pytest.mark.asyncio
@pytest.mark.parametrize("tool, kwargs, item_type, expected", [
    (update_todo, {"id": "x1", "notes": "n"}, "project", "ID x1 is a project, not a to-do. Use update_project to edit it."),
    (update_todo, {"id": "x1", "notes": "n"}, "heading", "ID x1 is a heading, not a to-do. Things' URL scheme can't update a heading."),
    (update_project, {"id": "x1", "notes": "n"}, "to-do", "ID x1 is a to-do, not a project. Use update_todo to edit it."),
    (update_project, {"id": "x1", "notes": "n"}, "area", "ID x1 is an area, not a project. Use update_area to edit it."),
], ids=["todo-got-project", "todo-got-heading", "project-got-todo", "project-got-area"])
async def test_update_tools_refuse_the_wrong_item_type(mocker, tool, kwargs, item_type, expected):
    """Things ignores an update whose ID is another kind of item, so the tool must say so instead of 'Updated'."""
    mocker.patch('things.get', return_value={'uuid': 'x1', 'type': item_type})
    mocker.patch('things.token', return_value='tok')
    mock_execute = mocker.patch('things_mcp.server.url_scheme.execute_url')

    assert await tool(**kwargs) == expected
    mock_execute.assert_not_called()


@pytest.mark.asyncio
async def test_update_todo_reports_unknown_id(mocker):
    mocker.patch('things.get', return_value=None)
    mock_execute = mocker.patch('things_mcp.server.url_scheme.execute_url')

    assert await update_todo(id="gone", title="t") == "No item with ID gone found in Things."
    mock_execute.assert_not_called()


@pytest.mark.asyncio
async def test_update_todo_goes_ahead_when_type_cannot_be_read(mocker):
    """An unreadable database skips the check rather than blocking the update."""
    mocker.patch('things.get', side_effect=OSError("unable to open database file"))
    mocker.patch('things.token', return_value='tok')
    mock_execute = mocker.patch('things_mcp.server.url_scheme.execute_url')

    assert await update_todo(id="u1", title="t") == "Updated todo with ID: u1"
    mock_execute.assert_called_once()


@pytest.mark.asyncio
async def test_bulk_update_todos_sends_nothing_if_any_id_is_wrong(mocker):
    mocker.patch('things.get', side_effect=lambda uid: {'uuid': uid, 'type': 'project' if uid == 'p9' else 'to-do'})
    mocker.patch('things.token', return_value='tok')
    mock_execute = mocker.patch('things_mcp.server.url_scheme.execute_url')

    result = await bulk_update_todos(ids=["u1", "p9"], list="Shopping")

    assert result == "Nothing was updated.\nID p9 is a project, not a to-do. Use update_project to edit it."
    mock_execute.assert_not_called()


@pytest.mark.asyncio
async def test_update_project_moves_to_area(mocker, typed_items):
    mocker.patch('things.token', return_value='tok')
    mock_execute = mocker.patch('things_mcp.server.url_scheme.execute_url')

    await update_project(id="p1", area="Work", area_id="area-uuid")

    query = urllib.parse.parse_qs(urllib.parse.urlparse(mock_execute.call_args[0][0]).query)
    assert query["area-id"] == ["area-uuid"]
    assert query["area"] == ["Work"]


# --- tags that don't exist in Things are reported -----------------------------

@pytest.mark.asyncio
@pytest.mark.parametrize("tool, kwargs", [
    (add_todo, {"title": "t", "tags": ["Work", "nope"]}),
    (add_project, {"title": "t", "tags": ["Work", "nope"]}),
    (update_todo, {"id": "u1", "tags": ["Work"], "add_tags": ["nope"]}),
    (update_project, {"id": "p1", "tags": ["Work", "nope"]}),
    (bulk_update_todos, {"ids": ["u1"], "add_tags": ["Work", "nope"]}),
    (update_area, {"id": "a1", "tags": ["Work", "nope"]}),
], ids=lambda v: getattr(v, "__name__", ""))
async def test_write_tools_name_tags_things_will_skip(mocker, typed_items, tool, kwargs):
    """The write still goes ahead, but the reply names the tags Things drops silently."""
    mocker.patch('things.tags', return_value=[{'title': 'work'}])
    mocker.patch('things.token', return_value='tok')
    execute = mocker.patch('things_mcp.server.url_scheme.execute_url')
    area = mocker.patch('things_mcp.server.url_scheme.update_area')

    result = await tool(**kwargs)

    assert result.endswith("Tags not applied because they don't exist in Things: nope. Create them in Things first.")
    assert execute.call_count + area.call_count == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("tags_patch", [
    {"return_value": [{'title': 'work'}]},
    {"side_effect": OSError("unable to open database file")},
], ids=["all-exist", "unreadable"])
async def test_no_tag_note_when_tags_exist_or_cannot_be_read(mocker, tags_patch):
    mocker.patch('things.tags', **tags_patch)
    mocker.patch('things_mcp.server.url_scheme.execute_url')

    assert await add_todo(title="t", tags=["Work"]) == "Created new todo: t"


# --- include_items reaches the structured output ------------------------------

INCLUDE_ITEMS_TOOLS = [(get_projects, 'things.projects'), (get_areas, 'things.areas'), (get_tags, 'things.tags')]


def _mock_parent(mocker, source):
    """Stub one things.py list call; like things.py, it adds `items` only when asked."""
    def fetch(include_items=False, area=None):
        if area:  # format_area looking up the area's projects for the text
            return []
        parent = {'uuid': 'parent', 'title': 'Parent'}
        if include_items:
            parent['items'] = [{'uuid': 'child', 'title': 'Child', 'type': 'to-do'}]
        return [parent]
    for name in ('things.projects', 'things.todos', 'things.tasks'):
        mocker.patch(name, return_value=[])
    mocker.patch(source, side_effect=fetch)


@pytest.mark.asyncio
@pytest.mark.parametrize("tool, source", INCLUDE_ITEMS_TOOLS)
async def test_include_items_is_in_structured_output(mocker, tool, source):
    _mock_parent(mocker, source)

    items = (await tool(include_items=True)).structured_content['items']

    assert [c['uuid'] for c in items[0]['items']] == ['child']


@pytest.mark.asyncio
@pytest.mark.parametrize("tool, source", INCLUDE_ITEMS_TOOLS)
async def test_items_are_left_out_by_default(mocker, tool, source):
    _mock_parent(mocker, source)

    items = (await tool()).structured_content['items']

    assert items == [{'uuid': 'parent', 'title': 'Parent'}]


@pytest.mark.asyncio
async def test_todo_under_a_heading_is_listed_once(mocker):
    """things.py returns it directly in the project's items and again under the heading."""
    todo = {'uuid': 't1', 'title': 'Under heading', 'type': 'to-do', 'heading': 'h1'}
    heading = {'uuid': 'h1', 'title': 'Heading', 'type': 'heading', 'items': [dict(todo)]}
    project = {'uuid': 'p1', 'title': 'P', 'type': 'project', 'items': [todo, heading]}
    mocker.patch('things.areas', return_value=[{'uuid': 'a1', 'title': 'A', 'items': [project]}])
    mocker.patch('things.projects', return_value=[])
    mocker.patch('things.todos', return_value=[])

    area = (await get_areas(include_items=True)).structured_content['items'][0]

    children = area['items'][0]['items']
    assert [c['uuid'] for c in children] == ['t1', 'h1']
    assert children[0]['heading'] == 'h1'
    assert children[1]['items'] == []

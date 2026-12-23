"""Operations of the Microsoft Management Activity connector (1.0.0, Office 365 Management Activity API).

Every operation takes (config, params, **kwargs) and returns a plain value that
typed/microsoft_management_activity.py validates (OPERATION_MODELS maps each
operation name to its output model). Arguments are validated before any
network call.

The audit feed works in content blobs: list the blobs of a content type for a
window (at most 24 hours, at most 7 days back), then fetch each blob's records.
Pull Audit Events does that loop for you and returns a cursor (window_end) to
resume from.
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone

from connectors.core.connector import ConnectorError, get_logger

from .api import ActivityClient, assert_manage_host

logger = get_logger('microsoft-management-activity-v2')

CONTENT_TYPE_RE = re.compile(r'^(Audit\.[A-Za-z]+|DLP\.All)$')
WINDOW = timedelta(hours=24)
RETENTION = timedelta(days=7)
WIRE_FORMAT = '%Y-%m-%dT%H:%M:%S'
DEFAULT_PULL_LIMIT = 1000
MAX_PULL_LIMIT = 10000
DEFAULT_CONTENT_LIMIT = 1000
MAX_CONTENT_LIMIT = 10000


# --- argument helpers ---------------------------------------------------------

def _text(params: dict, key: str, required: bool = False, default: str = '') -> str:
    value = params.get(key)
    if value is None or str(value).strip() == '':
        if required:
            raise ConnectorError('{0} is required'.format(key))
        return default
    return str(value).strip()


def _int(params: dict, key: str, default: int, maximum: int) -> int:
    value = params.get(key)
    if value in (None, '', 'null'):
        return default
    try:
        number = int(value)
    except (TypeError, ValueError):
        raise ConnectorError('{0} must be an integer'.format(key))
    if number < 1:
        raise ConnectorError('{0} must be at least 1'.format(key))
    return min(number, maximum)


def _content_type(params: dict) -> str:
    value = _text(params, 'content_type', required=True)
    if not CONTENT_TYPE_RE.match(value):
        raise ConnectorError('content_type must look like Audit.General or DLP.All (got {0!r})'.format(value))
    return value


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _parse_time(value: str, key: str) -> datetime:
    text = value.strip()
    if text.endswith('Z') or text.endswith('z'):
        text = text[:-1] + '+00:00'
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        raise ConnectorError('{0} must be an ISO 8601 timestamp (got {1!r})'.format(key, value))
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _time_param(params: dict, key: str, default: datetime | None = None) -> datetime | None:
    value = _text(params, key)
    if not value:
        return default
    return _parse_time(value, key)


def _wire(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).strftime(WIRE_FORMAT)


def _check_window(start: datetime, end: datetime) -> None:
    if end <= start:
        raise ConnectorError('end_time must be after start_time')
    if end - start > WINDOW:
        raise ConnectorError('A content window may span at most 24 hours')
    if _utc_now() - start > RETENTION:
        raise ConnectorError('start_time is older than the 7-day audit retention window')


def _json_arg(params: dict, key: str):
    value = params.get(key)
    if value in (None, '', 'null'):
        return None
    if isinstance(value, (dict, list)):
        return value
    try:
        return json.loads(str(value))
    except ValueError:
        raise ConnectorError('{0} must be valid JSON'.format(key))


def _client(config: dict, kwargs: dict) -> ActivityClient:
    return ActivityClient(config, kwargs.get('connector_info'))


# --- operations ---------------------------------------------------------------

def health_check(config: dict, params: dict, **kwargs) -> dict:
    """Acquire a token and read the subscription list (proves token, tenant and ActivityFeed.Read)."""
    client = _client(config, kwargs)
    subscriptions = client.list_subscriptions()
    enabled = sorted({s.get('contentType') for s in subscriptions
                      if isinstance(s, dict) and s.get('status') == 'enabled' and s.get('contentType')})
    return {
        'status': 'ok',
        'subscription_count': len(subscriptions),
        'enabled_content_types': enabled,
    }


def list_subscriptions(config: dict, params: dict, **kwargs) -> list:
    return _client(config, kwargs).list_subscriptions()


ALREADY_ENABLED = 'AF20024'


def start_subscription(config: dict, params: dict, **kwargs) -> dict:
    """Enable a content type. Already enabled is success: the current subscription is returned."""
    content_type = _content_type(params)
    client = _client(config, kwargs)
    try:
        return client.start_subscription(content_type)
    except ConnectorError as error:
        if ALREADY_ENABLED not in str(error):
            raise
    for item in client.list_subscriptions():
        if isinstance(item, dict) and item.get('contentType') == content_type:
            return item
    raise ConnectorError('{0} reports as enabled but is not listed'.format(content_type))


def stop_subscription(config: dict, params: dict, **kwargs) -> dict:
    content_type = _content_type(params)
    _client(config, kwargs).stop_subscription(content_type)
    return {'content_type': content_type, 'stopped': True}


def list_content(config: dict, params: dict, **kwargs) -> list:
    content_type = _content_type(params)
    start = _time_param(params, 'start_time')
    end = _time_param(params, 'end_time')
    if (start is None) != (end is None):
        raise ConnectorError('start_time and end_time must be given together')
    if start is not None:
        _check_window(start, end)
    limit = _int(params, 'limit', DEFAULT_CONTENT_LIMIT, MAX_CONTENT_LIMIT)
    return _client(config, kwargs).list_content(
        content_type,
        _wire(start) if start else None,
        _wire(end) if end else None,
        limit=limit)


def get_content(config: dict, params: dict, **kwargs) -> list:
    content_uri = _text(params, 'content_uri', required=True)
    assert_manage_host(content_uri, config)
    return _client(config, kwargs).fetch_blob(content_uri)


def pull_audit_events(config: dict, params: dict, **kwargs) -> dict:
    """Audit records of one content type since a time, walked in 24-hour windows.

    since is required (at most 7 days back). until defaults to now. Resume the
    next run from window_end. truncated is true when the record limit stopped
    the walk before until.
    """
    content_type = _content_type(params)
    since = _time_param(params, 'since')
    if since is None:
        raise ConnectorError('since is required')
    until = _time_param(params, 'until', default=_utc_now())
    if until <= since:
        raise ConnectorError('until must be after since')
    if _utc_now() - since > RETENTION:
        raise ConnectorError('since is older than the 7-day audit retention window')
    limit = _int(params, 'limit', DEFAULT_PULL_LIMIT, MAX_PULL_LIMIT)

    client = _client(config, kwargs)
    records: list = []
    blobs_fetched = 0
    windows = 0
    cursor = since
    while cursor < until and len(records) < limit:
        window_end = min(cursor + WINDOW, until)
        items = client.list_content(content_type, _wire(cursor), _wire(window_end))
        windows += 1
        for item in items:
            if len(records) >= limit:
                break
            records.extend(client.fetch_blob(item['contentUri']))
            blobs_fetched += 1
        cursor = window_end
    truncated = cursor < until
    return {
        'content_type': content_type,
        'records': records[:limit],
        'count': min(len(records), limit),
        'blobs_fetched': blobs_fetched,
        'windows': windows,
        'window_start': _wire(since),
        'window_end': _wire(cursor),
        'truncated': truncated,
    }


def execute_api_request(config: dict, params: dict, **kwargs) -> dict:
    """Generic pass-through to the activity feed (GET or POST, manage.office.com only)."""
    method = _text(params, 'method', default='GET').upper()
    if method not in ('GET', 'POST'):
        raise ConnectorError('method must be GET or POST')
    path = _text(params, 'path', required=True)
    query = _json_arg(params, 'query')
    if query is not None and not isinstance(query, dict):
        raise ConnectorError('query must be a JSON object')
    body = _json_arg(params, 'body')
    client = _client(config, kwargs)
    response = client.request(method, path, params=query, json_body=body)
    return {
        'status_code': response.status_code,
        'next_page_uri': response.headers.get('NextPageUri'),
        'body': client.json_or_none(response),
    }


operations = {
    'health_check': health_check,
    'list_subscriptions': list_subscriptions,
    'start_subscription': start_subscription,
    'stop_subscription': stop_subscription,
    'list_content': list_content,
    'get_content': get_content,
    'pull_audit_events': pull_audit_events,
    'execute_api_request': execute_api_request,
}

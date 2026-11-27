"""Offline tests for the Microsoft Management Activity connector.

Every request goes through FakeSession (no network). Covers host refusal,
NextPageUri paging, 401 token refresh, 429 retry, AF error mapping, argument
validation, the pull-audit window walk and the operation/info.json agreement.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from conftest import FakeResponse, FakeSession
from mgmt_activity import api, operations
from mgmt_activity.api import ActivityClient
from mgmt_activity.operations import operations as OPS

REPO = Path(__file__).resolve().parents[1]
FEED = 'https://manage.office.com/api/v1.0/tenant-test/activity/feed'


def _cfg(token_config, session):
    return token_config, session


def _run(op, cfg, session, params=None, monkeypatch=None):
    kwargs = {}
    return OPS[op](cfg, params or {}, **kwargs)


@pytest.fixture
def patched_session(monkeypatch, token_config):
    """Install a FakeSession as the default client session."""
    holder = {}

    def make(responses):
        session = FakeSession(responses)
        holder['session'] = session
        original_init = ActivityClient.__init__

        def init(self, config, connector_info=None, session=None):
            original_init(self, config, connector_info, session=holder['session'])

        monkeypatch.setattr(ActivityClient, '__init__', init)
        return session
    return make


def test_every_operation_is_listed_in_info_json():
    info = json.loads((REPO / 'info.json').read_text())
    listed = {o['operation'] for o in info['operations']}
    assert listed == set(OPS)


def test_every_operation_has_an_output_model():
    from typed.microsoft_management_activity import OPERATION_MODELS
    assert set(OPERATION_MODELS) == set(OPS)


def test_list_subscriptions_returns_the_body(token_config, patched_session):
    body = [{'contentType': 'Audit.General', 'status': 'enabled', 'webhook': None}]
    session = patched_session([FakeResponse(200, body)])
    assert OPS['list_subscriptions'](token_config, {}) == body
    call = session.calls[0]
    assert call['url'] == FEED + '/subscriptions/list'
    assert call['params'] == {'PublisherIdentifier': 'tenant-test'}
    assert call['headers']['Authorization'] == 'Bearer token-test'


def test_health_check_counts_enabled_types(token_config, patched_session):
    patched_session([FakeResponse(200, [
        {'contentType': 'Audit.General', 'status': 'enabled', 'webhook': None},
        {'contentType': 'Audit.Exchange', 'status': 'disabled', 'webhook': None},
    ])])
    out = OPS['health_check'](token_config, {})
    assert out == {'status': 'ok', 'subscription_count': 2, 'enabled_content_types': ['Audit.General']}


def test_list_content_follows_next_page_uri(token_config, patched_session):
    page2 = FEED + '/subscriptions/content?contentType=Audit.General&cursor=2'
    session = patched_session([
        FakeResponse(200, [{'contentId': 'a', 'contentUri': 'u1'}], {'NextPageUri': page2}),
        FakeResponse(200, [{'contentId': 'b', 'contentUri': 'u2'}]),
    ])
    items = OPS['list_content'](token_config, {'content_type': 'Audit.General'})
    assert [i['contentId'] for i in items] == ['a', 'b']
    assert session.calls[1]['url'] == page2
    # the paging link has no PublisherIdentifier, so the client adds it once
    assert session.calls[1]['params'] == {'PublisherIdentifier': 'tenant-test'}


def test_list_content_limit_stops_early(token_config, patched_session):
    patched_session([FakeResponse(200, [{'contentId': str(i)} for i in range(5)],
                                  {'NextPageUri': FEED + '/x?y=1'})])
    items = OPS['list_content'](token_config, {'content_type': 'Audit.General', 'limit': 3})
    assert len(items) == 3


def test_401_refreshes_the_token_once(monkeypatch, token_config, patched_session):
    refreshed = []
    from mgmt_activity import auth

    def fake_get_token(config, connector_info=None, *, force=False):
        refreshed.append(force)
        return 'token-new' if force else 'token-test'
    monkeypatch.setattr(auth, 'get_token', fake_get_token)
    session = patched_session([FakeResponse(401, {'error': {'code': 'x', 'message': 'expired'}}),
                               FakeResponse(200, [])])
    OPS['list_subscriptions'](token_config, {})
    assert refreshed == [False, True]
    assert session.calls[1]['headers']['Authorization'] == 'Bearer token-new'


def test_429_retries_then_succeeds(monkeypatch, token_config, patched_session):
    monkeypatch.setattr(api.time, 'sleep', lambda s: None)
    patched_session([FakeResponse(429, {'error': {'code': 'Throttled', 'message': 'slow'}},
                                  {'Retry-After': '1'}),
                     FakeResponse(200, [])])
    assert OPS['list_subscriptions'](token_config, {}) == []


def test_af_error_is_mapped_to_connector_error(token_config, patched_session):
    body = {'error': {'code': 'AF20022', 'message': 'No subscription found for the specified content type.'}}
    patched_session([FakeResponse(400, body)])
    with pytest.raises(Exception) as info:
        OPS['list_content'](token_config, {'content_type': 'Audit.Exchange'})
    assert 'AF20022' in str(info.value)


def test_get_content_refuses_a_foreign_host(token_config, patched_session):
    patched_session([])
    with pytest.raises(Exception) as info:
        OPS['get_content'](token_config, {'content_uri': 'https://evil.example.com/blob'})
    assert 'Refusing' in str(info.value)


def test_execute_api_request_refuses_a_foreign_absolute_url(token_config, patched_session):
    patched_session([])
    with pytest.raises(Exception):
        OPS['execute_api_request'](token_config, {'path': 'https://evil.example.com/x'})


def test_execute_api_request_rejects_a_bad_method(token_config, patched_session):
    patched_session([])
    with pytest.raises(Exception):
        OPS['execute_api_request'](token_config, {'method': 'DELETE', 'path': '/subscriptions/list'})


def test_content_type_is_validated_before_any_call(token_config, patched_session):
    session = patched_session([])
    with pytest.raises(Exception):
        OPS['start_subscription'](token_config, {'content_type': 'Audit.General; drop'})
    assert session.calls == []


def test_window_longer_than_24_hours_is_refused(token_config, patched_session):
    patched_session([])
    now = datetime.now(timezone.utc)
    with pytest.raises(Exception):
        OPS['list_content'](token_config, {'content_type': 'Audit.General',
                                           'start_time': (now - timedelta(hours=30)).isoformat(),
                                           'end_time': now.isoformat()})


def test_start_older_than_retention_is_refused(token_config, patched_session):
    patched_session([])
    old = (datetime.now(timezone.utc) - timedelta(days=9)).isoformat()
    with pytest.raises(Exception):
        OPS['pull_audit_events'](token_config, {'content_type': 'Audit.General', 'since': old})


def test_start_and_end_must_come_together(token_config, patched_session):
    patched_session([])
    with pytest.raises(Exception):
        OPS['list_content'](token_config, {'content_type': 'Audit.General',
                                           'start_time': datetime.now(timezone.utc).isoformat()})


def test_pull_audit_events_walks_windows_and_fetches_blobs(token_config, patched_session):
    now = datetime.now(timezone.utc)
    since = now - timedelta(hours=30)
    # 30h window -> two 24h windows: window 1 lists one blob, window 2 lists one blob.
    session = patched_session([
        FakeResponse(200, [{'contentUri': FEED + '/blob1'}]),
        FakeResponse(200, [{'id': 'r1'}, {'id': 'r2'}]),
        FakeResponse(200, [{'contentUri': FEED + '/blob2'}]),
        FakeResponse(200, [{'id': 'r3'}]),
    ])
    out = OPS['pull_audit_events'](token_config, {'content_type': 'Audit.General',
                                                  'since': since.isoformat(), 'until': now.isoformat()})
    assert out['count'] == 3
    assert [r['id'] for r in out['records']] == ['r1', 'r2', 'r3']
    assert out['blobs_fetched'] == 2
    assert out['windows'] == 2
    assert out['truncated'] is False
    assert len(session.calls) == 4


def test_pull_audit_events_reports_truncation_at_limit(token_config, patched_session):
    now = datetime.now(timezone.utc)
    patched_session([
        FakeResponse(200, [{'contentUri': FEED + '/blob1'}]),
        FakeResponse(200, [{'id': 'r1'}, {'id': 'r2'}, {'id': 'r3'}]),
    ])
    out = OPS['pull_audit_events'](token_config, {'content_type': 'Audit.General',
                                                  'since': (now - timedelta(hours=30)).isoformat(),
                                                  'until': now.isoformat(), 'limit': 2})
    assert out['count'] == 2
    assert out['truncated'] is True
    assert out['window_end'] > out['window_start']  # the cursor advanced past the first window


def test_stop_subscription_has_no_body_and_still_reports(token_config, patched_session):
    patched_session([FakeResponse(200, None, text='')])
    out = OPS['stop_subscription'](token_config, {'content_type': 'Audit.General'})
    assert out == {'content_type': 'Audit.General', 'stopped': True}


def test_execute_api_request_returns_status_and_next_link(token_config, patched_session):
    patched_session([FakeResponse(200, [{'a': 1}], {'NextPageUri': FEED + '/n'})])
    out = OPS['execute_api_request'](token_config, {'path': '/subscriptions/list'})
    assert out == {'status_code': 200, 'next_page_uri': FEED + '/n', 'body': [{'a': 1}]}


def test_start_subscription_already_enabled_returns_the_current_item(token_config, patched_session):
    body = {'error': {'code': 'AF20024', 'message': 'The subscription is already enabled. No property change.'}}
    patched_session([
        FakeResponse(400, body),
        FakeResponse(200, [{'contentType': 'Audit.General', 'status': 'enabled', 'webhook': None}]),
    ])
    out = OPS['start_subscription'](token_config, {'content_type': 'Audit.General'})
    assert out == {'contentType': 'Audit.General', 'status': 'enabled', 'webhook': None}


def test_start_subscription_other_errors_still_raise(token_config, patched_session):
    patched_session([FakeResponse(403, {'error': {'code': 'AF10001', 'message': 'no permission'}})])
    with pytest.raises(Exception) as info:
        OPS['start_subscription'](token_config, {'content_type': 'Audit.General'})
    assert 'AF10001' in str(info.value)


def test_info_json_icons_are_png_at_the_declared_sizes():
    import struct
    info = json.loads((REPO / 'info.json').read_text())
    for key, size in (('icon_small_name', 32), ('icon_large_name', 80)):
        head = (REPO / 'images' / info[key]).read_bytes()[:24]
        assert head[:8] == b'\x89PNG\r\n\x1a\n', info[key]
        assert struct.unpack('>II', head[16:24]) == (size, size), info[key]

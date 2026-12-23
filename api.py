"""Thin client for the Office 365 Management Activity API (manage.office.com).

- Bearer token from auth.get_token (refreshed once on 401).
- Retries 429 honouring Retry-After (bounded).
- Every call only goes to the manage.office.com host (blob URIs and paging
  links come from the API itself and are still checked).
- Content listing follows the NextPageUri RESPONSE header, not the body.
- Errors become ConnectorError carrying the AF error code and message.
"""

from __future__ import annotations

import time
from urllib.parse import urlparse

import requests
from connectors.core.connector import ConnectorError, get_logger

from . import auth

logger = get_logger('microsoft-management-activity-v2')

MANAGE_HOST = 'manage.office.com'
MAX_RETRIES = 3
MAX_CONTENT_PAGES = 50
PUBLISHER_PARAM = 'PublisherIdentifier'


def assert_manage_host(url: str, config: dict | None = None) -> None:
    host = urlparse(url).netloc.lower()
    allowed = MANAGE_HOST
    if str((config or {}).get('api_base_url') or '').strip():
        allowed = urlparse(auth.manage_api_root(config)).netloc.lower()
    if host != allowed:
        raise ConnectorError('Refusing to call a host other than the Management Activity API ({0})'.format(host))


class ActivityClient:
    def __init__(self, config: dict, connector_info: dict | None = None, session=None):
        self.config = config
        self.connector_info = connector_info
        self.tenant = auth.tenant_id(config)
        self.publisher = str(config.get('publisher_identifier') or '').strip() or self.tenant
        self.timeout = int(config.get('timeout') or 60)
        self.verify = config.get('verify_ssl', True) is not False
        self.session = session or requests.Session()

    @property
    def feed_root(self) -> str:
        return '{0}/{1}/activity/feed'.format(auth.manage_api_root(self.config), self.tenant)

    def resolve(self, path_or_url: str) -> str:
        """Absolute URL for a feed-relative path, or the URL itself when it is absolute."""
        target = str(path_or_url or '').strip()
        if target.lower().startswith('http'):
            assert_manage_host(target, self.config)
            return target
        return self.feed_root + ('' if target.startswith('/') else '/') + target

    def request(self, method: str, path_or_url: str, *, params: dict | None = None,
                json_body=None) -> requests.Response:
        url = self.resolve(path_or_url)
        query = dict(params or {})
        if PUBLISHER_PARAM.lower() not in url.lower() and PUBLISHER_PARAM not in query:
            query[PUBLISHER_PARAM] = self.publisher
        refreshed = False
        attempt = 0
        while True:
            token = auth.get_token(self.config, self.connector_info, force=refreshed)
            headers = {'Authorization': 'Bearer ' + token, 'Accept': 'application/json'}
            try:
                response = self.session.request(method, url, headers=headers, params=query or None,
                                                json=json_body, timeout=self.timeout, verify=self.verify)
            except requests.RequestException as error:
                raise ConnectorError('Management Activity request failed: {0}'.format(error))
            if response.status_code == 401 and not refreshed:
                refreshed = True
                continue
            if response.status_code == 429 and attempt < MAX_RETRIES:
                attempt += 1
                time.sleep(min(int(response.headers.get('Retry-After', '5') or 5), 60))
                continue
            if response.status_code >= 400:
                raise ConnectorError(self.error_text(response))
            return response

    @staticmethod
    def error_text(response) -> str:
        try:
            body = response.json()
        except ValueError:
            return 'Management Activity HTTP {0}: {1}'.format(response.status_code, response.text[:300])
        error = body.get('error') if isinstance(body, dict) else None
        if isinstance(error, dict):
            return 'Management Activity HTTP {0} {1}: {2}'.format(
                response.status_code, error.get('code', ''), error.get('message', '')).strip()
        return 'Management Activity HTTP {0}: {1}'.format(response.status_code, str(body)[:300])

    @staticmethod
    def json_or_none(response):
        if not response.content:
            return None
        try:
            return response.json()
        except ValueError:
            return None

    # --- feed endpoints ---------------------------------------------------

    def list_subscriptions(self) -> list:
        return self.json_or_none(self.request('GET', '/subscriptions/list')) or []

    def start_subscription(self, content_type: str) -> dict:
        return self.json_or_none(self.request('POST', '/subscriptions/start',
                                              params={'contentType': content_type})) or {}

    def stop_subscription(self, content_type: str) -> None:
        self.request('POST', '/subscriptions/stop', params={'contentType': content_type})

    def list_content(self, content_type: str, start: str | None = None, end: str | None = None,
                     limit: int | None = None) -> list:
        """Content blob list items for one window, following NextPageUri headers."""
        params = {'contentType': content_type}
        if start or end:
            params['startTime'] = start
            params['endTime'] = end
        response = self.request('GET', '/subscriptions/content', params=params)
        items: list = []
        for _ in range(MAX_CONTENT_PAGES):
            page = self.json_or_none(response) or []
            items.extend(page)
            if limit and len(items) >= limit:
                return items[:limit]
            next_uri = response.headers.get('NextPageUri')
            if not next_uri:
                return items
            response = self.request('GET', next_uri)
        raise ConnectorError('Content listing exceeded {0} pages; narrow the time window'.format(MAX_CONTENT_PAGES))

    def fetch_blob(self, content_uri: str) -> list:
        """The records of one content blob (a JSON array of audit records)."""
        return self.json_or_none(self.request('GET', content_uri)) or []

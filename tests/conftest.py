"""Offline test support for the Microsoft Management Activity connector.

- Stubs the FortiSOAR connector SDK modules the connector imports.
- Registers the repo root as the importable package ``mgmt_activity`` so the
  relative imports work outside the platform.
- Provides FakeSession, a scripted stand-in for requests.Session: each call
  returns the next canned response and records the request.
"""
from __future__ import annotations

import json
import logging
import sys
import types
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent


def _stub(name, **attrs):
    if name in sys.modules:
        return sys.modules[name]
    mod = types.ModuleType(name)
    mod.__dict__.update(attrs)
    sys.modules[name] = mod
    return mod


class ConnectorError(Exception):
    pass


def get_logger(name):
    return logging.getLogger(name)


_stub('connectors')
_stub('connectors.core')
_stub('connectors.core.connector', ConnectorError=ConnectorError, get_logger=get_logger,
      Connector=object)


def _load_package():
    """The repo root is not a package, so expose it as one for the relative imports."""
    if 'mgmt_activity' not in sys.modules:
        pkg = types.ModuleType('mgmt_activity')
        pkg.__path__ = [str(REPO)]
        sys.modules['mgmt_activity'] = pkg
    return sys.modules['mgmt_activity']


_load_package()


class FakeResponse:
    def __init__(self, status=200, body=None, headers=None, text=None):
        self.status_code = status
        self._body = body
        self.headers = headers or {}
        if text is not None:
            self.content = text.encode()
            self.text = text
        elif body is None:
            self.content = b''
            self.text = ''
        else:
            self.content = json.dumps(body).encode()
            self.text = json.dumps(body)

    def json(self):
        if self._body is None and not self.content:
            raise ValueError('no body')
        return self._body if self._body is not None else json.loads(self.content)


class FakeSession:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def request(self, method, url, headers=None, params=None, json=None, timeout=None, verify=None):
        self.calls.append({'method': method, 'url': url, 'params': params, 'json': json,
                           'headers': headers})
        if not self.responses:
            raise AssertionError('unexpected extra request: {0} {1}'.format(method, url))
        return self.responses.pop(0)


@pytest.fixture
def token_config(monkeypatch):
    """A config whose token is cached and valid, so no Entra call happens."""
    import time
    cfg = {'tenant_id': 'tenant-test', 'client_id': 'client-test', 'client_secret': 'secret-test',
           'access_token': 'token-test', 'expires_on': time.time() + 3600}
    return cfg

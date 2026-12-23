"""The base-URL override fields: empty keeps the real Microsoft hosts, a URL sends every call to a stub server."""

import importlib
import importlib.util
import json
import logging
import re
import sys
import threading
import types
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

PACKAGE_DIR = Path(__file__).resolve().parent.parent
ALIAS = 'connector_under_test'


def _install_sdk_stub():
    if 'connectors.core.connector' in sys.modules:
        return

    class ConnectorError(Exception):
        pass

    class Connector:
        def __init__(self, *args, **kwargs):
            pass

    module = types.ModuleType('connectors.core.connector')
    module.Connector = Connector
    module.ConnectorError = ConnectorError
    module.get_logger = logging.getLogger
    for name in ('connectors', 'connectors.core'):
        sys.modules.setdefault(name, types.ModuleType(name))
    sys.modules['connectors.core.connector'] = module



@pytest.fixture(scope='session')
def package():
    """The connector package imported under a fixed name (its folder name has dashes)."""
    _install_sdk_stub()  # here, not at import: the other test modules install their own stand-in first
    spec = importlib.util.spec_from_file_location(
        ALIAS, PACKAGE_DIR / '__init__.py' if (PACKAGE_DIR / '__init__.py').exists() else PACKAGE_DIR / 'connector.py',
        submodule_search_locations=[str(PACKAGE_DIR)])
    module = importlib.util.module_from_spec(spec)
    sys.modules[ALIAS] = module
    spec.loader.exec_module(module)
    return module


class StubServer:
    """Records every request; routes are (method, path regex) -> (status, json body)."""

    def __init__(self):
        self.requests = []
        self.routes = []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def _serve(self):
                length = int(self.headers.get('Content-Length') or 0)
                body = self.rfile.read(length).decode() if length else ''
                outer.requests.append({'method': self.command, 'path': self.path.split('?')[0], 'query': self.path,
                                       'headers': dict(self.headers), 'body': body})
                for method, pattern, status, payload in outer.routes:
                    if method == self.command and re.fullmatch(pattern, self.path.split('?')[0]):
                        data = json.dumps(payload).encode()
                        self.send_response(status)
                        self.send_header('Content-Type', 'application/json')
                        self.send_header('Content-Length', str(len(data)))
                        self.end_headers()
                        self.wfile.write(data)
                        return
                self.send_response(404)
                self.send_header('Content-Length', '0')
                self.end_headers()

            do_GET = do_POST = do_PUT = do_PATCH = do_DELETE = _serve

            def log_message(self, *args):
                pass

        self.httpd = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        self.url = 'http://127.0.0.1:%d' % self.httpd.server_address[1]
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def route(self, method, pattern, payload, status=200):
        self.routes.append((method, pattern, status, payload))

    def paths(self):
        return [(r['method'], r['path']) for r in self.requests]

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()


@pytest.fixture
def stub():
    server = StubServer()
    server.route('POST', r'.*/oauth2/v2\.0/token', {'access_token': 'stub-token', 'expires_in': 3600, 'token_type': 'Bearer'})
    yield server
    server.close()


BASE = {'tenant_id': 'tenant-1', 'client_id': 'app', 'client_secret': 'secret-1'}


def _mod(package, name):
    return importlib.import_module(package.__name__ + '.' + name)


def test_defaults_unchanged_without_override_fields(package):
    auth, api = _mod(package, 'auth'), _mod(package, 'api')
    for config in (None, {}, dict(BASE), {**BASE, 'auth_base_url': '', 'api_base_url': '  '}):
        assert auth.login_base(config) == 'https://login.microsoftonline.com'
        assert auth.manage_api_root(config) == 'https://manage.office.com/api/v1.0'
    client = api.ActivityClient(dict(BASE))
    assert client.feed_root == 'https://manage.office.com/api/v1.0/tenant-1/activity/feed'
    api.assert_manage_host('https://manage.office.com/x')
    with pytest.raises(Exception, match='Refusing'):
        api.assert_manage_host('http://127.0.0.1:1/x')


def test_operation_reaches_stub_server(package, stub):
    ops = _mod(package, 'operations')
    stub.route('GET', r'/manage/api/v1\.0/tenant-1/activity/feed/subscriptions/list',
               [{'contentType': 'Audit.General', 'status': 'enabled', 'webhook': None}])
    config = {**BASE, 'auth_base_url': stub.url + '/login', 'api_base_url': stub.url + '/manage/'}
    result = ops.health_check(config, {})
    assert result['enabled_content_types'] == ['Audit.General']
    assert ('POST', '/login/tenant-1/oauth2/v2.0/token') in stub.paths()
    assert ('GET', '/manage/api/v1.0/tenant-1/activity/feed/subscriptions/list') in stub.paths()


def test_blob_uri_on_override_host_allowed_foreign_refused(package, stub):
    ops = _mod(package, 'operations')
    stub.route('GET', r'/blob/1', [{'Id': 'r1'}])
    config = {**BASE, 'auth_base_url': stub.url + '/login', 'api_base_url': stub.url}
    assert ops.get_content(config, {'content_uri': stub.url + '/blob/1'}) == [{'Id': 'r1'}]
    with pytest.raises(Exception, match='Refusing'):
        ops.get_content(config, {'content_uri': 'https://evil.example/blob/1'})


def test_error_from_stub_surfaces(package, stub):
    ops = _mod(package, 'operations')
    stub.route('GET', r'/manage/api/v1\.0/tenant-1/activity/feed/subscriptions/list',
               {'error': {'code': 'AF20024', 'message': 'not enabled'}}, status=400)
    config = {**BASE, 'auth_base_url': stub.url + '/login', 'api_base_url': stub.url + '/manage'}
    with pytest.raises(Exception, match='AF20024'):
        ops.health_check(config, {})


@pytest.mark.parametrize('bad', ['ftp://host', 'http://user' + ':pw@host', 'http://host/?a=b', 'not a url', 'http://host/#x'])
def test_malformed_override_rejected(package, bad):
    auth = _mod(package, 'auth')
    with pytest.raises(Exception):
        auth.manage_api_root({'api_base_url': bad})

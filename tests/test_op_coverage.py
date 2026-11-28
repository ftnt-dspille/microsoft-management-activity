"""Coverage gate (plan 19.4): every operation has an output model, a mock and a test.

Also: the four HTTP error classes (401, 403, 404, 429) each have an error mock, and
each mock says whether it was produced live or is synthetic.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from typed.microsoft_management_activity import OPERATION_MODELS
from test_live_fixtures import LIVE, LIVE_FIXTURES

REPO = Path(__file__).resolve().parents[1]
TESTS = REPO / "tests"
OPS = [o["operation"] for o in json.loads((REPO / "info.json").read_text())["operations"]]

ERROR_CLASSES = {
    "401": ("err_stop_subscription_401.json", "live"),
    "403": ("err_403_synthetic.json", "synthetic"),
    "404": ("err_execute_404_feed_path.json", "live"),
    "429": ("err_429_synthetic.json", "synthetic"),
}


@pytest.mark.parametrize("op", OPS)
def test_operation_has_a_model(op: str) -> None:
    assert op in OPERATION_MODELS, "{0} has no output model".format(op)


@pytest.mark.parametrize("op", OPS)
def test_operation_has_a_mock(op: str) -> None:
    fixtures = [name for name, o in LIVE_FIXTURES.items() if o == op]
    assert fixtures, "{0} has no live fixture".format(op)
    assert all((LIVE / name).is_file() for name in fixtures)


@pytest.mark.parametrize("op", OPS)
def test_operation_has_a_test(op: str) -> None:
    needles = ('"{0}"'.format(op), "'{0}'".format(op))
    referenced = [
        p.name for p in TESTS.glob("test_*.py")
        if p.name != "test_op_coverage.py" and any(n in p.read_text() for n in needles)
    ]
    assert referenced, "{0} is not exercised by any test".format(op)


@pytest.mark.parametrize("status", sorted(ERROR_CLASSES))
def test_error_class_has_a_mock_labelled_live_or_synthetic(status: str) -> None:
    name, source = ERROR_CLASSES[status]
    body = json.loads((LIVE / "errors" / name).read_text())
    assert body["source"] == source
    assert "HTTP {0}".format(status) in body["error"]
    if source == "synthetic":
        assert "synthetic" in body.get("note", "").lower()


def _error_mocks(op: str, status: str) -> list:
    """Every error mock in fixtures/live/errors/ for this operation and HTTP status."""
    mocks = []
    for path in sorted((LIVE / "errors").glob("*.json")):
        body = json.loads(path.read_text())
        if body.get("operation") == op and "HTTP {0}".format(status) in body.get("error", ""):
            mocks.append(body)
    return mocks


@pytest.mark.parametrize("status", ["401", "403", "404", "429"])
@pytest.mark.parametrize("op", OPS)
def test_operation_has_an_error_mock_for_each_class(op: str, status: str) -> None:
    mocks = _error_mocks(op, status)
    assert mocks, "{0} has no HTTP {1} error mock".format(op, status)
    for body in mocks:
        assert body.get("source") in ("live", "synthetic"), "{0} {1} mock needs a source".format(op, status)
        if body["source"] == "synthetic":
            assert "synthetic" in body.get("note", "").lower()

"""Live fixtures: validation, error mocks, the sanitize check, and playbook mocks.

fixtures/live/ holds responses captured through the installed connector (1.0.1) on
the lab box, then sanitized: GUIDs, addresses, hosts, IPs, dates and lab tags are
replaced with placeholders. The sanitize check below keeps them that way.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
from pydantic import TypeAdapter

from typed.microsoft_management_activity import OPERATION_MODELS

REPO = Path(__file__).resolve().parents[1]
LIVE = REPO / "fixtures" / "live"

LIVE_FIXTURES = {
    "health_check.json": "health_check",
    "list_subscriptions.json": "list_subscriptions",
    "start_subscription.json": "start_subscription",
    "stop_subscription.json": "stop_subscription",
    "list_content.json": "list_content",
    "list_content_window.json": "list_content",
    "get_content.json": "get_content",
    "pull_audit_events.json": "pull_audit_events",
    "execute_api_request.json": "execute_api_request",
}

ERROR_FIXTURES = {
    "err_list_content_dlp.json": "AF10001",
    "err_get_content_foreign.json": "Refusing to call a host",
    "err_execute_foreign_host.json": "Refusing to call a host",
    "err_list_content_window_too_long.json": "24 hours",
}

PLACEHOLDER_GUID = re.compile(r"00000000-0000-0000-0000-0000000000\d\d")


@pytest.mark.parametrize("name,op", sorted(LIVE_FIXTURES.items()))
def test_live_fixture_validates_against_its_operation_model(name: str, op: str) -> None:
    body = json.loads((LIVE / name).read_text())
    TypeAdapter(OPERATION_MODELS[op]).validate_python(body)


def test_every_connector_operation_has_a_live_fixture() -> None:
    info = json.loads((REPO / "info.json").read_text())
    covered = set(LIVE_FIXTURES.values())
    missing = [o["operation"] for o in info["operations"] if o["operation"] not in covered]
    assert missing == []


@pytest.mark.parametrize("name,needle", sorted(ERROR_FIXTURES.items()))
def test_error_mock_carries_the_error_class(name: str, needle: str) -> None:
    body = json.loads((LIVE / "errors" / name).read_text())
    assert body["operation"] and needle in body["error"]


def test_live_fixtures_are_sanitized() -> None:
    """Nothing identifying in tracked fixtures: no real GUID, address, host, IP or capture date."""
    problems = []
    checks = {
        "capture date": re.compile(r"\b(?!2000-01-01)20\d{2}-\d{2}-\d{2}"),
        "non-example address": re.compile(r"[A-Za-z0-9._%+-]+@(?!example\.test)[A-Za-z0-9.-]+"),
        "tenant host": re.compile(r"sharepoint\.com|onmicrosoft|\.example\.test/"),
        "lab case tag": re.compile(r"FS-[0-9A-Fa-f]{4}-"),
        "public or lab IPv4": re.compile(r"\b(?!192\.0\.2\.)\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}\b"),
    }
    for path in sorted(LIVE.rglob("*.json")):
        text = path.read_text()
        for label, pattern in checks.items():
            if pattern.search(text):
                problems.append("{0}: {1}".format(path.relative_to(REPO), label))
        for guid in re.findall(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}", text):
            if not PLACEHOLDER_GUID.fullmatch(guid):
                problems.append("{0}: real GUID {1}".format(path.relative_to(REPO), guid))
                break
    assert problems == []


def test_playbook_mock_results_validate_against_the_operation_models() -> None:
    """Every connector step's mock_result.data validates against its operation's output model."""
    import yaml

    doc = yaml.safe_load((REPO / "playbooks" / "playbooks.yaml").read_text())
    checked = 0
    for playbook in doc["playbooks"]:
        for step in playbook["steps"]:
            if step.get("type") != "connector":
                continue
            op = step["operation"]
            TypeAdapter(OPERATION_MODELS[op]).validate_python(step["mock_result"]["data"])
            checked += 1
    assert checked == 2  # Pull SharePoint Events and Pull Exchange Events

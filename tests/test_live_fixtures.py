"""Live fixtures: validation, error mocks, the sanitize check, and playbook mocks.

fixtures/live/ holds responses captured through the installed connector (1.0.1) on
the lab box, then sanitized: GUIDs, addresses, hosts, IPs, dates and lab tags are
replaced with placeholders. The sanitize check below keeps them that way.
"""
from __future__ import annotations

import base64
import ipaddress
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
    "err_execute_404_feed_path.json": "HTTP 404",
    "err_stop_subscription_401.json": "AF10001",
    "err_403_synthetic.json": "HTTP 403",
    "err_429_synthetic.json": "HTTP 429",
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


# -- leak patterns: raw fixture text and base64-decoded text -------------------------

B64_TOKEN = re.compile(r"[A-Za-z0-9_+/=-]{20,}")
ANY_GUID = re.compile(r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b")
PLACEHOLDER_GUID = re.compile(r"00000000-0000-0000-0000-0000000000[0-9a-fA-F]{2}")
UPN_DOMAIN = re.compile(r"(?<![\w.%+-])[A-Za-z0-9._%+-]+@((?:[A-Za-z0-9-]+\.)+[A-Za-z]{2,})")
RESERVED_DOMAINS = ("example.com", "example.org", "example.net")
RESERVED_SUFFIXES = (".test", ".example", ".invalid")
IPV4 = re.compile(r"(?<![\w.])\d{1,3}(?:\.\d{1,3}){3}(?![\w.])")
DOC_NETWORKS = tuple(ipaddress.ip_network(n) for n in ("192.0.2.0/24", "198.51.100.0/24", "203.0.113.0/24"))
CAPTURE_DATE = re.compile(
    r"(?<!\d)202[5-7]-\d{2}-\d{2}(?!\d)|(?<!\d)202[5-7](?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])(?!\d)")


def _outside_doc_networks(raw: str) -> bool:
    try:
        ip = ipaddress.ip_address(raw)
    except ValueError:
        return False
    return not any(ip in net for net in DOC_NETWORKS)


def leak_labels(text: str) -> set:
    """Leak classes present in text: onmicrosoft.com, tenant or case GUIDs (all-zero
    placeholders allowed), UPN domains that are not reserved, IPv4 outside the RFC 5737
    documentation blocks, and 2025-2027 capture dates."""
    labels = set()
    if re.search(r"onmicrosoft\.com", text, re.IGNORECASE):
        labels.add("onmicrosoft.com")
    if any(not PLACEHOLDER_GUID.fullmatch(g) for g in ANY_GUID.findall(text)):
        labels.add("GUID")
    for match in UPN_DOMAIN.finditer(text):
        domain = match.group(1).lower()
        if not (domain.startswith("odata.") or domain in RESERVED_DOMAINS or domain.endswith(RESERVED_SUFFIXES)):
            labels.add("UPN domain")
    if any(_outside_doc_networks(raw) for raw in IPV4.findall(text)):
        labels.add("IP address")
    if CAPTURE_DATE.search(text):
        labels.add("capture date")
    return labels


def base64_views(text: str):
    """UTF-8 text of every base64 token, decoded with the standard and the url-safe alphabet."""
    for token in B64_TOKEN.findall(text):
        core = token.rstrip("=")
        if len(core) % 4 == 1:
            continue
        padded = core + "=" * (-len(core) % 4)
        for decode in (lambda s: base64.b64decode(s, validate=True), base64.urlsafe_b64decode):
            try:
                yield decode(padded).decode("utf-8")
            except ValueError:  # binascii.Error and UnicodeDecodeError are both ValueError
                continue


def test_live_fixtures_have_no_leak_in_raw_or_base64_decoded_text() -> None:
    problems = []
    for path in sorted(LIVE.rglob("*.json")):
        text = path.read_text()
        problems += ["%s: %s" % (path.relative_to(REPO), label) for label in sorted(leak_labels(text))]
        for view in base64_views(text):
            problems += ["%s: %s inside a base64 blob" % (path.relative_to(REPO), label)
                         for label in sorted(leak_labels(view))]
    assert problems == []


def test_leak_check_sees_through_base64() -> None:
    plain = b"From: alice@contoso.onmicrosoft.com\nTenant: 5b1f0c2e-8d4a-4f6b-9c1e-2a7d3e4f5a6b\nClient: 203.0.114.7"
    for blob in (base64.b64encode(plain).decode(), base64.urlsafe_b64encode(plain).decode()):
        found = set()
        for view in base64_views(json.dumps({"fileContent": blob})):
            found |= leak_labels(view)
        assert {"onmicrosoft.com", "GUID", "IP address"} <= found


def test_playbook_mock_results_validate_against_the_operation_models() -> None:
    """The mock_result.data of a connector step validates against its operation's output model."""
    import yaml

    doc = yaml.safe_load((REPO / "playbooks" / "playbooks.yaml").read_text())
    checked = 0
    for playbook in doc["playbooks"]:
        for step in playbook["steps"]:
            if step.get("type") != "connector" or "mock_result" not in step:
                continue
            op = step["operation"]
            TypeAdapter(OPERATION_MODELS[op]).validate_python(step["mock_result"]["data"])
            checked += 1
    assert checked == 2  # Pull SharePoint Events and Pull Exchange Events

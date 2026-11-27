"""Models-contract gate: the repo's typed package loads through the framework's
``load_operation_models`` and every fixture validates against the output model
of the operation it documents.

The fixture-to-operation mapping mirrors the offline typed suite
(``test_management_activity_typed.py``): the success-response fixtures map to
their operation; ``error_af20022.json`` is an error body with no operation
output model and is listed as unmapped.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from pydantic import TypeAdapter

from fsr_playbooks.connectors.contract import OperationSpec, load_operation_models

REPO_ROOT = Path(__file__).resolve().parents[1]
FIXTURES = REPO_ROOT / "fixtures" / "management_activity"

FIXTURE_OPERATIONS = {
    "subscriptions_list.json": "list_subscriptions",
    "start_subscription.json": "start_subscription",
    "content_list.json": "list_content",
    "content_list.is_fulfilled.json": "list_content",
    "content_records_aad.json": "get_content",
    "content_records_general.json": "get_content",
    "content_records_general_scc_parameters_string.json": "get_content",
}
UNMAPPED_FIXTURES = {"error_af20022.json"}

EXPECTED_OPERATIONS = {
    "health_check",
    "list_subscriptions",
    "start_subscription",
    "stop_subscription",
    "list_content",
    "get_content",
    "pull_audit_events",
    "execute_api_request",
}


@pytest.fixture(scope="module")
def models() -> dict[str, OperationSpec]:
    return load_operation_models(REPO_ROOT)


def test_contract_loads_the_read_surface(models: dict[str, OperationSpec]) -> None:
    assert set(models) == EXPECTED_OPERATIONS
    for spec in models.values():
        assert isinstance(spec, OperationSpec)
        assert spec.input is None


def test_every_fixture_is_mapped_or_explicitly_unmapped() -> None:
    on_disk = {p.name for p in FIXTURES.glob("*.json")}
    assert on_disk == set(FIXTURE_OPERATIONS) | UNMAPPED_FIXTURES


@pytest.mark.parametrize("name,op", sorted(FIXTURE_OPERATIONS.items()))
def test_fixture_validates_against_its_operation_output(
    name: str, op: str, models: dict[str, OperationSpec]
) -> None:
    body = json.loads((FIXTURES / name).read_text())
    TypeAdapter(models[op].output).validate_python(body)

# microsoft-management-activity

Typed models and a capture driver for the Office 365 Management Activity API
(the audit plane): `https://manage.office.com/api/v1.0/{tenant}/activity/feed/...`.

## Why this is not a connector

There is no FortiSOAR connector for this API. It is consumed directly over REST
by the capture tooling and the tests here, so it has no `info.json`, no
`operations.py`, and nothing that ships to a FortiSOAR box. The repo keeps the
models in one home (`typed/`) and the framework (`fsr-playbooks`) stays free of
connector code.

The rule is one repo per consumed API surface. Each API gets one repo that holds
its typed models, its fixtures and its capture driver, and the framework
consumes the models through the models contract only.

## Layout

- `typed/`: pydantic output models. `typed/__init__.py` exports
  `OPERATION_MODELS` (`list_subscriptions`, `start_subscription`, `list_content`,
  `get_content`) for `fsr_playbooks.connectors.contract.load_operation_models`.
- `tools/capture_management_activity.py`: read-only capture driver. Its live
  path needs credentials and is never run by the test suite.
- `fixtures/management_activity/`: docs-derived sample payloads (sanitised; see
  the README there).
- `tests/`: offline typed tests, a models-contract gate, and a live suite that
  skips without credentials.

## Running the tests

```sh
uv venv .venv
uv pip install --python .venv/bin/python -r requirements-dev.txt
.venv/bin/python -m pytest -q
```

The live suite reads `M365_TENANT_ID`, `M365_CLIENT_ID` and `M365_CLIENT_SECRET`
from the environment or from a local, gitignored `scratch/.env.m365`. Without
them it skips.

To capture fixtures from a tenant (read-only):

```sh
.venv/bin/python -m tools.capture_management_activity
```

Captured output goes under the gitignored `scratch/` directory. Do not commit
raw captures.

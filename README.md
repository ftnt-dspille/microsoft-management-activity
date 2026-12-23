# microsoft-management-activity-v2

FortiSOAR connector for the Office 365 Management Activity API (the Microsoft 365 audit log,
`https://manage.office.com/api/v1.0/{tenant}/activity/feed`).

## Operations

| Operation | What it does |
|---|---|
| Health Check | Token plus subscription list; reports enabled content types |
| List Subscriptions | Audit subscriptions and their status |
| Start Subscription | Enable a content type (throttled: 15 minutes between starts) |
| Stop Subscription | Disable a content type |
| List Available Content | Content blobs for a content type and window (follows NextPageUri paging) |
| Get Content Blob | Audit records of one blob (manage.office.com only) |
| Pull Audit Events Since | Walks 24-hour windows from a time, fetches the blobs, returns records and a resume cursor |
| Execute API Request | Generic GET or POST to the feed, returns status, paging link and body |

Audit content types: Audit.General, Audit.AzureActiveDirectory, Audit.Exchange,
Audit.SharePoint, DLP.All. The subscription must be enabled for the tenant.

Workloads are split by content type. Audit.General does NOT carry SharePoint or Exchange
records: SharePoint sharing is in Audit.SharePoint and mailbox rule changes are in Audit.Exchange.
A detection that reads only Audit.General misses both. Records written while a subscription is
stopped are never recorded, so stop/start is not a pause.

## Setup

1. Entra ID > App registrations > New registration (single tenant).
2. API permissions > Office 365 Management APIs > Application permissions > ActivityFeed.Read,
   then Grant admin consent.
3. Certificates & secrets > New client secret.
4. Configure the connector with tenant ID, client ID and client secret, then run Health Check.

## Layout

- `auth.py`: client-credentials token for manage.office.com, cached in the configuration.
- `api.py`: HTTP client (host allowlist, 401 refresh, 429 retry, AF error mapping, NextPageUri paging).
- `operations.py`: argument validation and the eight operations.
- `scripts/gen_info.py`: generates `info.json` from the operation spec (single source).
- `typed/`: pydantic output models, one per operation (`OPERATION_MODELS`). Build and test time only;
  not shipped in the bundle.
- `playbooks/`: use-case playbooks (fsrpb).
- `tests/`: offline suite (fake session, no network), models-contract gate, live suite that skips
  without credentials.
- `tools/capture_management_activity.py`: read-only capture driver for sanitised fixtures.

## Testing

```sh
uv venv .venv
uv pip install --python .venv/bin/python -r requirements-dev.txt
.venv/bin/python -m pytest -q
```

The live suite reads `M365_TENANT_ID`, `M365_CLIENT_ID` and `M365_CLIENT_SECRET` from the
environment or from a local, gitignored `scratch/.env.m365`. Without them it skips.

Packaging: `scripts/package.sh` writes `dist/microsoft-management-activity-v2-<version>.tgz`.

## Make targets

- `make test`: offline suite with the coverage gate (`COV_MIN`, default 80). No box and no tenant call.
- `make seed INSTANCE=<alias>` (with `LIVE_ENV=<envrun file>` for the app credentials): read-only. Writes the
  time windows, the subscription types that may be started or stopped, and one audit blob URI into
  `scratch/seed.json` (gitignored). It starts, stops and creates nothing.
- `make live INSTANCE=<alias> LIVE_ENV=<envrun file>`: seeds, then runs `live.yaml` (eight operations, one
  expected refusal, and the two branches of the audit playbook) and writes `docs/live-record.json`.
- `make setup PYFSR=<spec>` installs the pyfsr that carries `pyfsr.connector_live`. The `.venv/.installed` marker
  stops a second install, so delete it to switch pyfsr versions.

## Playbooks

`playbooks/playbooks.yaml` (built with `python3 playbooks/build.py`, which runs fsrpb validate and compile)
holds one use-case: "Audit - Suspicious sharing and mailbox rule events". It pulls the SharePoint and
Exchange records since a time, keeps sharing and mailbox-rule operations, and raises one alert when any
remain. It is inactive by default and runs on demand with the `since` input. Every connector step carries a
`mock_result` that `tests/test_live_fixtures.py` validates against the output model.

Live status (1.0.1, lab box): the suspicious branch raised an alert with the operations and actors, and the
clean window ended without one. Both were run end to end.

## Setting up a test environment

1. Tenant: a Microsoft 365 tenant with Exchange Online, SharePoint Online and Entra ID audit data. The
   lab used a Microsoft 365 E5 trial tenant with three test users.
2. Turn on auditing first. Microsoft Purview portal > Audit > "Start recording user and admin
   activity", then wait. Until the audit back end is provisioned, `start_subscription` and
   `list_content` fail with `400 ... Tenant <tenant-id> does not exist`, even with the right permission.
3. Entra ID > App registrations > New registration (single tenant). Certificates & secrets > New client
   secret.
4. Make the Office 365 Management APIs visible: request one token for `https://manage.office.com` with
   the app (any client-credentials request does this). Only then does "Office 365 Management APIs" appear
   under "APIs my organization uses" in API permissions.
5. API permissions > Office 365 Management APIs > Application permissions > `ActivityFeed.Read`. Add
   `ActivityFeed.ReadDlp` only if you subscribe to `DLP.All`. Click Grant admin consent. Graph does not
   show these roles, so check them in the Office 365 Management APIs tab.
6. Configure the connector with Tenant ID, Client ID, Client Secret, Verify SSL on, and run Health Check.
   Health Check lists the subscriptions. Start the content types you need with Start Subscription (one
   start per 15 minutes; Audit.General, Audit.AzureActiveDirectory, Audit.Exchange, Audit.SharePoint).
7. Seed activity. Sign in as a test user (Audit.AzureActiveDirectory), create an inbox rule (Audit.Exchange),
   and share a file with an outside address or a guest (Audit.SharePoint). Records appear only after
   Microsoft has ingested them. In the lab the first blobs took several hours to arrive, so plan for a
   long wait before the first live run.
8. Offline tests: see the Testing section above. The live suite reads the same `M365_*` variables and skips when they are absent.
9. Live capture: `tools/capture_management_activity.py` is read-only, except `--start-subscriptions`, which
   starts missing content types. It writes sanitised fixtures under `fixtures/live/`.
10. Known limits: records written while a subscription is stopped are never recorded, so stop/start is not
   a pause. Audit.General does not carry SharePoint or Exchange detail. DLP records need `DLP.All`. The
   401, 403, 404 and 429 error classes are not all captured live, so check those mocks as synthetic.

The exact permission each operation needs, with the requests it makes: [docs/permissions.md](docs/permissions.md).

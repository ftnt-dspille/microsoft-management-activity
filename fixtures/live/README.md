# Live fixtures (microsoft-management-activity-v2 1.0.1)

Responses captured through the installed connector on a FortiSOAR lab box, then
sanitized. Every GUID, address, host, IP, capture date and lab tag is a placeholder
(`00000000-0000-0000-0000-0000000000NN`, `user@example.test`, `192.0.2.x`, `2000-01-01`).
`tests/test_live_fixtures.py` validates each file against its operation's output model
and fails on any unsanitized value.

| File | Operation | Source |
|---|---|---|
| health_check.json | health_check | Health Check |
| list_subscriptions.json | list_subscriptions | List Subscriptions |
| start_subscription.json | start_subscription | Start on an enabled type (AF20024 path returns the item) |
| stop_subscription.json | stop_subscription | Stop, then restarted |
| list_content.json | list_content | Last 24 hours, paged |
| list_content_window.json | list_content | Explicit 6-hour window |
| get_content.json | get_content | Records of one blob |
| pull_audit_events.json | pull_audit_events | Pull from 30 hours back, limit 50 |
| execute_api_request.json | execute_api_request | GET /subscriptions/list |

Error mocks in `errors/` (operation, sanitized error text):

- err_list_content_dlp.json: AF10001, the token lacks the permission for DLP.All.
- err_get_content_foreign.json and err_execute_foreign_host.json: host refusal before any call.
- err_list_content_window_too_long.json: window longer than 24 hours refused before any call.

Every operation also has an HTTP 401, 403, 404 and 429 mock (`err_<op>_<code>[_synthetic].json`). Mocks with
`"source": "synthetic"` were not produced by the lab feed; the coverage gate in `tests/test_op_coverage.py` checks all 32 pairs.

Not captured: AF20022 (no subscription for the content type). The feed returns it only for a
type that is not enabled, and the lab keeps all four enabled. The docs-derived sample is in
`fixtures/management_activity/` for reference.

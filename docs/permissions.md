# Permissions per operation: Microsoft Management Activity v2

Each row is derived from the requests this operation makes (recorded against a real tenant, see `tests/mockpack`) matched to Microsoft's published endpoint-to-permission map. Admin consent is required for application permissions.

| Operation | Calls | Application permission (client credentials) | Delegated permission |
|---|---|---|---|
| Health Check (`health_check`) | `GET /api/v1.0/{id}/activity/feed/subscriptions/list` | Office 365 Management APIs application permission ActivityFeed.Read (ActivityFeed.ReadDlp only for the DLP.All content type); not shown under Microsoft Graph | n/a |
| List Subscriptions (`list_subscriptions`) | `GET /api/v1.0/{id}/activity/feed/subscriptions/list` | Office 365 Management APIs application permission ActivityFeed.Read (ActivityFeed.ReadDlp only for the DLP.All content type); not shown under Microsoft Graph | n/a |
| Start Subscription (`start_subscription`) | `POST /api/v1.0/{id}/activity/feed/subscriptions/start`<br>`GET /api/v1.0/{id}/activity/feed/subscriptions/list` | Office 365 Management APIs application permission ActivityFeed.Read (ActivityFeed.ReadDlp only for the DLP.All content type); not shown under Microsoft Graph | n/a |
| Stop Subscription (`stop_subscription`) | `POST /api/v1.0/{id}/activity/feed/subscriptions/stop` | Office 365 Management APIs application permission ActivityFeed.Read (ActivityFeed.ReadDlp only for the DLP.All content type); not shown under Microsoft Graph | n/a |
| List Available Content (`list_content`) | `GET /api/v1.0/{id}/activity/feed/subscriptions/content` | Office 365 Management APIs application permission ActivityFeed.Read (ActivityFeed.ReadDlp only for the DLP.All content type); not shown under Microsoft Graph | n/a |
| Get Content Blob (`get_content`) | `GET /api/v1.0/{id}/activity/feed/audit/20261218001821689081450$20261218030320566110049$audit_azureactivedirectory$audit_azureactivedirectory$na0051` | Office 365 Management APIs application permission ActivityFeed.Read (ActivityFeed.ReadDlp only for the DLP.All content type); not shown under Microsoft Graph | n/a |
| Pull Audit Events Since (`pull_audit_events`) | `GET /api/v1.0/{id}/activity/feed/subscriptions/content`<br>`GET /api/v1.0/{id}/activity/feed/audit/20261218001821689081450$20261218030320566110049$audit_azureactivedirectory$audit_azureactivedirectory$na0051` | Office 365 Management APIs application permission ActivityFeed.Read (ActivityFeed.ReadDlp only for the DLP.All content type); not shown under Microsoft Graph | n/a |
| Execute API Request (`execute_api_request`) | `GET /api/v1.0/{id}/activity/feed/subscriptions/list` | Office 365 Management APIs application permission ActivityFeed.Read (ActivityFeed.ReadDlp only for the DLP.All content type); not shown under Microsoft Graph | n/a |

Bold permissions are the least privileged Microsoft lists for that call; any other permission listed beside it also works. Grant the narrowest set for the operations you use, then give admin consent.

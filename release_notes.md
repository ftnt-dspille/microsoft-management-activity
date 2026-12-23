# Release notes

## 2.0.3

- Optional base-URL override fields (leave empty for the real service; set to a mock server for demos and tests). With the fields empty nothing changes.

## 2.0.2

Sample playbooks now cover every operation: 7 per-operation playbooks were added beside the existing use-case playbooks. Each one takes its operation's parameters as typed inputs, makes one connector call and returns a summary. The sample collection is renamed to "Sample - Microsoft Management Activity v2 - 2.0.2".

No connector code changed. Verification: offline tests and compile/validate. The new playbooks have not been run against a live box.

# Microsoft Management Activity connector: release notes

## 2.0.1

- Content Type is a dropdown of the five audit content types (Audit.General default). Existing values still work: the connector accepts any Audit.* type and DLP.All as before.
- Time fields show an ISO 8601 UTC example; Limit shows its default (1000) in the form.

## 2.0.0

- Renamed the connector to `microsoft-management-activity-v2` (label "Microsoft Management Activity v2"). It was `microsoft-management-activity`. Install `microsoft-management-activity-v2` alongside `microsoft-management-activity`: this is a separate connector, not an upgrade in place, and `microsoft-management-activity` and its configurations are left as they are.
- Sample playbooks moved to the collection "SOC Use Cases - Microsoft Management Activity v2 (lab)", so they do not overwrite the `microsoft-management-activity` playbooks.

## 1.0.2

- The connector icons are its own: a generic audit-log glyph (small, medium and large PNGs). They replace the SharePoint placeholders. No Microsoft logos or trademarks.
- The offline sanitize check decodes base64 tokens and applies the same leak patterns to the decoded text. Live fixtures were already clean.

## 1.0.1

Start Subscription is idempotent: a content type that is already enabled (AF20024) returns the
current subscription instead of failing the playbook step.

## 1.0.0

First connector release. Wraps the Office 365 Management Activity API (the Microsoft 365
audit log on manage.office.com), which had typed models and captures but no connector.

Operations (8): health_check, list_subscriptions, start_subscription, stop_subscription,
list_content (paged, optional window), get_content (one content blob by URI),
pull_audit_events (walks 24-hour windows from a time and returns a resume cursor),
execute_api_request (generic GET or POST to the feed; manage.office.com only).

Authentication: application-only client credentials, scope https://manage.office.com/.default,
ActivityFeed.Read with admin consent. The token is cached in the configuration.

Guardrails: every call is limited to the manage.office.com host, content windows are at most
24 hours and at most 7 days back, and content types are validated before any call.

This is a new connector, not an upgrade of microsoft-management-activity-v2-api (the stock
1.0.1 connector, which keeps its own name and configurations on a FortiSOAR box).

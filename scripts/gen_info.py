#!/usr/bin/env python3
"""Generate info.json from the operation spec below (run from the repo root).

The spec is the single source of truth for operation names, parameters and
output shapes. tests/test_offline.py checks that info.json and operations.py
agree, and typed/microsoft_management_activity.py checks that every operation
has an output model.
"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VERSION = "2.0.1"

CFG = [
    {"name": "tenant_id", "title": "Tenant ID", "type": "text", "required": True,
     "placeholder": "e.g. contoso.onmicrosoft.com",
     "description": "Microsoft Entra ID tenant (directory) ID or domain."},
    {"name": "client_id", "title": "Client ID", "type": "text", "required": True,
     "description": "Application (client) ID of the Entra ID app registration (ActivityFeed.Read, admin consent)."},
    {"name": "client_secret", "title": "Client Secret", "type": "password", "required": True,
     "description": "Client secret of the app registration (Certificates & secrets)."},
    {"name": "publisher_identifier", "title": "Publisher Identifier", "type": "text", "required": False,
     "description": "(Optional) PublisherIdentifier sent with every call (a dedicated quota per publisher). Default: the tenant ID."},
    {"name": "verify_ssl", "title": "Verify SSL", "type": "checkbox", "required": False, "value": True,
     "description": "Specifies whether SSL certificates are to be verified."},
    {"name": "timeout", "title": "Timeout (seconds)", "type": "integer", "required": False, "value": 60,
     "description": "Timeout for each request."},
]

CONTENT_TYPE = {"title": "Content Type", "type": "select", "name": "content_type", "required": True,
                "options": ["Audit.General", "Audit.AzureActiveDirectory", "Audit.Exchange", "Audit.SharePoint", "DLP.All"],
                "value": "Audit.General",
                "tooltip": "The audit content type. The subscription for it must be enabled.",
                "description": "Audit content type: Audit.General (Teams, OneDrive, Power Platform and other workloads), Audit.AzureActiveDirectory (Entra ID sign-ins and admin actions), Audit.Exchange, Audit.SharePoint, or DLP.All. The subscription must be enabled."}
START = {"title": "Start Time", "type": "text", "name": "start_time", "required": False,
         "placeholder": "2026-01-15T08:00:00Z", "tooltip": "UTC, ISO 8601. Give it with End Time.",
         "description": "(Optional) ISO 8601 UTC start of the window, at most 7 days back. Give with End Time; the window is at most 24 hours."}
END = {"title": "End Time", "type": "text", "name": "end_time", "required": False,
       "placeholder": "2026-01-15T20:00:00Z", "tooltip": "UTC, ISO 8601. After Start Time, at most 24 hours later.",
       "description": "(Optional) ISO 8601 UTC end of the window (after Start Time, at most 24 hours later)."}
LIMIT = {"title": "Limit", "type": "integer", "name": "limit", "required": False, "value": 1000,
         "tooltip": "Stop after this many items (default 1000, max 10000).",
         "description": "(Optional) Stop after this many items. Default 1000, max 10000."}

OPS = [
    ("health_check", "Health Check", "Acquire a token and read the subscription list.", "health_check", [],
     {"status": "string", "subscription_count": "integer", "enabled_content_types": "array of strings"}),
    ("list_subscriptions", "List Subscriptions", "List the audit subscriptions of the tenant and their status.", "investigation", [],
     {"items": "array of subscriptions"}),
    ("start_subscription", "Start Subscription", "Enable an audit subscription for a content type (throttled: 15 minutes between starts).", "remediation",
     [CONTENT_TYPE],
     {"contentType": "string", "status": "string", "webhook": "object or null"}),
    ("stop_subscription", "Stop Subscription", "Disable an audit subscription for a content type.", "remediation",
     [CONTENT_TYPE],
     {"content_type": "string", "stopped": "boolean"}),
    ("list_content", "List Available Content", "List the content blobs of a content type for a window (follows paging), newest first as the API returns them.", "investigation",
     [CONTENT_TYPE, START, END, LIMIT],
     {"items": "array of content blob list items", "count": "integer"}),
    ("get_content", "Get Content Blob", "Fetch one content blob by its contentUri and return its audit records.", "investigation",
     [{"title": "Content URI", "type": "text", "name": "content_uri", "required": True,
       "placeholder": "https://manage.office.com/api/v1.0/<tenant>/activity/feed/audit/<blob>",
       "tooltip": "The contentUri of a blob from List Available Content.",
       "description": "contentUri of a content blob from List Available Content (manage.office.com only)."}],
     {"items": "array of audit records", "count": "integer"}),
    ("pull_audit_events", "Pull Audit Events Since", "Walk the audit records of a content type from a time (in 24-hour windows) and return them with a cursor. Convenience over List Available Content and Get Content Blob.", "investigation",
     [CONTENT_TYPE,
      {"title": "Since", "type": "text", "name": "since", "required": True,
       "placeholder": "2026-01-15T08:00:00Z", "tooltip": "UTC, ISO 8601, at most 7 days back.",
       "description": "ISO 8601 UTC time to pull from (at most 7 days back). Use the previous run's window_end to resume."},
      {"title": "Until", "type": "text", "name": "until", "required": False,
       "placeholder": "Now", "tooltip": "UTC, ISO 8601. Empty means now.",
       "description": "(Optional) ISO 8601 UTC end. Default: now."},
      {"title": "Limit", "type": "integer", "name": "limit", "required": False, "value": 1000,
       "tooltip": "Maximum records to return (default 1000, max 10000).",
       "description": "(Optional) Maximum records to return. Default 1000, max 10000."}],
     {"records": "array of audit records", "count": "integer", "blobs_fetched": "integer", "windows": "integer",
      "window_start": "string", "window_end": "string (resume cursor)", "truncated": "boolean"}),
    ("execute_api_request", "Execute API Request", "Send a GET or POST to the Management Activity API (feed-relative path, or an absolute manage.office.com URL) and return the raw status, paging link and body.", "investigation",
     [{"title": "Method", "type": "select", "name": "method", "required": False, "options": ["GET", "POST"],
       "description": "Default GET."},
      {"title": "Path", "type": "text", "name": "path", "required": True,
       "placeholder": "/subscriptions/list",
       "description": "Path under https://manage.office.com/api/v1.0/<tenant>/activity/feed, or an absolute manage.office.com URL."},
      {"title": "Query", "type": "text", "name": "query", "required": False,
       "description": "(Optional) Query parameters as a JSON object."},
      {"title": "Body", "type": "text", "name": "body", "required": False,
       "description": "(Optional) JSON body for a POST."}],
     {"status_code": "integer", "next_page_uri": "string", "body": "any"}),
]


def _schema(props):
    return {"type": "object", "properties": {k: {"description": v} for k, v in props.items()}}


def build():
    info = json.loads((ROOT / "info.json").read_text()) if (ROOT / "info.json").exists() else {}
    info.update({
        "name": "microsoft-management-activity-v2",
        "label": "Microsoft Management Activity v2",
        "version": VERSION,
        "description": (
            "Microsoft 365 audit log (Office 365 Management Activity API) on manage.office.com. Enable and "
            "disable audit subscriptions, list the content blobs of a content type for a window, fetch the "
            "audit records of a blob, and pull audit events since a time with a resume cursor. Use it for "
            "audit-driven detections (SharePoint sharing, mailbox rules, Entra sign-ins and admin actions). "
            "Application-only (client credentials): the app needs ActivityFeed.Read with admin consent, and the "
            "audit subscriptions must be enabled for the tenant."),
        "publisher": "Fortinet",
        "cs_approved": False,
        "cs_compatible": True,
        "category": "Monitoring",
        "icon_small_name": "small.png",
        "icon_large_name": "large.png",
    })
    info["operations"] = []
    for name, title, desc, category, params, outs in OPS:
        info["operations"].append({
            "operation": name, "title": title, "description": desc, "enabled": True,
            "annotation": name, "category": category, "parameters": params,
            "output_schema": _schema(outs)})
    info["configuration"] = {"fields": CFG}
    (ROOT / "info.json").write_text(json.dumps(info, indent=2) + "\n")
    print("info.json:", len(info["operations"]), "operations")


if __name__ == "__main__":
    build()

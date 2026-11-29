#!/usr/bin/env python3
"""Seed the Management Activity live test: time windows, safe subscription types and one blob URI.

Writes scratch/seed.json (gitignored) for the live harness. The file holds a blob URI from the lab
tenant, so it never goes into tracked files. Idempotent and read-only: the only box calls are
list_subscriptions and list_content. Nothing is started, stopped or created on the box or the tenant.

The seed also decides which subscription operations may run. start_subscription is pointed at a
content type only when it is already enabled (an idempotent start), and stop_subscription only at a
type that is already disabled (a no-op). Otherwise the matching seed key is left out, so that
operation reports needs-provisioning instead of changing the tenant's audit state.

Usage (through make, which loads any envrun file first):
    make seed INSTANCE=<pyfsr-alias> [LIVE_ENV=<envrun file>]

Environment:
    PYFSR_INSTANCE / --instance   box alias (required; no default)
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SEED = REPO / "scratch" / "seed.json"
CONN = "microsoft-management-activity-v2"
CONFIG = "M365 Lab Management Activity"  # the configuration name live.yaml names
START_TYPE = "Audit.General"  # the sweep's idempotent start: only when already enabled
STOP_TYPE = "DLP.All"  # the sweep's no-op stop: only when already disabled
LIST_TYPE = "Audit.General"


def _iso(ts: datetime) -> str:
    return ts.strftime("%Y-%m-%dT%H:%M:%SZ")


def windows(now: datetime) -> dict[str, str]:
    """The same windows the sweep used: one hour of lag, then 24 h of listing and 30 h of pulling."""
    end = now - timedelta(hours=1)
    return {
        "list_start": _iso(end - timedelta(hours=24)),
        "list_end": _iso(end),
        "pull_since": _iso(end - timedelta(hours=30)),
        "pull_until": _iso(end),
        "clean_since": _iso(now - timedelta(minutes=2)),
        "suspicious_since": _iso(now - timedelta(hours=144)),
    }


def _data(client, op: str, params: dict):
    out = client.connectors.execute(CONN, op, version=client.connectors.resolve_version(CONN),
                                    config=CONFIG, params=params)
    status = getattr(out, "status", None)
    if str(status or "Success").lower() != "success":
        raise RuntimeError("%s returned %s" % (op, getattr(out, "message", None) or status))
    return getattr(out, "data", out)


def _enabled_types(client) -> dict[str, str]:
    data = _data(client, "list_subscriptions", {})
    items = data.get("items", []) if isinstance(data, dict) else data
    return {row.get("contentType"): row.get("status") for row in items if isinstance(row, dict)}


def _first_blob(client, win: dict[str, str]) -> str | None:
    data = _data(client, "list_content", {
        "content_type": LIST_TYPE, "start_time": win["list_start"], "end_time": win["list_end"], "limit": 50,
    })
    items = data if isinstance(data, list) else (data or {}).get("items", [])
    for item in items:
        uri = item.get("contentUri") or item.get("ContentUri")
        if uri:
            return uri
    return None


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--instance", default=os.environ.get("PYFSR_INSTANCE", ""))
    args = ap.parse_args(argv)
    if not args.instance:
        ap.error("needs --instance or PYFSR_INSTANCE (no default box)")

    from pyfsr.instances import InstanceRegistry

    client = InstanceRegistry.load().client(args.instance)
    if not client.connectors.resolve_config(CONN, CONFIG):
        print("seed: configuration %r is not on the box (create it first, see README)" % CONFIG, file=sys.stderr)
        return 2

    win = windows(datetime.now(timezone.utc).replace(microsecond=0))
    seed: dict[str, str] = dict(win)

    enabled = _enabled_types(client)
    if enabled.get(START_TYPE) == "enabled":
        seed["start_type"] = START_TYPE
    else:
        print("seed: %s is not enabled; start_subscription will report needs-provisioning" % START_TYPE)
    if enabled.get(STOP_TYPE) == "enabled":
        print("seed: %s is enabled; stop_subscription will report needs-provisioning" % STOP_TYPE)
    else:
        seed["stop_type"] = STOP_TYPE

    try:
        uri = _first_blob(client, win)
    except RuntimeError as exc:
        print("seed: list_content did not answer (%s); get_content will report needs-provisioning" % exc)
        uri = None
    if uri:
        seed["content_uri"] = uri
    else:
        print("seed: no %s blob in the window; get_content will report needs-provisioning" % LIST_TYPE)

    SEED.parent.mkdir(parents=True, exist_ok=True)
    SEED.write_text(json.dumps(seed, indent=2) + "\n", encoding="utf-8")
    print("seeded %s (windows, subscription types, blob)" % SEED)
    return 0


if __name__ == "__main__":
    sys.exit(main())

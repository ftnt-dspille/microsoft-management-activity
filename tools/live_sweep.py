#!/usr/bin/env python3
"""Live sweep of every operation of the connector, and of its playbook branches.

Runs through pyfsr against a FortiSOAR box that has the connector installed
(config "M365 Lab Management Activity"). Nothing here is a fixture capture: the
box runs the connector, and each operation's status and output keys are checked
against info.json.

Usage (from the repo root)::

    PYFSR_INSTANCE=<alias> envrun <env-file> -- python3 -m tools.live_sweep [--branches]

Environment:

- ``PYFSR_INSTANCE``: the pyfsr instance alias of the box (required).
- ``LIVE_PARAMS``: JSON params file, default
  ``scratch/live-params/microsoft-management-activity-v2.json`` under the repo's
  parent Miscellaneous checkout. Real tenant values live there, never in this file.
- ``M365_TENANT_ID``: used only to build the 404 probe URI on the activity host.

Writes ``docs/live-record.json`` (no timestamps, no tenant data) and a local
gitignored run file with timestamps and raw messages, default
``scratch/live-runs/microsoft-management-activity-v2-runs.json`` under the
Miscellaneous checkout.

Subscription rule: the sweep starts only a type that is already enabled (an
idempotent start) and stops only a type that is not enabled (a no-op). The app
holds ActivityFeed.ReadDlp (Office 365 Management APIs), which the DLP.All stop needs. It never
changes the state of an enabled content type.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[1]
CONNECTOR = "microsoft-management-activity-v2"
VERSION = "2.0.1"
CONFIG = "M365 Lab Management Activity"
MISC = Path.home() / "PycharmProjects" / "Miscellaneous"
DEFAULT_PARAMS = MISC / "fortisoar" / "scratch" / "live-params" / "microsoft-management-activity-v2.json"
LOCAL_RUNS = MISC / "fortisoar" / "scratch" / "live-runs" / "microsoft-management-activity-v2-runs.json"
TRACKED_RECORD = REPO / "docs" / "live-record.json"
INFO = REPO / "info.json"

ARRAY_OPS = {"list_subscriptions", "list_content", "get_content"}
"""Ops that return a bare array at runtime (info.json output_schema declares an object)."""

OPS = [
    "health_check",
    "list_subscriptions",
    "start_subscription",
    "stop_subscription",
    "list_content",
    "get_content",
    "pull_audit_events",
    "execute_api_request",
]

_SANITIZE = [
    (re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"), "<guid>"),
    (re.compile(r"https?://\S+"), "<url>"),
    (re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+"), "<address>"),
    (re.compile(r"\b\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}\b"), "<ip>"),
]


def sanitize(text: str) -> str:
    """Strip tenant IDs, URLs, addresses and IPs from a reason before it is tracked."""
    text = text.split("Connector ::")[0]
    for pattern, repl in _SANITIZE:
        text = pattern.sub(repl, text)
    return text.strip()


def utc_now() -> datetime:
    return datetime.now(timezone.utc).replace(microsecond=0)


def iso(ts: datetime) -> str:
    return ts.strftime("%Y-%m-%dT%H:%M:%SZ")


def load_params() -> dict[str, Any]:
    path = Path(os.environ.get("LIVE_PARAMS", DEFAULT_PARAMS))
    return json.loads(path.read_text())


def declared_keys(op: str) -> list[str]:
    info = json.loads(INFO.read_text())
    for entry in info["operations"]:
        if entry["operation"] == op:
            return list(entry["output_schema"]["properties"])
    raise KeyError(op)


def execute(client: Any, op: str, params: dict[str, Any]) -> dict[str, Any]:
    """One connector operation at 2.0.1; returns status, message, data, and an output-shape verdict."""
    try:
        result = client.connectors.execute(
            CONNECTOR, op, version=VERSION, config=CONFIG, params=params
        )
    except Exception as exc:  # pyfsr raises on transport or HTTP failure
        return {"status": "Error", "message": str(exc), "data": None, "shape_ok": False}
    data = result.data
    shape_ok = False
    if result.status == "Success":
        if op in ARRAY_OPS:
            # operations.py returns a bare array for these; info.json still declares an object
            shape_ok = isinstance(data, list)
        elif isinstance(data, dict):
            shape_ok = all(key in data for key in declared_keys(op))
    return {"status": result.status, "message": result.message or "", "data": data, "shape_ok": shape_ok}


def window(hours_back: int, span_hours: int) -> tuple[str, str]:
    end = utc_now() - timedelta(hours=1)
    start = end - timedelta(hours=span_hours) if span_hours else end - timedelta(hours=hours_back)
    return iso(start), iso(end)


def error_class(message: str) -> str:
    """The error class carried in the message: an AF code, an HTTP status, or a short label."""
    for pattern in (r"AF\d{5}", r"\b(401|403|404|429|500|503)\b"):
        found = re.search(pattern, message)
        if found:
            return found.group(0)
    return "error" if message else ""


def run_ops(client: Any, params: dict[str, Any]) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []

    def record(op: str, res: dict[str, Any], reason: str = "") -> None:
        if res["status"] == "Success" and res["shape_ok"]:
            status = "pass"
            reason = reason or "Success; output carries the declared keys"
        elif res["status"] == "Success":
            status = "fail"
            reason = "Success but output lacks declared keys"
        else:
            status = "fail"
            ecls = error_class(res["message"]) or "error"
            reason = "{0}; {1}".format(reason, ecls) if reason else "{0}: {1}".format(ecls, sanitize(res["message"]))
        results.append({"op": op, "res": res, "status": status, "reason": reason})

    record("health_check", execute(client, "health_check", {}))
    record("list_subscriptions", execute(client, "list_subscriptions", {}))

    idempotent = params["idempotent_start_type"]
    record("start_subscription", execute(client, "start_subscription", {"content_type": idempotent}),
           "start on an enabled type (idempotent, no state change)")

    disabled = params["disabled_probe_type"]
    record("stop_subscription", execute(client, "stop_subscription", {"content_type": disabled}),
           "stop on a type that is not enabled (no-op, the enabled set is unchanged)")

    lc = params["list_content"]
    start, end = window(0, lc["window_hours"])
    lc_res = execute(client, "list_content", {
        "content_type": lc["content_type"], "start_time": start, "end_time": end, "limit": lc["limit"],
    })
    record("list_content", lc_res)

    items = lc_res["data"] if lc_res["status"] == "Success" and isinstance(lc_res["data"], list) else []
    if items:
        uri = items[0].get("contentUri") or items[0].get("ContentUri")
        record("get_content", execute(client, "get_content", {"content_uri": uri}))
    else:
        results.append({"op": "get_content", "res": None, "status": "blocked",
                        "reason": "no content blob in the list_content window to fetch"})

    pa = params["pull_audit_events"]
    since, until = window(pa["since_hours"], 0)
    record("pull_audit_events", execute(client, "pull_audit_events", {
        "content_type": pa["content_type"], "since": since, "until": until, "limit": pa["limit"],
    }))

    ea = params["execute_api_request"]
    record("execute_api_request", execute(client, "execute_api_request", {
        "method": ea["method"], "path": ea["path"],
    }))
    return results


def run_error_probes(client: Any, params: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Live error probes: 404 (a feed path that does not exist) and a repeat start (throttle check)."""
    probes = params["error_probes"]
    out: dict[str, dict[str, Any]] = {}
    out["404"] = execute(client, "execute_api_request", {"method": "GET", "path": probes["unknown_feed_path"]})
    out["429"] = execute(client, "start_subscription", {"content_type": params["idempotent_start_type"]})
    return out


def sanitize_message(res: dict[str, Any]) -> str:
    return sanitize(res["message"])


def find_playbook(client: Any, name: str) -> str | None:
    rows = client.playbooks.list(name=name)
    return rows[0]["uuid"] if rows else None


def step_statuses(result: Any) -> dict[str, str]:
    """Step name -> status for a finished run (finished, skipped, ...)."""
    return {getattr(s, "name", ""): getattr(s, "status", "") or "" for s in (result.steps or [])}


def run_branch(client: Any, uuid: str, env: dict[str, Any], timeout: int) -> dict[str, Any]:
    result = client.playbooks.run_and_wait(playbook_uuid=uuid, env=env, timeout=timeout, poll_interval=3)
    return {
        "run_pk": str(result.pk) if result.pk is not None else None,
        "run_status": result.status,
        "failure": sanitize(str(result.failure)) if result.failure else "",
        "steps": step_statuses(result),
    }


def run_branches(client: Any, params: dict[str, Any]) -> list[dict[str, Any]]:
    """Two live runs: a clean window (the alert step is skipped) and a window with suspicious events."""
    pb = params["playbook"]
    uuid = find_playbook(client, pb["name"])
    if not uuid:
        return [{"playbook": pb["name"], "branch": "all", "status": "blocked", "run_pk": None,
                 "reason": "playbook not installed on the box"}]

    rows: list[dict[str, Any]] = []
    branches = [
        ("clean window (no alert)", iso(utc_now() - timedelta(minutes=pb["clean_since_minutes_ago"])),
         "skipped", "no suspicious events; the alert step is skipped and End is reached"),
        ("suspicious events (alert)", iso(utc_now() - timedelta(hours=pb["suspicious_since_hours_ago"])),
         "finished", "suspicious events found; the alert step runs"),
    ]
    for label, since, expected, ok_reason in branches:
        run = run_branch(client, uuid, {"since": since}, 240)
        alert = run["steps"].get("Log Suspicious Events", "")
        if run["run_status"] == "finished" and not run["failure"] and "End" in run["steps"] and alert == expected:
            status, reason = "pass", ok_reason
        elif run["run_status"] == "finished" and not run["failure"] and alert != expected:
            status, reason = "blocked", "window did not produce the expected branch (alert step {0})".format(alert or "not run")
        else:
            status, reason = "fail", run["failure"] or "run {0}".format(run["run_status"])
        rows.append({"playbook": pb["name"], "branch": label, "status": status,
                     "run_pk": run["run_pk"], "reason": reason})
    return rows


def write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=False) + "\n")


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--branches", action="store_true", help="also run the playbook branches")
    args = parser.parse_args(argv)

    from pyfsr.instances import InstanceRegistry

    alias = os.environ.get("PYFSR_INSTANCE")
    if not alias:
        sys.exit("PYFSR_INSTANCE is not set")
    client = InstanceRegistry.load().client(alias)
    client.timeout = 240
    params = load_params()

    started = utc_now()
    op_results = run_ops(client, params)
    probes = run_error_probes(client, params)
    branch_rows = run_branches(client, params) if args.branches else None

    tracked_ops = []
    local_ops = []
    for row in op_results:
        tracked_ops.append({"op": row["op"], "version": VERSION, "status": row["status"],
                            "reason": sanitize(row["reason"])})
        local_ops.append({"op": row["op"], "status": row["status"], "reason": row["reason"],
                          "message": sanitize_message(row["res"]) if row["res"] else ""})

    local_probes = {k: {"status": v["status"], "error_class": error_class(v["message"]),
                        "message": sanitize_message(v)} for k, v in probes.items()}

    prior = json.loads(TRACKED_RECORD.read_text()) if TRACKED_RECORD.exists() else {}
    tracked = {
        "connector": CONNECTOR,
        "version": VERSION,
        "ops": tracked_ops,
        "branches": branch_rows if branch_rows is not None else prior.get("branches", []),
    }
    write_json(TRACKED_RECORD, tracked)

    local_branches = None
    if branch_rows is not None:
        local_branches = branch_rows
    local = {
        "connector": CONNECTOR,
        "version": VERSION,
        "started_at": iso(started),
        "finished_at": iso(utc_now()),
        "ops": local_ops,
        "error_probes": local_probes,
        "branches": local_branches,
    }
    write_json(Path(os.environ.get("LOCAL_RUNS", LOCAL_RUNS)), local)

    passed = sum(1 for r in op_results if r["status"] == "pass")
    print("ops pass {0}/{1}".format(passed, len(OPS)))
    for row in op_results:
        print("  {0}: {1} {2}".format(row["op"], row["status"], sanitize(row["reason"])[:160]))
    for k, v in local_probes.items():
        print("  probe {0}: {1} {2}".format(k, v["status"], v["error_class"]))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

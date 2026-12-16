#!/usr/bin/env python3
"""Temporary *read-only* fence for the two existing observer cron transfers.

Manual qualification may sample the native data plane. Scheduled observations
may only run once both exact legacy workflow identities are disabled manually
and the legacy workflow run inventories have drained. A standby run is not an
observation, an archive, producer authorization, or evidence of an SLO.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
from handoff_qualification import api_json, current_head, qualify

BASE = "https://api.github.com/repos/MeteoMartini/MID/actions/workflows/"
LEGACY = {
    403017707: ".github/workflows/mid-ruc-availability-observer.yml",
    403643515: ".github/workflows/mid-ruc-observer-evidence-archive.yml",
}
NONTERMINAL = ("queued", "in_progress", "waiting", "pending", "requested")
DISABLED = "disabled_manually"
STANDBY = "standby-legacy-coverage"
READY = "legacy-retired"


def legacy_state(get):
    def snapshot():
        rows = []
        for wid, path in LEGACY.items():
            url = BASE + str(wid)
            obj = get(url)
            if (obj.get("id") != wid or obj.get("path") != path or
                    obj.get("url") != url or obj.get("state") not in ("active", DISABLED)):
                raise ValueError("unverified legacy workflow identity/state")
            rows.append({"id": wid, "path": path, "state": obj["state"]})
        return rows

    first = snapshot()
    if any(row["state"] == "active" for row in first):
        return {"state": STANDBY, "ready": False, "legacy": first}

    # Disabling a workflow does not cancel already queued/running runs.
    # Check all nonterminal states, never infer emptiness from a partial list.
    for row in first:
        for state in NONTERMINAL:
            result = get(BASE + str(row["id"]) + "/runs?status=" + state + "&per_page=1")
            total, runs = result.get("total_count"), result.get("workflow_runs")
            if type(total) is not int or total < 0 or not isinstance(runs, list) or len(runs) != min(total, 1):
                raise ValueError("unverified legacy workflow run inventory")
            if total:
                if (type(runs[0].get("id")) is not int or runs[0].get("workflow_id") != row["id"] or
                        runs[0].get("status") != state):
                    raise ValueError("unverified legacy workflow run identity")
                return {"state": STANDBY, "ready": False, "legacy": first}
    if snapshot() != first:
        raise ValueError("legacy workflow state drift during handoff")
    return {"state": READY, "ready": True, "legacy": first}


def decide(event, get=api_json, *, sha=None, qualify_original=qualify):
    if event == "workflow_dispatch":
        return {"state": "manual-qualification", "ready": True, "legacy": []}
    if event != "schedule":
        raise ValueError("untrusted handoff event")
    decision = legacy_state(get)
    if decision["ready"]:
        # Admit the exact original dynamic Full/Fast and manual observer/archive
        # before the scheduled path can ever return READY. An original probe,
        # a static profile or an older head cannot stand in for these gates.
        decision["qualification"] = qualify_original(get, sha)
        # The qualification queries also take time; verify legacy inventory again.
        if legacy_state(get) != {k:v for k,v in decision.items() if k != "qualification"}:
            raise ValueError("legacy observer handoff drift during qualification")
    return decision


def recheck(event, evidence, get=api_json, *, sha, run_id, attempt, qualify_original=qualify):
    if event == "workflow_dispatch":
        return  # manual qualification is always read-only and intentionally independent
    if event != "schedule":
        raise ValueError("untrusted handoff event")
    # The receipt is produced exclusively by the original protected run before
    # its setup/tests. Re-bind it immediately before each measured operation.
    q=evidence.get("qualification") or {}
    if (evidence.get("schema") != "mid.data.ruc.observer-handoff.v1" or
            evidence.get("repository") != "MeteoMartini/MID-Data" or
            evidence.get("workflowSha") != sha or evidence.get("runId") != run_id or
            evidence.get("runAttempt") != attempt or evidence.get("state") != READY or
            evidence.get("ready") is not True or evidence.get("publicationAuthorized") is not False or
            evidence.get("productionSloAuthorized") is not False or
            q.get("schema") != "mid.data.observer-handoff-qualification.v1" or
            q.get("dataSha") != sha or q.get("publicationAuthorized") is not False or
            q.get("productionSloAuthorized") is not False or
            not all(isinstance(q.get(k),dict) and type(q[k].get("runId")) is int and q[k]["runId"]>0
                    for k in ("manualObserver","manualArchive","dynamicFull","dynamicFast"))):
        raise ValueError("original handoff qualification identity drift")
    current_head(get,sha)
    # The local receipt is a correlation record, not a trust root. Re-read all
    # original authenticated runs, attempts, jobs, artifacts, digests and
    # current source before every measurement. A newer/replaced/expired or
    # changed original fails closed; the next scheduled decision can rebind.
    qualified=qualify_original(get,sha)
    if json.dumps(qualified,sort_keys=True,allow_nan=False) != json.dumps(q,sort_keys=True,allow_nan=False):
        raise ValueError("original handoff qualification evidence drift")
    fresh=legacy_state(get)
    if fresh != {"state": READY, "ready": True, "legacy": evidence.get("legacy")}:
        raise ValueError("legacy observer handoff changed immediately before measurement")
    current_head(get,sha)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--recheck", action="store_true")
    args=parser.parse_args()
    event = os.environ["GITHUB_EVENT_NAME"]
    sha=os.environ["GITHUB_WORKFLOW_SHA"]
    if args.recheck:
        if event == "workflow_dispatch": return
        raw=Path("schedule-handoff.json").read_bytes()
        if len(raw)>100_000: raise ValueError("handoff decision bound")
        recheck(event,json.loads(raw),sha=sha,run_id=int(os.environ["GITHUB_RUN_ID"]),
                attempt=int(os.environ["GITHUB_RUN_ATTEMPT"]))
        return
    decision = decide(event,sha=sha)
    if event == "schedule":
        # Separate, native GitHub artifact for coverage/standby qualification.
        # It never replaces an original observer status or archive.
        evidence = {
            "schema": "mid.data.ruc.observer-handoff.v1",
            "repository": os.environ["GITHUB_REPOSITORY"],
            "workflowSha": os.environ["GITHUB_WORKFLOW_SHA"],
            "runId": int(os.environ["GITHUB_RUN_ID"]),
            "runAttempt": int(os.environ["GITHUB_RUN_ATTEMPT"]),
            **decision, "productionSloAuthorized": False,
            "publicationAuthorized": False,
        }
        with Path("schedule-handoff.json").open("x", encoding="utf-8") as out:
            json.dump(evidence, out, sort_keys=True, allow_nan=False)
            out.write("\n")
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as out:
        out.write("schedule_ready=" + str(decision["ready"]).lower() + "\n")
        out.write("schedule_handoff_state=" + decision["state"] + "\n")


if __name__ == "__main__":
    main()

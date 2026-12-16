#!/usr/bin/env python3
"""Temporary *read-only* fence for the two existing observer cron transfers.

Manual qualification may sample the native data plane. Scheduled observations
may only run once both exact legacy workflow identities are disabled manually
and the legacy workflow run inventories have drained. A standby run is not an
observation, an archive, producer authorization, or evidence of an SLO.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from ruc_e2e_readback import get_json

BASE = "https://api.github.com/repos/MeteoMartini/MID/actions/workflows/"
LEGACY = {
    403017707: ".github/workflows/mid-ruc-availability-observer.yml",
    403643515: ".github/workflows/mid-ruc-observer-evidence-archive.yml",
}
NONTERMINAL = ("queued", "in_progress", "waiting", "pending", "requested")
DISABLED = "disabled_manually"
STANDBY = "standby-legacy-coverage"
READY = "legacy-retired"


def decide(event, get=get_json):
    if event == "workflow_dispatch":
        return {"state": "manual-qualification", "ready": True, "legacy": []}
    if event != "schedule":
        raise ValueError("untrusted handoff event")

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


def main():
    event = os.environ["GITHUB_EVENT_NAME"]
    decision = decide(event)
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

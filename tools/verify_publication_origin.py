"""Read-only admission of the original protected Data deployment for re-verification."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import subprocess

REPOSITORY = "MeteoMartini/MID-Data"
REPOSITORY_ID = 1495237160
WORKFLOW = ".github/workflows/publish.yml"
SHA = re.compile(r"[a-f0-9]{40}")
DIGEST = re.compile(r"sha256:[a-f0-9]{64}")
FULL = "Full byte, lineage, freshness, Python codec and independent JS record admission"
FAST_SOURCES = frozenset({
    "Native Fast from promoted original MID science without application build",
    "Native Fast from independent immutable science without application build",
    "Independently verify original rollback issuer before current re-admission",
})
READBACK_FAILURES = frozenset({
    "Public pointer, immutable manifest and original byte readback",
    "Prepare existing pinned Chromium and WebKit runtimes",
    "Shipped catalog reader, public CORS and old-client original bytes in real browsers",
})
REQUIRED = (
    "Stage immutable snapshots and legacy-compatible atomic pointer",
    "Fence data publication against promoted decoder changes",
    "Run actions/deploy-pages@368f82528645a54fb793d4d04e342629a3f51346",
)
FAST_REQUIRED = (
    "Independent shipped JavaScript Fast record and UTC admission",
    "Sign independent native Fast original manifest with exact GitHub issuer authority",
)


def positive(value):
    return type(value) is int and value > 0


def original_identity(run, original_id):
    own = lambda repo: repo.get("id") == REPOSITORY_ID and repo.get("full_name") == REPOSITORY
    if (not positive(original_id) or run.get("id") != original_id
            or not own(run.get("repository", {})) or not own(run.get("head_repository", {}))
            or run.get("status") != "completed" or run.get("event") != "workflow_dispatch"
            or run.get("head_branch") != "main" or run.get("path") != WORKFLOW
            or not SHA.fullmatch(str(run.get("head_sha", "")))
            or not positive(run.get("run_attempt"))):
        raise ValueError("untrusted original protected Data publication")
    return (run["id"], run["run_attempt"], run["head_sha"], run["conclusion"])


def select_original(run, jobs, artifacts, final, original_id):
    identity = original_identity(run, original_id)
    if original_identity(final, original_id) != identity:
        raise ValueError("original publication attempt changed during admission")
    run_id, attempt, head_sha, conclusion = identity
    rows = jobs.get("jobs")
    if (not isinstance(rows, list) or jobs.get("total_count") != len(rows)
            or len(rows) >= 100 or any(not positive(j.get("id")) for j in rows)
            or len({j["id"] for j in rows}) != len(rows)):
        raise ValueError("incomplete original publication jobs")
    data = [j for j in rows if j.get("name") == "data"]
    if len(data) != 1:
        raise ValueError("ambiguous original publication data job")
    job = data[0]
    if (job.get("run_id") != run_id or job.get("run_attempt") != attempt
            or job.get("head_sha") != head_sha or job.get("status") != "completed"):
        raise ValueError("data job does not belong to original publication attempt")
    steps = job.get("steps")
    if not isinstance(steps, list):
        raise ValueError("missing original deployment step evidence")
    failures = [s for s in steps if s.get("conclusion") in ("failure", "cancelled", "timed_out")]
    if failures:
        # A narrowly defined post-deploy observation failure may be re-read;
        # never redeploy or allow a failed original production gate.
        if (len(failures) != 1 or failures[0].get("name") not in READBACK_FAILURES
                or failures[0].get("conclusion") != "failure"
                or job.get("conclusion") != "failure" or conclusion != "failure"):
            raise ValueError("original production gate failed")
    elif job.get("conclusion") != "success" or conclusion != "success":
        raise ValueError("original publication not independently successful")

    def successful(name):
        matches = [s for s in steps if s.get("name") == name]
        return (len(matches) == 1 and matches[0].get("status") == "completed"
                and matches[0].get("conclusion") == "success")

    full = successful(FULL)
    sources = [name for name in sorted(FAST_SOURCES) if successful(name)]
    if not full and len(sources) == 1:
        required = REQUIRED + FAST_REQUIRED
        lane = "fast"
    elif full and not sources:
        required = REQUIRED
        lane = "full"
    else:
        raise ValueError("missing or ambiguous original Full/Fast source evidence")
    for name in required:
        if not successful(name):
            raise ValueError("missing successful original deployment gate: " + name)
    rows = artifacts.get("artifacts")
    if not isinstance(rows, list) or artifacts.get("total_count") != len(rows) or len(rows) >= 100:
        raise ValueError("incomplete original qualification artifact inventory")
    matches = [a for a in rows if a.get("name") == f"mid-data-qualification-{run_id}-{attempt}"]
    if len(matches) != 1:
        raise ValueError("missing or ambiguous original qualification artifact")
    artifact = matches[0]
    linked = artifact.get("workflow_run") or {}
    if (not positive(artifact.get("id")) or artifact.get("expired") is not False
            or not DIGEST.fullmatch(str(artifact.get("digest", "")))
            or linked.get("id") != run_id or linked.get("repository_id") != REPOSITORY_ID
            or linked.get("head_repository_id") != REPOSITORY_ID
            or linked.get("head_branch") != "main" or linked.get("head_sha") != head_sha):
        raise ValueError("original immutable artifact identity differs")
    return {"artifact_id": artifact["id"], "lane": lane,
            "original_run_id": run_id, "original_attempt": attempt,
            "source_sha": head_sha, "digest": artifact["digest"],
            "publicationAuthorized": False, "deploymentRepeated": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--original-id", type=int, required=True)
    parser.add_argument("--run", type=Path, required=True)
    parser.add_argument("--jobs", type=Path, required=True)
    parser.add_argument("--artifacts", type=Path, required=True)
    parser.add_argument("--final-run", type=Path, required=True)
    parser.add_argument("--github-output", type=Path, required=True)
    args = parser.parse_args()
    run, jobs, artifacts, final = [json.loads(p.read_bytes()) for p in
                                     (args.run, args.jobs, args.artifacts, args.final_run)]
    result = select_original(run, jobs, artifacts, final, args.original_id)
    subprocess.run(["git", "merge-base", "--is-ancestor", result["source_sha"], "HEAD"], check=True)
    with args.github_output.open("a", encoding="utf-8") as output:
        output.write(f"artifact_id={result['artifact_id']}\n")
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()

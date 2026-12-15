"""Read-only, immutable Git-tree science/admission dependency observation.

The explicit partitions describe potential independent lifecycle boundaries.
They DO NOT replace prepared_snapshot.compatibility(), publisher authority,
native science admission or any production signature/decoder/freshness gate.
An independently qualified protected source and consumer policy are required
before selecting a different producer or publishing data.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
from collections import defaultdict
from pathlib import Path

SHA = re.compile(r"[0-9a-f]{40}\Z")
MODES = {"040000": "tree", "100644": "blob", "100755": "blob",
         "120000": "blob", "160000": "commit"}
# A deliberately closed partition of application publisher/consumer-side code.
# All new RUC runtime tools are scientific by default until reviewed. A change
# in *any* of these paths also changes the full observed projection.
ADMISSION_TOOLS = frozenset({
    "tools/ruc/independent_fast_oidc.mjs",
    "tools/ruc/independent_publisher_authority.mjs",
    "tools/ruc/install_fast_pages.py",
    "tools/ruc/publisher_authority_policy.mjs",
    "tools/ruc/publisher_profile_git.mjs",
    "tools/ruc/resolve_fast_pages_base.py",
    "tools/ruc/verify_independent_fast.mjs",
})
REQUIRED = frozenset({
    "src/forecastFusion.ts",
    "ci/github/workflows/mid-ruc-preprocess.yml",
    "MID_DWD_RUC_PIPELINE_CONTRACT.md",
    "package-lock.json",
})


def canonical(value):
    return json.dumps(value, ensure_ascii=True, sort_keys=True,
                      separators=(",", ":"), allow_nan=False).encode("ascii")


def sha256(value):
    return hashlib.sha256(canonical(value)).hexdigest()


def git_object(kind, raw):
    return hashlib.sha1(f"{kind} {len(raw)}\0".encode("ascii") + raw).hexdigest()


def tree_id(entries):
    ordered = sorted(entries, key=lambda x: x[0].encode("utf-8") +
                     (b"/" if x[1] == "040000" else b""))
    return git_object("tree", b"".join(
        mode.lstrip("0").encode("ascii") + b" " + name.encode("utf-8") +
        b"\0" + bytes.fromhex(sha) for name, mode, sha in ordered))


def verify_recursive_tree(document, expected_tree):
    """Authenticate complete recursive Git tree metadata against its exact root."""
    if not SHA.fullmatch(str(expected_tree)) or not isinstance(document, dict):
        raise ValueError("SCIENCE_TREE_IDENTITY")
    if document.get("sha") != expected_tree or document.get("truncated") is not False:
        raise ValueError("SCIENCE_TREE_TRUNCATED_OR_IDENTITY")
    entries = document.get("tree")
    if not isinstance(entries, list) or not entries or len(entries) > 100_000:
        raise ValueError("SCIENCE_TREE_INVENTORY")
    rows, children = {}, defaultdict(list)
    for entry in entries:
        if not isinstance(entry, dict):
            raise ValueError("SCIENCE_TREE_ENTRY")
        path, mode, kind, sha = (entry.get(k) for k in ("path", "mode", "type", "sha"))
        if (not isinstance(path, str) or not path or len(path) > 4096 or
                any(ord(c) < 32 or ord(c) == 127 for c in path) or
                "\\" in path or any(n in ("", ".", "..") for n in path.split("/")) or
                path in rows or MODES.get(mode) != kind or not SHA.fullmatch(str(sha))):
            raise ValueError("SCIENCE_TREE_ENTRY")
        rows[path] = (mode, kind, sha)
        parent, _, name = path.rpartition("/")
        children[parent].append((name, mode, sha))
    for parent in children:
        if parent and (parent not in rows or rows[parent][1] != "tree"):
            raise ValueError("SCIENCE_TREE_PARENT")
    for path, (mode, kind, sha) in rows.items():
        if kind == "tree" and tree_id(children[path]) != sha:
            raise ValueError("SCIENCE_TREE_SUBTREE_HASH")
    if tree_id(children[""]) != expected_tree:
        raise ValueError("SCIENCE_TREE_ROOT_HASH")
    return rows


def partition(path):
    if path in REQUIRED:
        return "science"
    if re.fullmatch(r"worker-src/[^/]+\.js", path):
        return "consumerAdmission"
    if re.fullmatch(r"src/ruc[^/]*\.ts", path):
        return "science"
    if re.fullmatch(r"tools/ruc/requirements[^/]*\.txt", path):
        return "science"
    if re.fullmatch(r"tools/ruc/[^/]+\.(?:py|mjs)", path):
        filename = path.rsplit("/", 1)[1]
        if filename.startswith("test_") or filename == "ruc_p3_native_log_audit.py":
            return None  # matches existing compatibility's test/audit scope only
        return "consumerAdmission" if path in ADMISSION_TOOLS else "science"
    return None


def inspect(document, *, expected_tree, source_sha):
    if not SHA.fullmatch(str(source_sha)):
        raise ValueError("SCIENCE_SOURCE_SHA")
    rows = verify_recursive_tree(document, expected_tree)
    if not REQUIRED.issubset(rows):
        raise ValueError("SCIENCE_REQUIRED_PATH")
    groups = {"science": [], "consumerAdmission": []}
    for path, (mode, kind, sha) in sorted(rows.items()):
        group = partition(path)
        if group is None:
            continue
        if mode not in ("100644", "100755") or kind != "blob":
            raise ValueError("SCIENCE_NON_REGULAR_RUNTIME_PATH")
        groups[group].append({"path": path, "mode": mode, "blobSha": sha})
    if not all(groups.values()):
        raise ValueError("SCIENCE_PROJECTION_MISSING")
    return {
        "schema": "mid.data.science-projection-observation.v1",
        "sourceRepository": "MeteoMartini/MID",
        "sourceSha": source_sha,
        "treeSha": expected_tree,
        "scienceProjectionSha256": sha256(groups["science"]),
        "consumerAdmissionProjectionSha256": sha256(groups["consumerAdmission"]),
        "rawUnionProjectionSha256": sha256(groups),
        "partitions": groups,
        "qualificationOnly": True,
        "releaseAuthorized": False,
        "scienceAuthorityActivated": False,
        "compatibilityAuthorized": False,
        "legacyCompatibilityReplacement": False,
    }


def compare(first, second):
    keys = ("science", "consumerAdmission")
    for report in (first, second):
        if (not isinstance(report, dict) or
                report.get("schema") != "mid.data.science-projection-observation.v1" or
                report.get("sourceRepository") != "MeteoMartini/MID" or
                not SHA.fullmatch(str(report.get("sourceSha"))) or
                not SHA.fullmatch(str(report.get("treeSha"))) or
                report.get("qualificationOnly") is not True or
                any(report.get(k) is not False for k in (
                    "releaseAuthorized", "scienceAuthorityActivated",
                    "compatibilityAuthorized", "legacyCompatibilityReplacement"))):
            raise ValueError("SCIENCE_REPORT_INVALID")
        groups = report.get("partitions")
        if not isinstance(groups, dict) or set(groups) != set(keys):
            raise ValueError("SCIENCE_REPORT_INVALID")
        for key in keys:
            rows = groups[key]
            if not isinstance(rows, list) or not rows:
                raise ValueError("SCIENCE_REPORT_INVALID")
            paths = []
            for row in rows:
                if (not isinstance(row, dict) or set(row) != {"path", "mode", "blobSha"} or
                        not isinstance(row["path"], str) or partition(row["path"]) != key or
                        row["mode"] not in ("100644", "100755") or
                        not SHA.fullmatch(str(row["blobSha"]))):
                    raise ValueError("SCIENCE_REPORT_INVALID")
                paths.append(row["path"])
            if paths != sorted(set(paths)) or sha256(rows) != report.get(key+"ProjectionSha256"):
                raise ValueError("SCIENCE_REPORT_INVALID")
        if sha256(groups) != report.get("rawUnionProjectionSha256"):
            raise ValueError("SCIENCE_REPORT_INVALID")
    changed = {}
    for key in keys:
        left = {x["path"]: x for x in first["partitions"][key]}
        right = {x["path"]: x for x in second["partitions"][key]}
        changed[key] = sorted(p for p in set(left) | set(right)
                              if left.get(p) != right.get(p))
    return {"schema": "mid.data.science-projection-delta.v1",
            "source": first["sourceSha"], "candidate": second["sourceSha"],
            "scienceChanges": changed["science"],
            "consumerAdmissionChanges": changed["consumerAdmission"],
            "qualificationOnly": True, "compatibilityAuthorized": False,
            "releaseAuthorized": False, "scienceAuthorityActivated": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-sha", required=True)
    parser.add_argument("--tree-sha", required=True)
    parser.add_argument("tree_json", type=Path)
    args = parser.parse_args()
    # Caller must independently verify repository commit->tree, not a file's claim.
    tree = json.loads(args.tree_json.read_text(encoding="utf-8"))
    print(json.dumps(inspect(tree, expected_tree=args.tree_sha,
                             source_sha=args.source_sha), indent=2, sort_keys=True))


if __name__ == "__main__":
    main()

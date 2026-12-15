import copy
import unittest
from collections import defaultdict
from science_projection import git_object, tree_id, inspect, compare

SOURCE = "1" * 40
CANDIDATE = "2" * 40
BASE = {
    "src/forecastFusion.ts": b"physical fields",
    "ci/github/workflows/mid-ruc-preprocess.yml": b"original workflow",
    "MID_DWD_RUC_PIPELINE_CONTRACT.md": b"original contract",
    "package-lock.json": b"exact dependency lock",
    "tools/ruc/prepared_snapshot.py": b"physical runtime",
    "tools/ruc/requirements-pages.txt": b"dependencies",
    "tools/ruc/install_fast_pages.py": b"publisher admission",
    "tools/ruc/test_install_fast_pages.py": b"test",
    "worker-src/00-core-observations.js": b"reader",
    "README.md": b"other",
}


def tree(files, modes=None):
    rows = {}
    for path, content in files.items():
        mode = (modes or {}).get(path, "100644")
        rows[path] = (mode, "blob", git_object("blob", content))
    directories = {p.rpartition("/")[0] for p in rows} - {""}
    for path in list(directories):
        while "/" in path:
            path = path.rpartition("/")[0]
            directories.add(path)
    for path in sorted(directories, key=lambda p: -p.count("/")):
        children = [(p.rpartition("/")[2], v[0], v[2])
                    for p, v in rows.items() if p.rpartition("/")[0] == path]
        rows[path] = ("040000", "tree", tree_id(children))
    root = tree_id([(p, v[0], v[2]) for p, v in rows.items() if "/" not in p])
    return {"sha": root, "truncated": False, "tree": [
        {"path": p, "mode": v[0], "type": v[1], "sha": v[2]}
        for p, v in rows.items()]}


def observed(files, revision=SOURCE, modes=None):
    doc = tree(files, modes)
    return inspect(doc, expected_tree=doc["sha"], source_sha=revision)


class ProjectionTests(unittest.TestCase):
    def test_authority_rotation_is_separate_but_not_ignored(self):
        old = observed(BASE)
        new = observed({**BASE, "tools/ruc/install_fast_pages.py": b"new profile",
                        "tools/ruc/publisher_authority_policy.mjs": b"new proof"},
                       CANDIDATE)
        self.assertEqual(old["scienceProjectionSha256"], new["scienceProjectionSha256"])
        self.assertNotEqual(old["consumerAdmissionProjectionSha256"],
                            new["consumerAdmissionProjectionSha256"])
        self.assertNotEqual(old["rawUnionProjectionSha256"], new["rawUnionProjectionSha256"])
        delta = compare(old, new)
        self.assertEqual(delta["scienceChanges"], [])
        self.assertEqual(delta["consumerAdmissionChanges"], [
            "tools/ruc/install_fast_pages.py", "tools/ruc/publisher_authority_policy.mjs"])
        for flag in ("compatibilityAuthorized", "releaseAuthorized", "scienceAuthorityActivated"):
            self.assertIs(delta[flag], False)

    def test_unknown_new_runtime_fail_closed_in_science_projection(self):
        old = observed(BASE)
        new = observed({**BASE, "tools/ruc/new_field.py": b"additional semantics"}, CANDIDATE)
        self.assertNotEqual(old["scienceProjectionSha256"], new["scienceProjectionSha256"])
        self.assertEqual(compare(old, new)["scienceChanges"], ["tools/ruc/new_field.py"])

    def test_all_science_dependencies_are_observed(self):
        for path in ("src/forecastFusion.ts", "ci/github/workflows/mid-ruc-preprocess.yml",
                     "MID_DWD_RUC_PIPELINE_CONTRACT.md", "package-lock.json",
                     "tools/ruc/prepared_snapshot.py", "tools/ruc/requirements-pages.txt"):
            with self.subTest(path=path):
                self.assertNotEqual(observed(BASE)["scienceProjectionSha256"],
                                    observed({**BASE, path: b"changed"})["scienceProjectionSha256"])

    def test_reader_change_not_authorized(self):
        old = observed(BASE)
        new = observed({**BASE, "worker-src/00-core-observations.js": b"new reader"})
        self.assertEqual(compare(old, new)["consumerAdmissionChanges"],
                         ["worker-src/00-core-observations.js"])
        self.assertFalse(new["compatibilityAuthorized"])

    def test_test_only_and_unrelated_paths_are_not_runtime_relabel(self):
        old = observed(BASE)
        new = observed({**BASE, "README.md": b"new docs",
                        "tools/ruc/test_install_fast_pages.py": b"more tests"})
        self.assertNotEqual(old["treeSha"], new["treeSha"])
        self.assertEqual(old["rawUnionProjectionSha256"], new["rawUnionProjectionSha256"])
        self.assertFalse(new["legacyCompatibilityReplacement"])

    def test_required_and_regular_files(self):
        missing = dict(BASE)
        del missing["package-lock.json"]
        with self.assertRaisesRegex(ValueError, "SCIENCE_REQUIRED_PATH"):
            observed(missing)
        with self.assertRaisesRegex(ValueError, "SCIENCE_NON_REGULAR_RUNTIME_PATH"):
            observed(BASE, modes={"tools/ruc/prepared_snapshot.py": "120000"})

    def test_invalid_full_tree_fail_closed(self):
        doc = tree(BASE)
        cases = []
        changed = copy.deepcopy(doc); changed["truncated"] = True; cases.append(changed)
        changed = copy.deepcopy(doc); changed["tree"].pop(); cases.append(changed)
        changed = copy.deepcopy(doc); changed["tree"].append(changed["tree"][0]); cases.append(changed)
        changed = copy.deepcopy(doc); changed["tree"][0]["sha"] = "0"*40; cases.append(changed)
        changed = copy.deepcopy(doc); changed["tree"][0]["path"] = "../escape"; cases.append(changed)
        changed = copy.deepcopy(doc); changed["tree"][0]["mode"] = "160000"; cases.append(changed)
        for obj in cases:
            with self.subTest(obj=obj["tree"][0]):
                with self.assertRaisesRegex(ValueError, "SCIENCE_TREE"):
                    inspect(obj, expected_tree=doc["sha"], source_sha=SOURCE)

    def test_authorization_and_source_identity_not_inferred(self):
        doc = tree(BASE)
        with self.assertRaisesRegex(ValueError, "SCIENCE_SOURCE_SHA"):
            inspect(doc, expected_tree=doc["sha"], source_sha="main")
        with self.assertRaisesRegex(ValueError, "SCIENCE_TREE_TRUNCATED_OR_IDENTITY"):
            inspect(doc, expected_tree="0"*40, source_sha=SOURCE)
        older = observed(BASE)
        forged = {**older, "compatibilityAuthorized": True}
        with self.assertRaisesRegex(ValueError, "SCIENCE_REPORT_INVALID"):
            compare(older, forged)
        corrupted = copy.deepcopy(older)
        corrupted["partitions"]["science"][0]["blobSha"] = "0"*40
        with self.assertRaisesRegex(ValueError, "SCIENCE_REPORT_INVALID"):
            compare(older, corrupted)


if __name__ == "__main__":
    unittest.main()

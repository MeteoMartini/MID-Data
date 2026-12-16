"""Original Full/Fast recovery admission, historical label parity and fail-closed cases."""
from copy import deepcopy
from pathlib import Path
import unittest

from verify_publication_origin import (
    REPOSITORY, REPOSITORY_ID, WORKFLOW, FULL, FAST_SOURCES, FAST_REQUIRED,
    REQUIRED, READBACK_FAILURES, select_original,
)

ROOT = Path(__file__).resolve().parents[1]
CURRENT = "Native Fast from independent immutable science without application build"
LEGACY = "Native Fast from promoted original MID science without application build"
ROLLBACK = "Independently verify original rollback issuer before current re-admission"


def step(name, conclusion="success"):
    return {"name": name, "status": "completed", "conclusion": conclusion}


class OriginalPublicationTest(unittest.TestCase):
    def setUp(self):
        own = {"id": REPOSITORY_ID, "full_name": REPOSITORY}
        self.run = {"id": 42, "run_attempt": 2, "repository": own, "head_repository": own,
                    "head_sha": "a" * 40, "head_branch": "main", "event": "workflow_dispatch",
                    "path": WORKFLOW, "status": "completed", "conclusion": "success"}
        self.final = deepcopy(self.run)
        self.job = {"id": 8, "run_id": 42, "run_attempt": 2, "head_sha": "a" * 40,
                    "name": "data", "status": "completed", "conclusion": "success"}
        self.jobs = {"total_count": 1, "jobs": [self.job]}
        self.artifact = {"id": 99, "name": "mid-data-qualification-42-2", "expired": False,
                         "digest": "sha256:" + "b" * 64, "workflow_run": {
                             "id": 42, "repository_id": REPOSITORY_ID,
                             "head_repository_id": REPOSITORY_ID, "head_branch": "main",
                             "head_sha": "a" * 40}}
        self.artifacts = {"total_count": 1, "artifacts": [self.artifact]}
        self.fast(CURRENT)

    def fast(self, source):
        self.job["steps"] = [step(x) for x in (*REQUIRED, *FAST_REQUIRED, source)]

    def select(self):
        return select_original(self.run, self.jobs, self.artifacts, self.final, 42)

    def test_exact_current_and_legacy_fast_and_original_rollback(self):
        publish = (ROOT / ".github/workflows/publish.yml").read_text()
        self.assertIn("name: " + CURRENT, publish)
        self.assertIn("name: " + ROLLBACK, publish)
        self.assertEqual(FAST_SOURCES, frozenset({CURRENT, LEGACY, ROLLBACK}))
        for label in (CURRENT, LEGACY, ROLLBACK):
            with self.subTest(label=label):
                self.fast(label)
                r = self.select()
                self.assertEqual(r["lane"], "fast")
                self.assertEqual(r["artifact_id"], 99)
                self.assertFalse(r["publicationAuthorized"])
                self.assertFalse(r["deploymentRepeated"])

    def test_full_path_unchanged(self):
        self.job["steps"] = [step(x) for x in (*REQUIRED, FULL)]
        self.assertEqual(self.select()["lane"], "full")

    def test_ambiguous_or_unqualified_source_denied(self):
        for label in (LEGACY, FULL):
            self.fast(CURRENT)
            self.job["steps"].append(step(label))
            with self.assertRaisesRegex(ValueError, "ambiguous"):
                self.select()
        self.fast("unreviewed potential source")
        with self.assertRaisesRegex(ValueError, "ambiguous"):
            self.select()

    def test_only_exact_post_deploy_readback_failure_recoverable(self):
        self.run["conclusion"] = self.final["conclusion"] = self.job["conclusion"] = "failure"
        for label in READBACK_FAILURES:
            self.fast(CURRENT)
            self.job["steps"].append(step(label, "failure"))
            self.assertEqual(self.select()["artifact_id"], 99)
        self.fast(CURRENT)
        self.job["steps"].append(step("Untrusted failed gate", "failure"))
        with self.assertRaisesRegex(ValueError, "production gate failed"):
            self.select()

    def test_failed_or_missing_original_deployment_gate_denied(self):
        self.job["steps"] = [s for s in self.job["steps"] if s["name"] != REQUIRED[-1]]
        with self.assertRaisesRegex(ValueError, "missing successful"):
            self.select()

    def test_attempt_drift_and_foreign_job_denied(self):
        self.final["run_attempt"] = 3
        with self.assertRaisesRegex(ValueError, "attempt changed"):
            self.select()
        self.final["run_attempt"] = 2
        self.job["run_attempt"] = 1
        with self.assertRaisesRegex(ValueError, "original publication attempt"):
            self.select()

    def test_artifact_digest_and_exact_run_binding(self):
        self.artifact["workflow_run"]["id"] = 43
        with self.assertRaisesRegex(ValueError, "artifact identity"):
            self.select()
        self.artifact["workflow_run"]["id"] = 42
        self.artifact["digest"] = "sha256:wrong"
        with self.assertRaisesRegex(ValueError, "artifact identity"):
            self.select()

    def test_workflow_uses_exact_attempt_readback_and_read_only_verifier(self):
        verify = (ROOT / ".github/workflows/verify.yml").read_text()
        self.assertIn("attempts/$attempt/jobs", verify)
        self.assertIn("--final-run final-original.json", verify)
        self.assertIn("tools/verify_publication_origin.py", verify)
        self.assertIn("digest-mismatch: error", verify)
        self.assertNotIn("pages: write", verify)
        self.assertNotIn("actions/deploy-pages@", verify)


if __name__ == "__main__":
    unittest.main()

"""Guard the original pinned browser setup and one shared Data-local caller."""
import hashlib
import json
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
ENTRY = "tools/browser-runtime/scripts/prepare-browser-runtimes.mjs"

class BrowserRuntimeOwnershipTests(unittest.TestCase):
    def test_exact_frozen_origin_blobs(self):
        c = json.loads((ROOT / "contracts/browser-runtime.json").read_text())
        self.assertEqual(c["schema"], "mid.data.browser-runtime.v1")
        self.assertEqual(c["originRepository"], "MeteoMartini/MID")
        self.assertEqual(c["originCommit"], "6c247e2e6770061af0ffb6751fb27f0aed0e8ce4")
        self.assertEqual(c["playwrightVersion"], "1.56.1")
        expected = {
            "tools/browser-runtime/scripts/prepare-browser-runtimes.mjs": "c1f80e8029552fe4a577d31f228a59fadbd9cdfe",
            "tools/browser-runtime/tools/ci/bounded-process.mjs": "9dea4a49e2aa911fdeefe8bdf0e01ed2089fa22b",
            "tools/browser-runtime/tools/ci/browser-runtime-admission.mjs": "d2fa11e0bb40e4c6b63de6e0c1ec40f8e704407a"
        }
        self.assertEqual(c["files"], expected)
        for path, sha in expected.items():
            b = (ROOT / path).read_bytes()
            self.assertEqual(hashlib.sha1(f"blob {len(b)}".encode() + bytes([0]) + b).hexdigest(), sha)

    def test_both_consumers_share_data_owned_runtime(self):
        for name in ("publish.yml", "verify.yml"):
            text = (ROOT / ".github/workflows" / name).read_text()
            self.assertNotIn(".mid/scripts/prepare-browser-runtimes.mjs", text)
            if name == "verify.yml":
                self.assertEqual(text.count("node " + ENTRY), 1)
                self.assertIn("run: node tools/verify_browser.mjs", text)
            else:
                wrapper = (ROOT / "tools/browser_image_runtime.mjs").read_text()
                self.assertEqual(wrapper.count("node " + ENTRY), 1)
                self.assertEqual(wrapper.count("node tools/verify_browser.mjs publication.json"), 1)
                self.assertEqual(text.count("run: node tools/browser_image_runtime.mjs prepare"), 1)
                self.assertEqual(text.count("run: node tools/browser_image_runtime.mjs verify"), 1)
                self.assertIn("timeout-minutes: 10", text)
                self.assertIn("timeout-minutes: 5", text)
                self.assertIn("path: browser-proof.json", text)

if __name__ == "__main__":
    unittest.main()

"""Static qualification of the unactivated, read-only D2 authority caller."""
from pathlib import Path
import re
import unittest

class D2CallerTests(unittest.TestCase):
    def test_exact_pinned_signer_manual_scope_and_least_privilege(self):
        path=Path(__file__).resolve().parents[1]/'.github/workflows/mid-d2-data-approval.yml'
        w=path.read_text()
        self.assertIn('on:\n  workflow_dispatch:',w)
        self.assertNotIn('  schedule:',w)
        self.assertNotIn('  push:',w)
        self.assertNotIn('  pull_request:',w)
        self.assertIn('name: D2 authority',w)
        self.assertIn("github.ref == 'refs/heads/main'",w)
        self.assertIn('inputs.expected_publisher_sha == github.sha',w)
        self.assertIn('expected_publisher_sha: ${{ inputs.expected_publisher_sha }}',w)
        self.assertEqual(re.findall(r'uses: ([^\s]+)',w),[
            'MeteoMartini/MID/.github/workflows/mid-d2-data-authority.yml@c41f9220328fdd982cc0a5b170076db80bbf7e1c'])
        self.assertNotIn('secrets: inherit',w)
        self.assertNotIn('contents: write',w)
        self.assertNotIn('pages: write',w)
        self.assertNotIn('deploy-pages',w)
        self.assertNotIn('actions: write',w)

if __name__=='__main__':
    unittest.main()

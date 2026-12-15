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

    def test_existing_full_consumer_uses_exact_promoted_policy_and_no_new_schedule(self):
        root=Path(__file__).resolve().parents[1]
        w=(root/'.github/workflows/produce.yml').read_text()
        self.assertEqual(re.findall(r"    - cron: '([^']+)'",w),['11 * * * *','41 * * * *','13,43 * * * *','28,58 * * * *'])
        prepare=w.split('  prepare:\n',1)[1].split('  fast:\n',1)[0].split('  publish:\n',1)[0]
        self.assertIn('d2_authority_consumer.py select --science-sha "$MID_EXPECTED_SIGNER_SHA" --selection ../d2-selected.json',prepare)
        self.assertIn('d2_authority_consumer.py attach --science-sha "$MID_EXPECTED_SIGNER_SHA" --selection ../d2-selected.json',prepare)
        self.assertIn('repository: ${{ steps.native_d2_approval.outputs.repository }}',prepare)
        self.assertIn('artifact-ids: ${{ steps.native_d2_approval.outputs.artifact_id }}',prepare)
        self.assertIn('run-id: ${{ steps.native_d2_approval.outputs.run_id }}',prepare)
        self.assertIn('digest-mismatch: error',prepare)
        self.assertIn('d2-selected.json',prepare);self.assertIn('d2-native-pages-admission.json',prepare)
        self.assertNotIn('MID_EXPECTED_SIGNER_SHA: ${{ steps.native_d2_approval.outputs.source_sha }}',prepare)
        self.assertNotIn('select_protected_d2_approval.py --source-sha',prepare)
        self.assertNotIn('augment_compressed_native_d2.py --snapshot',prepare)
        self.assertNotIn('attestations: write',prepare)

if __name__=='__main__':
    unittest.main()

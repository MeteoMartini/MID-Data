"""Contract checks for the dormant optional dynamic authority caller."""
from pathlib import Path
import subprocess
import textwrap
import unittest

ROOT=Path(__file__).resolve().parents[1]
SIGNER='26b6dfea910474bbbdb5c2503617700e224a9bd8'

class PublisherAuthorityWorkflow(unittest.TestCase):
    def test_exact_reusable_signer_and_no_publication_from_probe(self):
        p=(ROOT/'.github/workflows/publish.yml').read_text()
        self.assertIn('options: [static, dynamic, probe]',p)
        self.assertIn('probe) test "$PUBLISH" = false',p)
        self.assertIn("uses: MeteoMartini/MID/.github/workflows/mid-data-publisher-authority.yml@"+SIGNER,p)
        self.assertIn("inputs.authority_mode == 'probe' && !inputs.publish",p)
        self.assertIn("inputs.authority_mode == 'static' || (inputs.authority_mode == 'dynamic' && needs.authority.result == 'success')",p)
        self.assertIn('needs: [tests, authority]',p)
        self.assertIn('mid-data-publisher-authority-${{ github.run_id }}-${{ github.run_attempt }}',p)
        self.assertIn('digest-mismatch: error',p)
        self.assertNotIn('\n  schedule:',p)
        self.assertIn("verifyIndependentPublisherAuthority(receipt",p)
        self.assertIn("accepted.profileSha256!==binding.publisherProfileSha256",p)
    def test_original_dynamic_fast_rollback_and_dispatch_fail_closed(self):
        producer=(ROOT/'.github/workflows/produce.yml').read_text()
        script=(ROOT/'tools/build_fast_proof.mjs').read_text()
        rollback=(ROOT/'tools/verify_rollback_proof.mjs').read_text()
        self.assertIn('publisherAuthoritySignerSha=="'+SIGNER+'"',producer)
        self.assertIn('await inspectPublisherAuthority({get,sha:process.env.GITHUB_SHA',producer)
        self.assertIn('authority_mode=static',producer)
        self.assertIn('authority_mode=dynamic',producer)
        self.assertIn('authority_mode=$authority_mode',producer)
        dispatch=producer.split('  dispatch:\n',1)[1].split('        run: |\n',1)[1]
        subprocess.run(['bash','-n'],input=textwrap.dedent(dispatch),text=True,check=True,capture_output=True)
        self.assertIn('if(!accepted||accepted.publisherProfileSha256!==binding.publisherProfileSha256)',script)
        self.assertIn('publisherAuthoritySignerSha:authority.publisherAuthoritySignerSha',script)
        self.assertIn('publisherAuthoritySignerSha:authority.publisherAuthoritySignerSha',rollback)
        self.assertIn("proof.publisherSha!==original.publisher_sha",rollback)
        for f in ['tools/build_fast_proof.mjs','tools/verify_rollback_proof.mjs','tools/cloudflare_watchdog/src/index.js','tools/cloudflare_watchdog/src/publisher-authority.js']:
            subprocess.run(['node','--check',str(ROOT/f)],check=True,capture_output=True)

if __name__=='__main__':unittest.main()

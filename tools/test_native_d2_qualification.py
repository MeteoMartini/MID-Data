import hashlib
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from d2.prepare_originals import prepare
from d2.verify_attestation import verify_signed_release_index, REPOSITORY, SIGNER_WORKFLOW
SHA='a'*40
class DataD2CandidateTests(unittest.TestCase):
    def test_bad_trust_context_never_writes(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); original=root/'original'; original.mkdir(); inv=root/'inventory.json'; inv.write_text('{}')
            env={'GITHUB_REPOSITORY':'MeteoMartini/MID-Data','GITHUB_EVENT_NAME':'workflow_dispatch','GITHUB_REF':'refs/heads/main','GITHUB_REF_PROTECTED':'true','GITHUB_SHA':SHA}
            for change in ({'GITHUB_REPOSITORY':'MeteoMartini/MID'},{'GITHUB_REF_PROTECTED':'false'},{'GITHUB_REF':'refs/heads/chatgpt/foreign'},{'GITHUB_EVENT_NAME':'schedule'},{'GITHUB_SHA':'b'*40}):
                with self.subTest(change=change),patch.dict('os.environ',{**env,**change},clear=True):
                    with self.assertRaisesRegex(ValueError,'Protected main'):
                        prepare(original,inv,root/'output',SHA)
                    self.assertFalse((root/'output').exists())
    def test_exact_data_source_bundle_and_signed_subject(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); i=root/'index.json'; b=root/'bundle.json'; b.write_text('{}')
            i.write_text(json.dumps({'schema':'mid.icon-d2.native-fields.v2','productionApproved':True,'sourceApprovalCommitSha':SHA}))
            digest=hashlib.sha256(i.read_bytes()).hexdigest()
            proof=[{'verificationResult':{'statement':{'predicateType':'https://slsa.dev/provenance/v1','subject':[{'digest':{'sha256':digest}}]}}}]
            def runner(cmd,**kwargs):
                self.assertEqual(cmd[cmd.index('--repo')+1],REPOSITORY)
                self.assertEqual(REPOSITORY,'MeteoMartini/MID-Data')
                self.assertEqual(cmd[cmd.index('--signer-workflow')+1],SIGNER_WORKFLOW)
                self.assertEqual(cmd[cmd.index('--source-digest')+1],SHA)
                self.assertEqual(cmd[cmd.index('--bundle')+1],str(b))
                self.assertIn('--deny-self-hosted-runners',cmd)
                return SimpleNamespace(stdout=json.dumps(proof))
            self.assertEqual(verify_signed_release_index(i,SHA,bundle_file=b,runner=runner),digest)
            with self.assertRaises(ValueError): verify_signed_release_index(i,'b'*40,bundle_file=b,runner=runner)
            with self.assertRaises(ValueError): verify_signed_release_index(i,SHA,bundle_file=root/'missing',runner=runner)
            proof[0]['verificationResult']['statement']['subject'][0]['digest']['sha256']='b'*64
            with self.assertRaises(ValueError): verify_signed_release_index(i,SHA,bundle_file=b,runner=runner)

    def test_candidate_workflow_is_manual_and_not_a_publisher(self):
        root=Path(__file__).resolve().parents[1]
        contract=json.loads((root/'contracts/d2-candidate.json').read_text())
        self.assertIs(contract['qualificationOnly'],True)
        self.assertIs(contract['productionAuthority'],False)
        w=(root/contract['workflow']).read_text()
        self.assertIn('  workflow_dispatch:',w)
        self.assertNotIn('\n  schedule:',w)
        self.assertNotIn('actions/deploy-pages',w)
        self.assertNotIn('actions/upload-pages-artifact',w)
        self.assertIn('github.repository == \'MeteoMartini/MID-Data\'',w)
        self.assertIn('github.ref_protected',w)
        self.assertIn('cmp d2-authority-before.json d2-authority-presign.json',w)
        self.assertIn('cmp d2-authority-before.json d2-authority-after.json',w)
        self.assertIn('--deny-self-hosted-runners',w)
        self.assertIn(contract['artifact'],w)

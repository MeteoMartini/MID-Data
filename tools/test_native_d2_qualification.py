import hashlib
import json
from pathlib import Path
import subprocess
import textwrap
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

    def test_exact_input_inventory_is_archived_and_rejected_on_drift(self):
        root=Path(__file__).resolve().parents[1]
        w=(root/'.github/workflows/d2-original-qualification.yml').read_text()
        guard_start='          test -s d2-originals/inventory-input.json\n'
        guard_end='      - name: Archive signed original D2 evidence, not deployed data\n'
        self.assertEqual(w.count(guard_start),1)
        self.assertEqual(w.count(guard_end),1)
        before,archive=w.split(guard_end)
        gate=textwrap.dedent(guard_start+before.split(guard_start)[1])
        self.assertIn('            d2-originals/inventory-input.json\n',archive.split('      - name: Scope notice')[0])
        with tempfile.TemporaryDirectory() as d:
            p=Path(d); (p/'d2-originals').mkdir(); (p/'d2-original-approved').mkdir()
            source=p/'d2-originals/inventory-input.json'
            report=p/'original-dwd-approval-report.json'
            index=p/'d2-original-approved/index.json'
            original=b'{"original":1}\n'; digest=hashlib.sha256(original).hexdigest()
            def write_hashes(report_hash=digest,index_hash=digest):
                report.write_text(json.dumps({'originalInventorySha256':report_hash}))
                index.write_text(json.dumps({'sourceInventorySha256':index_hash}))
            def run():
                return subprocess.run(['bash','-ec',gate],cwd=p,capture_output=True,timeout=10).returncode
            source.write_bytes(original); write_hashes(); self.assertEqual(run(),0)
            source.write_bytes(b'changed'); self.assertNotEqual(run(),0)
            source.write_bytes(original); write_hashes(index_hash='f'*64); self.assertNotEqual(run(),0)
            write_hashes(report_hash='f'*64); self.assertNotEqual(run(),0)
            write_hashes(); source.unlink(); self.assertNotEqual(run(),0)
            target=p/'target'; target.write_bytes(original); source.symlink_to(target); self.assertNotEqual(run(),0)
            source.unlink(); source.write_bytes(b''); empty_hash=hashlib.sha256(b'').hexdigest()
            write_hashes(empty_hash,empty_hash); self.assertNotEqual(run(),0)

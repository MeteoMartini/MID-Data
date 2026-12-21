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
from d2.verify_attestation import verify_signed_release_index, verified_identity, REPOSITORY, SIGNER_WORKFLOW
SHA='a'*40


def original_certificate():
    # Actual GitHub CLI/Fulcio field names from original 50784330007/1.
    workflow='https://github.com/MeteoMartini/MID-Data/.github/workflows/d2-original-qualification.yml@refs/heads/main'
    return {
        'issuer':'https://token.actions.githubusercontent.com',
        'sourceRepositoryURI':'https://github.com/MeteoMartini/MID-Data',
        'sourceRepositoryIdentifier':'1495237160',
        'sourceRepositoryOwnerIdentifier':'75040651',
        'sourceRepositoryDigest':SHA,
        'sourceRepositoryRef':'refs/heads/main',
        'buildSignerURI':workflow,
        'buildSignerDigest':SHA,
        'subjectAlternativeName':workflow,
        'runnerEnvironment':'github-hosted',
        'buildTrigger':'workflow_dispatch',
        'runInvocationURI':'https://github.com/MeteoMartini/MID-Data/actions/runs/123/attempts/2',
    }


def verified_row(digest):
    return {'verificationResult':{
        'signature':{'certificate':original_certificate()},
        'statement':{'predicateType':'https://slsa.dev/provenance/v1',
                     'subject':[{'digest':{'sha256':digest}}]},
    }}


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
            proof=[verified_row(digest)]
            def runner(cmd,**kwargs):
                self.assertEqual(cmd[cmd.index('--repo')+1],REPOSITORY)
                self.assertEqual(REPOSITORY,'MeteoMartini/MID-Data')
                self.assertEqual(cmd[cmd.index('--signer-workflow')+1],SIGNER_WORKFLOW)
                self.assertEqual(cmd[cmd.index('--source-digest')+1],SHA)
                self.assertEqual(cmd[cmd.index('--signer-digest')+1],SHA)
                self.assertEqual(cmd[cmd.index('--source-ref')+1],'refs/heads/main')
                self.assertEqual(cmd[cmd.index('--bundle')+1],str(b))
                self.assertIn('--deny-self-hosted-runners',cmd)
                return SimpleNamespace(stdout=json.dumps(proof))
            self.assertEqual(verify_signed_release_index(i,SHA,bundle_file=b,run_id=123,run_attempt=2,runner=runner),digest)
            with self.assertRaises(ValueError): verify_signed_release_index(i,'b'*40,bundle_file=b,run_id=123,run_attempt=2,runner=runner)
            with self.assertRaises(ValueError): verify_signed_release_index(i,SHA,bundle_file=root/'missing',run_id=123,run_attempt=2,runner=runner)
            proof[0]['verificationResult']['statement']['subject'][0]['digest']['sha256']='b'*64
            with self.assertRaises(ValueError): verify_signed_release_index(i,SHA,bundle_file=b,run_id=123,run_attempt=2,runner=runner)

    def test_signed_certificate_extensions_are_mandatory(self):
        digest='c'*64
        self.assertTrue(verified_identity(verified_row(digest),digest,SHA,123,2))
        for key in original_certificate():
            row=verified_row(digest)
            del row['verificationResult']['signature']['certificate'][key]
            with self.subTest(missing=key):
                self.assertFalse(verified_identity(row,digest,SHA,123,2))

    def test_foreign_immutable_ids_source_and_original_execution_are_rejected(self):
        mutations={
            'issuer':'https://foreign.example',
            'sourceRepositoryURI':'https://github.com/MeteoMartini/MID',
            'sourceRepositoryIdentifier':'1495237161',
            'sourceRepositoryOwnerIdentifier':'75040652',
            'sourceRepositoryDigest':'b'*40,
            'sourceRepositoryRef':'refs/heads/chatgpt/foreign',
            'buildSignerURI':'https://github.com/MeteoMartini/MID/.github/workflows/d2-original-qualification.yml@refs/heads/main',
            'buildSignerDigest':'b'*40,
            'subjectAlternativeName':'https://github.com/MeteoMartini/MID-Data/.github/workflows/other.yml@refs/heads/main',
            'runnerEnvironment':'self-hosted',
            'buildTrigger':'pull_request',
            'runInvocationURI':'https://github.com/MeteoMartini/MID-Data/actions/runs/123/attempts/1',
        }
        for key,value in mutations.items():
            row=verified_row('c'*64)
            row['verificationResult']['signature']['certificate'][key]=value
            with self.subTest(changed=key):
                self.assertFalse(verified_identity(row,'c'*64,SHA,123,2))
        for invocation in (
            'https://github.com/MeteoMartini/MID-Data/actions/runs/124/attempts/2',
            'https://github.com/MeteoMartini/MID-Data/actions/runs/123/attempts/2?extra=1',
            'https://github.com/foreign/MID-Data/actions/runs/123/attempts/2',
        ):
            row=verified_row('c'*64)
            row['verificationResult']['signature']['certificate']['runInvocationURI']=invocation
            self.assertFalse(verified_identity(row,'c'*64,SHA,123,2))

    def test_mutable_predicate_cannot_supply_signed_certificate_identity(self):
        row=verified_row('c'*64)
        certificate=row['verificationResult']['signature'].pop('certificate')
        row['verificationResult']['statement']['predicate']={
            'certificate':certificate,
            'buildDefinition':{'internalParameters':{'github':{
                'repository_id':'1495237160','repository_owner_id':'75040651'}}},
            'runDetails':{'metadata':{'invocationId':certificate['runInvocationURI']}},
        }
        self.assertFalse(verified_identity(row,'c'*64,SHA,123,2))

    def test_certificate_and_subject_must_belong_to_same_verified_row(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);index=root/'index.json';bundle=root/'bundle.json';bundle.write_text('{}')
            index.write_text(json.dumps({'schema':'mid.icon-d2.native-fields.v2','productionApproved':True,'sourceApprovalCommitSha':SHA}))
            digest=hashlib.sha256(index.read_bytes()).hexdigest()
            foreign=verified_row(digest)
            foreign['verificationResult']['signature']['certificate']['sourceRepositoryIdentifier']='1'
            proof=[verified_row('b'*64),foreign]
            with self.assertRaisesRegex(ValueError,'certificate'):
                verify_signed_release_index(index,SHA,bundle_file=bundle,run_id=123,run_attempt=2,
                    runner=lambda *a,**kw:SimpleNamespace(stdout=json.dumps(proof)))

    def test_invalid_expected_run_attempt_stops_before_cli(self):
        runner=lambda *a,**kw:self.fail('CLI must not run without an exact original identity')
        for invalid in (None,True,False,0,-1,'123',1.0):
            for run,attempt in ((invalid,2),(123,invalid)):
                with self.subTest(run=run,attempt=attempt),self.assertRaisesRegex(ValueError,'run and attempt'):
                    verify_signed_release_index(Path('absent'),SHA,bundle_file=Path('absent'),
                                                run_id=run,run_attempt=attempt,runner=runner)

    def test_malformed_verified_result_fails_closed(self):
        for row in (None,[],{'verificationResult':None},{'verificationResult':[]},
                    {'verificationResult':{'signature':[],'statement':{}}},
                    {'verificationResult':{'signature':{'certificate':[]},'statement':{}}}):
            with self.subTest(row=row):
                self.assertFalse(verified_identity(row,'c'*64,SHA,123,2))
        for value in (None,{},[None], [{'digest':None}]):
            row=verified_row('c'*64);row['verificationResult']['statement']['subject']=value
            self.assertFalse(verified_identity(row,'c'*64,SHA,123,2))

    def test_cli_failure_is_never_replaced_by_a_payload_approval(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);index=root/'index.json';bundle=root/'bundle.json';bundle.write_text('{}')
            index.write_text(json.dumps({'schema':'mid.icon-d2.native-fields.v2','productionApproved':True,'sourceApprovalCommitSha':SHA}))
            with patch('d2.verify_attestation.subprocess.run',side_effect=subprocess.CalledProcessError(1,['gh'])) as run:
                with self.assertRaisesRegex(ValueError,'verification failed'):
                    verify_signed_release_index(index,SHA,bundle_file=bundle,run_id=123,run_attempt=2)
                run.assert_called_once()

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
        self.assertIn("run_id=int(os.environ['GITHUB_RUN_ID'])",w)
        self.assertIn("run_attempt=int(os.environ['GITHUB_RUN_ATTEMPT'])",w)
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

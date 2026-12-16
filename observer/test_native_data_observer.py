#!/usr/bin/env python3
"""Native issuer and real Git protected-source fences; no DWD network."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch, MagicMock

from ruc_e2e_readback import get_json
from ruc_github_observer_collect import collect
from ruc_observer_artifact_bundle import read_artifact
from test_ruc_observer_artifact_bundle import artifact
from test_ruc_github_observer_collect import Reader, run, artifact as gh_artifact, zipped, CUTOFF

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = 'mid-ruc-availability-observer.yml'
REF = 'MeteoMartini/MID-Data/.github/workflows/' + WORKFLOW + '@refs/heads/main'


class NativeTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_foreign_zip_issuer_or_legacy_schema_rejected(self):
        for edits in ({'repository':'MeteoMartini/MID'},
                      {'schema':'mid.ruc.observer-execution.v1'},
                      {'workflowRef':REF.replace('MID-Data','MID')},
                      {'productionSloAuthorized':True}, {'publicationAuthorized':True}):
            with self.subTest(edits=edits), self.assertRaises(ValueError):
                read_artifact(artifact(self.root, edits=edits))

    def test_original_digest_mandatory(self):
        raw = zipped()
        item = gh_artifact(data=raw)
        item.pop('digest')
        with self.assertRaisesRegex(ValueError, 'SHA-256 mismatch'):
            collect(Reader(artifacts={42:[item]}, zips={111:raw}), cutoff_utc=CUTOFF, output_dir=self.root/'report')
        self.assertFalse((self.root/'report').exists())

    def test_foreign_original_api_run_rejected(self):
        for edits in ({'head_repository':{'full_name':'MeteoMartini/MID'}},
                      {'path':'.github/workflows/produce.yml'}):
            with self.subTest(edits=edits), self.assertRaisesRegex(ValueError, 'foreign original'):
                collect(Reader(runs=[run(**edits)]), cutoff_utc=CUTOFF, output_dir=self.root/'report')
        self.assertFalse((self.root/'report').exists())

    def test_actual_readback_redirect_does_not_count(self):
        fake = MagicMock()
        fake.__enter__.return_value = fake
        fake.geturl.return_value = 'https://other.invalid/latest.json'
        with patch('urllib.request.urlopen', return_value=fake):
            with self.assertRaisesRegex(ValueError,'redirect'):
                get_json('https://meteomartini.github.io/MID-Data/latest.json')

    def test_exact_transferred_schedules_no_write_or_app_checkout(self):
        expected={WORKFLOW:'3,18,33,48 * * * *',
                  'mid-ruc-observer-evidence-archive.yml':'27 5 * * *'}
        transferred=[]
        for name,cron in expected.items():
            workflow=(ROOT/'.github/workflows'/name).read_text()
            event_block=workflow.split('\non:\n',1)[1].split('\npermissions:',1)[0]
            actual=[line for line in event_block.splitlines()
                    if line.strip() and not line.lstrip().startswith('#')]
            manual=['  workflow_dispatch:']
            native=manual+['  schedule:',f"    - cron: '{cron}'"]
            self.assertIn(actual,(manual,native))
            transferred.append(actual==native)
            self.assertNotIn('workflow_run:',workflow)
            self.assertNotIn(': write',workflow)
            self.assertNotIn('repository: MeteoMartini/MID',workflow)
            self.assertIn('ref: ${{ github.sha }}',workflow)
            self.assertIn('github.ref_protected',workflow)
            self.assertIn('persist-credentials: false',workflow)
            self.assertIn('qualify_data_observer.sh',workflow)
        self.assertEqual(transferred,[transferred[0]]*len(expected),
                         'Both original observer schedules must transfer atomically')

    def test_exact_native_git_guard_and_wrong_inputs(self):
        repo=self.root/'repo'
        repo.mkdir()
        def git(*args):
            return subprocess.check_output(['git','-C',str(repo),*args],stderr=subprocess.DEVNULL,text=True).strip()
        git('init','-q')
        git('config','user.name','Native fixture')
        git('config','user.email','fixture@example.invalid')
        (repo/'reader').write_text('immutable')
        git('add','reader')
        git('commit','-qm','fixture')
        sha=git('rev-parse','HEAD')
        binpath=self.root/'bin'
        binpath.mkdir()
        gh=binpath/'gh'
        gh.write_text('#!/bin/sh\nprintf "%s\\n" "$FAKE_MAIN"\n')
        gh.chmod(0o755)
        output=self.root/'output'
        env=dict(os.environ,PATH=str(binpath)+':'+os.environ['PATH'],FAKE_MAIN=sha,
                 GITHUB_SHA=sha, GITHUB_WORKFLOW_SHA=sha,GITHUB_WORKFLOW_REF=REF,
                 GITHUB_REPOSITORY='MeteoMartini/MID-Data',GITHUB_REF='refs/heads/main',
                 GITHUB_REF_PROTECTED='true',GITHUB_EVENT_NAME='workflow_dispatch',
                 GITHUB_OUTPUT=str(output))
        cmd=['bash',str(ROOT/'observer/qualify_data_observer.sh'),WORKFLOW]
        def call(changes):
            output.write_text('')
            p=subprocess.run(cmd,cwd=repo,env=env|changes,capture_output=True,text=True)
            return p.returncode,output.read_text()
        self.assertEqual(call({})[0],0)
        self.assertIn('ready=true',call({})[1])
        for overrides in ({'GITHUB_REPOSITORY':'MeteoMartini/MID'},
                          {'GITHUB_WORKFLOW_SHA':'a'*40},{'FAKE_MAIN':'b'*40},
                          {'GITHUB_REF_PROTECTED':'false'},{'GITHUB_EVENT_NAME':'pull_request'},
                          {'GITHUB_WORKFLOW_REF':REF.replace('main','topic')}):
            with self.subTest(overrides=overrides):
                code, result=call(overrides)
                self.assertNotEqual(code,0)
                self.assertNotIn('ready=true',result)
        (repo/'reader').write_text('dirty')
        self.assertNotEqual(call({})[0],0)


if __name__ == '__main__':
    unittest.main()

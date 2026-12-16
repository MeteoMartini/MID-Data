import json
import pathlib
import subprocess
import tempfile
import unittest
from science_authority import authority, verify


class ImmutableScienceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = pathlib.Path(self.temp.name)
        self.repo = self.root / 'repo'
        self.repo.mkdir()
        self.git('init', '-q')
        (self.repo / 'science.py').write_text('science = 1\n')
        self.git('add', '.')
        self.git('-c','user.name=MID test','-c','user.email=test@example.invalid',
                 'commit','-qm','original immutable science')
        self.pin = {'schema':'mid.data.science-authority.v1','repository':'MeteoMartini/MID',
                    'sourceSha':self.git('rev-parse','HEAD'),
                    'treeSha':self.git('rev-parse','HEAD^{tree}')}
        self.contract = self.root / 'authority.json'
        self.contract.write_text(json.dumps(self.pin))

    def git(self, *args):
        return subprocess.check_output(['git','-C',str(self.repo),*args],text=True).strip()

    def test_exact_identity(self):
        self.assertEqual(verify(self.repo, authority(self.contract)), self.pin)

    def test_unrelated_branch_promotion_does_not_change_pin(self):
        self.git('branch','app-next')
        self.git('checkout','-q','app-next')
        (self.repo/'app-only.txt').write_text('new version')
        self.git('add','.')
        self.git('-c','user.name=MID test','-c','user.email=test@example.invalid','commit','-qm','app changes')
        with self.assertRaises(ValueError):
            verify(self.repo, authority(self.contract))
        self.git('checkout','-q','--detach',self.pin['sourceSha'])
        self.assertEqual(verify(self.repo, authority(self.contract)),self.pin)

    def test_tree_or_dirty_checkout_denied(self):
        wrong = dict(self.pin, treeSha='1'*40)
        with self.assertRaises(ValueError):
            verify(self.repo, wrong)
        (self.repo/'science.py').write_text('science = 2\n')
        with self.assertRaises(ValueError):
            verify(self.repo, self.pin)

    def test_unknown_keys_ref_and_duplicate_denied(self):
        for bad in (dict(self.pin, active=True),
                    dict(self.pin, sourceSha='mid-stable'),
                    dict(self.pin, repository='other/repo')):
            self.contract.write_text(json.dumps(bad))
            with self.assertRaises(ValueError):
                authority(self.contract)
        self.contract.write_text(json.dumps(self.pin)[:-1]+',"sourceSha":"'+self.pin['sourceSha']+'"}')
        with self.assertRaises(ValueError):
            authority(self.contract)

    def test_symlink_denied(self):
        link = self.root / 'link.json'
        link.symlink_to(self.contract)
        with self.assertRaises(ValueError):
            authority(link)

if __name__ == '__main__':
    unittest.main()

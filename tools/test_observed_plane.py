import datetime as dt
import json
from pathlib import Path
import tempfile
import unittest
import urllib.error

import observed_plane as plane
from data_plane import digest

NOW=dt.datetime(2027,1,1,10,30,tzinfo=dt.timezone.utc)


def measurement(run,value=12):
    return json.dumps({'schema':plane.PRODUCT,'kind':'observed','scale':.1,'run':run,'lats':[47.0],'lons':[5.5,5.52],
                       'frames':[{'hours':1,'values':[value,-1]}]}).encode()


class ObservedPlane(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)

    def write(self,name,data):
        path=self.root/name;path.write_bytes(data);return path

    def test_newer_hour_replaces_pointer_and_keeps_one_previous_file(self):
        site=self.root/'site';site.mkdir();names=[]
        for hour in ('07','08','09'):
            raw=measurement(f'2027-01-01T{hour}:50:00+00:00');names.append(digest(raw)+'.json')
            facts=plane.stage(site,self.write('candidate.json',raw),now=NOW)
            self.assertEqual(digest(raw),facts['observedSha256'])
        self.assertEqual(sorted(names[1:]+['latest.json']),sorted(p.name for p in (site/'observed').iterdir()))
        self.assertEqual('2027-01-01T09:50:00+00:00',plane.verify_local(site)['run'])

    def test_older_expired_or_incomplete_measurement_is_not_installed(self):
        site=self.root/'site';site.mkdir()
        plane.stage(site,self.write('a.json',measurement('2027-01-01T08:50:00+00:00')),now=NOW)
        self.assertIsNone(plane.stage(site,self.write('b.json',measurement('2027-01-01T07:50:00+00:00')),now=NOW))
        for bad in (measurement('2027-01-01T05:50:00+00:00'),measurement('2027-01-01T11:50:00+00:00'),
                    measurement('2027-01-01T09:40:00+00:00'),measurement('2027-01-01T09:50:00+00:00').replace(b'12, -1',b'12')):
            with self.assertRaises(ValueError):plane.stage(site,self.write('c.json',bad),now=NOW)
        self.assertEqual('2027-01-01T08:50:00+00:00',plane.verify_local(site)['run'])
        self.assertIsNone(plane.stage(site,self.root/'absent.json',now=NOW))

    def test_full_publication_carries_verified_measurement(self):
        old=self.root/'old';old.mkdir();site=self.root/'new';site.mkdir()
        plane.carry(old,site);self.assertFalse((site/'observed').exists())
        plane.stage(old,self.write('a.json',measurement('2027-01-01T08:50:00+00:00')),now=NOW)
        plane.carry(old,site);self.assertEqual(plane.verify_local(old),plane.verify_local(site))
        (old/plane.verify_local(old)['key']).write_bytes(b'{}')
        with self.assertRaises(ValueError):plane.carry(old,self.root/'other')

    def test_candidate_builds_only_when_due_and_never_raises_on_source_failure(self):
        calls=[]
        def missing(key,limit):raise urllib.error.HTTPError(key,404,'',None,None)
        def build(cmd,**_):calls.append(cmd);Path(cmd[-1]).write_bytes(measurement('2027-01-01T09:50:00+00:00'))
        self.assertTrue(plane.candidate(self.root,self.root/'o.json',now=NOW,fetch=missing,run=build))
        fresh=json.dumps({'schema':plane.SCHEMA,'run':'2027-01-01T09:50:00+00:00','sha256':'a'*64,'key':'observed/'+'a'*64+'.json','bytes':1}).encode()
        self.assertFalse(plane.candidate(self.root,self.root/'o.json',now=NOW,fetch=lambda *_:fresh,run=build))
        self.assertEqual(1,len(calls))
        def broken(cmd,**_):raise OSError('DWD unavailable')
        self.assertFalse(plane.candidate(self.root,self.root/'o.json',now=NOW,fetch=missing,run=broken))

    def test_public_readback_requires_exact_bytes(self):
        site=self.root/'site';site.mkdir()
        facts=plane.stage(site,self.write('a.json',measurement('2027-01-01T08:50:00+00:00')),now=NOW)
        fetch=lambda key,limit:(site/key).read_bytes()
        self.assertEqual(facts['observedSha256'],plane.verify_public(facts,fetch=fetch,sleeper=lambda _:None)['observedSha256'])
        with self.assertRaises(ValueError):plane.verify_public({'observedSha256':'b'*64},fetch=fetch,sleeper=lambda _:None)

    def test_observed_publication_leaves_model_root_untouched(self):
        import os,assemble_site
        from unittest import mock
        (self.root/'baseline-site').mkdir();root=b'{"run":"2027-01-01T06:00:00+00:00"}'
        (self.root/'baseline-site/latest.json').write_bytes(root)
        self.write('observed-candidate.json',measurement('2027-01-01T09:50:00+00:00'))
        old=(root,b'snapshot',json.loads(root));real=plane.stage
        before=os.getcwd();os.chdir(self.root);self.addCleanup(os.chdir,before)
        with mock.patch.object(assemble_site,'baseline',return_value=old),mock.patch.object(assemble_site,'read_public',return_value=root), \
             mock.patch.object(plane,'stage',lambda site,file:real(site,file,now=NOW)):
            assemble_site.assemble('observed')
        facts=json.loads(Path('publication.json').read_bytes())
        self.assertEqual(root,Path('site/latest.json').read_bytes())
        self.assertEqual(facts['rootSha256'],facts['previousRootSha256'])
        self.assertEqual(facts['observedSha256'],plane.verify_local('site')['sha256'])


if __name__=='__main__':unittest.main()

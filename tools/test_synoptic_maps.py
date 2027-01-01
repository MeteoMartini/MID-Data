"""RUC never waits for late maps, and late maps are never mislabelled."""
import hashlib
import io
import json
from pathlib import Path
import sys
import tempfile
import types
import unittest
import zipfile

sys.path.insert(0, str(Path(__file__).parent))
import synoptic_maps as maps

ROOT = Path(__file__).resolve().parents[1]
SHA = 'a' * 40
inventory = types.ModuleType('synoptic_inventory')
inventory.FILENAME_RE = __import__('re').compile(r'(icon-d2|ifs)-\d{3}\.bin')
inventory.all_frames = lambda product: product['frames']


def original(generated, run='2027-01-01T06:00:00+00:00', data=b'field', name='icon-d2-000.bin'):
    frame = {'hour': 0, 'file': name, 'bytes': len(data), 'sha256': hashlib.sha256(data).hexdigest()}
    index = json.dumps({'schema': 'mid.synoptic.fields.v1', 'generatedAt': generated, 'algorithm': 'x',
                        'models': {'icon-d2': {'run': run, 'frames': [frame]}}, 'unavailable': {}}).encode()
    return {'index.json': index, name: data}


def packed(files):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w') as archive:
        for name, data in files.items():
            archive.writestr(name, data)
    return buffer.getvalue()


class Builder:
    """The part of the promoted builder that reads finished maps."""
    BASE = 'https://data.example/'

    def __init__(self, public=None, valid=True):
        self.public, self.valid = public, valid

    def _get(self, url, timeout):
        if self.public is None:
            raise OSError('no public maps')
        name = url.rsplit('/', 1)[1]
        if name == 'latest.json':
            generated = json.loads(self.public['index.json'])['generatedAt']
            return maps.Response(json.dumps({'synopticFields': {'key': 'runs/p/index.json', 'generatedAt': generated}}).encode())
        return maps.Response(self.public[name])

    def restore_cache(self, output):
        try:
            key = self._get(self.BASE + 'latest.json', 1).json()['synopticFields']['key']
            index = self._get(self.BASE + key, 1).json()
            if not self.valid:
                return {}
            output.mkdir(parents=True, exist_ok=True)
            for product in index['models'].values():
                for frame in product['frames']:
                    (output / frame['file']).write_bytes(self._get(self.BASE + 'runs/p/' + frame['file'], 1).content)
            return index['models']
        except OSError:
            return {}

    def build(self, output):
        return self.restore_cache(output)


class Actions:
    def __init__(self, arrives=None, ends=None, files=None, earlier=None):
        self.now, self.arrives, self.ends = 0, arrives, ends
        self.raw = {}
        self.own = self.store(1, files, '2027-01-01T10:20:00Z') if files else None
        self.earlier = self.store(2, earlier, '2027-01-01T09:40:00Z') if earlier else None

    def store(self, run, files, created):
        raw = packed(files)
        self.raw[run * 10] = raw
        return {'id': run * 10, 'name': f'mid-synoptic-maps-{run}-1', 'expired': False, 'size_in_bytes': len(raw),
                'created_at': created, 'digest': 'sha256:' + hashlib.sha256(raw).hexdigest(),
                'workflow_run': {'id': run, 'head_sha': SHA}}

    def get(self, path):
        if path.startswith('actions/workflows/'):
            row = {'path': '.github/workflows/produce.yml', 'head_branch': 'main', 'head_sha': SHA,
                   'head_repository': {'full_name': maps.REPOSITORY}, 'display_title': 'MID native RUC full'}
            return {'workflow_runs': [{**row, 'id': 1, 'created_at': '2027-01-01T10:10:00Z'},
                                      {**row, 'id': 2, 'created_at': '2027-01-01T09:10:00Z'}]}
        if '/jobs?' in path:
            over = self.ends is not None and self.now >= self.ends
            return {'jobs': [{'name': 'maps', 'status': 'completed' if over else 'in_progress'}]}
        row = self.own if path.startswith('actions/runs/1/') else self.earlier
        if row is self.own and (self.arrives is None or self.now < self.arrives):
            row = None
        return {'artifacts': [row] if row else []}

    def sleep(self, seconds):
        self.now += seconds


class SynopticMaps(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.output = Path(folder.name) / 'synoptic-fields'
        sys.modules['synoptic_inventory'] = inventory
        self.addCleanup(sys.modules.pop, 'synoptic_inventory')

    def collect(self, builder, actions):
        return maps.collect(builder, self.output, actions.get, actions.raw.__getitem__, 1, SHA,
                            sleeper=actions.sleep, clock=lambda: actions.now)

    def test_finished_maps_are_taken_without_waiting_and_byte_exact(self):
        new = original('2027-01-01T10:19:00+00:00')
        actions = Actions(arrives=0, ends=0, files=new)
        payload, origin = self.collect(Builder(original('2027-01-01T09:00:00+00:00')), actions)
        self.assertEqual((origin, actions.now), ('this-run', 0))
        self.assertEqual({path.name: path.read_bytes() for path in self.output.iterdir()}, new)

    def test_ruc_waits_a_short_time_then_keeps_the_public_maps_with_their_own_time(self):
        public = original('2027-01-01T09:00:00+00:00')
        actions = Actions(arrives=2000, files=original('2027-01-01T10:19:00+00:00'))
        payload, origin = self.collect(Builder(public), actions)
        self.assertEqual((origin, actions.now), ('earlier', maps.LATE))
        self.assertEqual(payload, json.loads(public['index.json']))
        self.assertEqual(json.loads((self.output / 'index.json').read_bytes()), payload)
        self.assertEqual([path.name for path in self.output.parent.iterdir()], ['synoptic-fields'])

    def test_maps_arriving_within_the_short_wait_are_used(self):
        actions = Actions(arrives=100, files=original('2027-01-01T10:19:00+00:00'))
        _, origin = self.collect(Builder(original('2027-01-01T09:00:00+00:00')), actions)
        self.assertEqual(origin, 'this-run')
        self.assertLess(actions.now, maps.LATE)

    def test_a_failed_maps_job_is_not_waited_for(self):
        actions = Actions(ends=0)
        _, origin = self.collect(Builder(original('2027-01-01T09:00:00+00:00')), actions)
        self.assertEqual((origin, actions.now), ('earlier', 0))

    def test_without_valid_maps_the_original_wait_remains_and_nothing_is_invented(self):
        late = Actions(arrives=1500, files=original('2027-01-01T10:19:00+00:00'))
        self.assertEqual(self.collect(Builder(original('2026-12-30T00:00:00+00:00'), valid=False), late)[1], 'this-run')
        never = Actions()
        self.assertEqual(self.collect(Builder(), never), (None, 'none'))
        self.assertEqual(never.now, maps.MISSING)
        self.assertFalse(self.output.exists())

    def test_an_unpublished_original_replaces_only_older_public_maps(self):
        unpublished = original('2027-01-01T09:39:00+00:00', data=b'newer')
        for generated, expected in (('2027-01-01T09:00:00+00:00', b'newer'), ('2027-01-01T09:39:30+00:00', b'field'),
                                    ('2027-01-01T10:00:00+00:00', b'field')):
            with self.subTest(generated):
                self.collect(Builder(original(generated)), Actions(ends=0, earlier=unpublished))
                self.assertEqual((self.output / 'icon-d2-000.bin').read_bytes(), expected)
                __import__('shutil').rmtree(self.output)

    def test_damaged_or_foreign_artifacts_are_refused(self):
        public = Builder(original('2027-01-01T09:00:00+00:00'))
        files = original('2027-01-01T10:19:00+00:00')
        for name, broken in (('data', {**files, 'icon-d2-000.bin': b'other'}),
                             ('name', original('2027-01-01T10:19:00+00:00', name='../escape.bin'))):
            with self.subTest(name):
                self.assertEqual(self.collect(public, Actions(arrives=0, ends=0, files=broken))[1], 'earlier')
        for key, value in (('digest', 'sha256:' + 'b' * 64), ('workflow_run', {'id': 1, 'head_sha': 'b' * 40}), ('expired', True)):
            with self.subTest(key):
                actions = Actions(arrives=0, ends=0, files=files)
                actions.own[key] = value
                self.assertEqual(self.collect(public, actions)[1], 'earlier')

    def test_the_maps_job_starts_from_the_newest_finished_maps(self):
        actions = Actions(earlier=original('2027-01-01T09:39:00+00:00', data=b'newer'))
        models = maps.build(Builder(original('2027-01-01T09:00:00+00:00')), self.output, actions.get, actions.raw.__getitem__, 1, SHA)
        self.assertEqual(list(models), ['icon-d2'])
        self.assertEqual((self.output / 'icon-d2-000.bin').read_bytes(), b'newer')

    def test_workflow_keeps_ruc_independent_of_the_maps_job(self):
        workflow = (ROOT / '.github/workflows/produce.yml').read_text()
        job = workflow[workflow.index('\n  maps:\n'):workflow.index('\n  prepare:\n')]
        self.assertIn('continue-on-error: true', job)
        self.assertIn('timeout-minutes: 50\n', job)
        self.assertNotIn('write', job.split('steps:')[0])
        self.assertIn('needs: plan\n', workflow[workflow.index('\n  prepare:\n'):][:60])
        self.assertIn('needs: [plan, prepare]', workflow)
        self.assertIn('tools/synoptic_maps.py pages --codec-staging', (ROOT / 'tools/produce_full.sh').read_text())


if __name__ == '__main__':
    unittest.main()

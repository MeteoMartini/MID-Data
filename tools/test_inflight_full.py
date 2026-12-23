"""Duplicate Full calculation: real 22/23 December timelines and fail-open limits."""
import hashlib
import io
import json
import unittest
import zipfile

import inflight_full as gate

SHA = 'a' * 40
NOW = '2026-12-23T00:05:14Z'


def sealed(run='2026-12-22T23:00', run_id=1, attempt=1):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w') as archive:
        archive.writestr('full-seal.json', json.dumps({
            'schema': 'mid.data.full-prepared.v1', 'producer': {'runId': run_id, 'runAttempt': attempt},
            'snapshot': {'run': run}}))
    return buffer.getvalue()


class InflightTest(unittest.TestCase):
    def setUp(self):
        own = {'full_name': 'MeteoMartini/MID-Data'}
        # 51201330361 sealed 23Z; its publication 51204271395 was still running.
        self.producer = {'id': 1, 'run_attempt': 1, 'path': '.github/workflows/produce.yml',
                         'head_branch': 'main', 'head_sha': SHA, 'status': 'completed', 'conclusion': 'success',
                         'display_title': 'MID native RUC full', 'head_repository': own,
                         'created_at': '2026-12-22T23:48:03Z'}
        self.jobs = {'jobs': [{'name': 'dispatch', 'conclusion': 'success',
                               'started_at': '2026-12-23T00:04:40Z', 'completed_at': '2026-12-23T00:04:48Z'}]}
        self.publication = {'id': 9, 'path': '.github/workflows/publish.yml', 'head_branch': 'main',
                            'head_sha': SHA, 'event': 'workflow_dispatch', 'status': 'in_progress',
                            'conclusion': None, 'head_repository': own, 'created_at': '2026-12-23T00:04:47Z'}
        self.raw = sealed()
        self.artifact = {'id': 5, 'name': 'mid-full-calculation-evidence-1-1', 'expired': False,
                         'size_in_bytes': len(self.raw), 'workflow_run': {'id': 1},
                         'digest': 'sha256:' + hashlib.sha256(self.raw).hexdigest()}

    def get(self, path):
        if path.startswith('actions/workflows/produce.yml/runs?'):
            return {'workflow_runs': [self.producer]}
        if path.startswith('actions/workflows/publish.yml/runs?'):
            return {'workflow_runs': [self.publication]}
        return {'actions/runs/1/attempts/1/jobs?per_page=100': self.jobs,
                'actions/runs/1/artifacts?per_page=100': {'artifacts': [self.artifact]},
                'actions/runs/9': self.publication}[path]

    def observe(self, own=2):
        return gate.observe(self.get, lambda _: self.raw, SHA, own, NOW)

    def test_running_publication_names_the_exact_sealed_model_run(self):
        self.assertEqual(self.observe(), {'run': '2026-12-22T23:00', 'publicationRunId': 9})

    def test_no_running_publication_of_this_producer_is_reported(self):
        for target, key, value in (
                (self.publication, 'status', 'completed'),
                (self.publication, 'created_at', '2026-12-23T00:05:01Z'),
                (self.publication, 'head_sha', 'b' * 40),
                (self.producer, 'head_sha', 'b' * 40),
                (self.producer, 'display_title', 'MID native RUC fast'),
                (self.producer, 'id', 2),
                (self.jobs['jobs'][0], 'conclusion', 'skipped')):
            old = target[key]
            target[key] = value
            with self.subTest(key=key, value=value):
                self.assertIsNone(self.observe())
            target[key] = old

    def test_unverifiable_evidence_is_an_error_not_an_observation(self):
        self.artifact['digest'] = 'sha256:' + '0' * 64
        with self.assertRaisesRegex(ValueError, 'evidence'):
            self.observe()
        self.raw = sealed(run_id=7)
        self.artifact.update(digest='sha256:' + hashlib.sha256(self.raw).hexdigest(), size_in_bytes=len(self.raw))
        with self.assertRaisesRegex(ValueError, 'evidence'):
            self.observe()

    def test_only_a_calculation_that_would_repeat_the_sealed_run_waits(self):
        never = lambda _: self.fail('listing must not be read')
        base = {'should_run': 'true', 'published_run': '2026-12-22T22:00', 'dwd_run': '2026-12-22T23:00'}
        seen = {'run': '2026-12-22T23:00', 'publicationRunId': 9}
        self.assertTrue(gate.would_repeat(base, seen, never))
        self.assertFalse(gate.would_repeat(base, None, never))
        self.assertFalse(gate.would_repeat({**base, 'should_run': 'false'}, seen, never))
        self.assertFalse(gate.would_repeat({**base, 'published_run': seen['run']}, seen, never))
        self.assertFalse(gate.would_repeat({**base, 'dwd_run': ''}, seen, never))
        self.assertFalse(gate.would_repeat({**base, 'dwd_run': '2026-12-23T01:00'}, seen, never))
        # 50969436971: 04Z advertised but EPS incomplete, so 03Z was calculated twice.
        newer = {**base, 'dwd_run': '2026-12-23T00:00'}
        self.assertTrue(gate.would_repeat(newer, seen, lambda _: False))
        for listing in (True, None):
            self.assertFalse(gate.would_repeat(newer, seen, lambda _, value=listing: value))

    def test_wait_ends_with_the_publication_and_is_bounded(self):
        states = iter(['queued', 'in_progress', 'completed'])
        delays = []
        def get(_):
            return {**self.publication, 'status': next(states)}
        self.assertTrue(gate.await_publication(get, 9, sleeper=delays.append))
        self.assertEqual(delays, [20, 20])
        delays = []
        self.assertFalse(gate.await_publication(lambda _: self.publication, 9, sleeper=delays.append))
        self.assertEqual(sum(delays), 900)

    def test_producer_reads_the_guard_again_after_waiting_and_fails_open(self):
        text = (gate.ROOT / '.github/workflows/produce.yml').read_text()
        step = text.split('- name: Check public Full freshness before DWD download')[1].split('\n      - name:')[0]
        self.assertLess(step.index('inflight_full.py observe'), step.index('guard "$first"'))
        self.assertIn("|| echo null > \"$RUNNER_TEMP/inflight.json\"", step)
        self.assertRegex(step, r'if python \.\./tools/inflight_full\.py await .*; then\s+guard "\$GITHUB_OUTPUT"\s+else\s+cat "\$first" >> "\$GITHUB_OUTPUT"')


if __name__ == '__main__':
    unittest.main()

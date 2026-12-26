"""Full planning: real 22/23 December timelines and fail-open limits."""
import hashlib
import io
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
import zipfile

import full_plan as gate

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

    def run_plan(self, guards, active, observed='2026-12-23T20:00', listing=lambda _: False):
        """Replay guard answers and publication states; the last value repeats."""
        guards, states, delays = list(guards), list(active), []
        take = lambda values: values.pop(0) if len(values) > 1 else values[0]
        result = gate.plan(
            lambda: dict(zip(('should_run', 'dwd_run', 'published_run'), take(guards))),
            observed and {'run': observed, 'publicationRunId': 9},
            lambda _: take(states), listing, sleeper=delays.append)
        return result, sum(delays)

    def test_sealed_run_is_never_calculated_again_when_publication_is_slow(self):
        # 51439732500: the publication ended one minute after the former 15 minutes.
        result, waited = self.run_plan(
            [('true', '2026-12-23T20:00', '2026-12-23T19:00')] * 6 + [('false', '2026-12-23T20:00', '2026-12-23T20:00')],
            [True] * 52 + [False])
        self.assertEqual((result['should_run'], waited > 900), ('false', True))
        result, waited = self.run_plan([('true', '2026-12-23T20:00', '2026-12-23T19:00')], [True])
        self.assertEqual((result['should_run'], waited), ('false', 1260))
        self.assertIn('keine doppelte Berechnung', result['reason'])

    def test_newer_complete_run_ends_the_wait_and_excludes_the_sealed_run(self):
        result, waited = self.run_plan(
            [('true', '2026-12-23T20:00', '2026-12-23T19:00'), ('true', '2026-12-23T21:00', '2026-12-23T19:00')],
            [True], listing=lambda _: True)
        self.assertEqual((result['should_run'], result['candidate_count'], waited), ('true', '1', 180))

    def test_failed_publication_is_calculated_at_once(self):
        result, waited = self.run_plan([('true', '2026-12-23T20:00', '2026-12-23T19:00')], [True, True, False])
        self.assertEqual((result['should_run'], result['candidate_count'], waited), ('true', '1', 40))

    def test_published_run_is_never_a_fallback_candidate(self):
        # 51407961154: 18Z incomplete, so the published 17Z was calculated again.
        result, _ = self.run_plan([('true', '2026-12-23T18:00', '2026-12-23T17:00')], [False], observed=None)
        self.assertEqual(result['candidate_count'], '1')
        for dwd, published, expected in (('T20:00', 'T17:00', 3), ('T20:00', 'T10:00', 4),
                                         ('T20:00', 'T20:00', 4), ('T19:00', 'T20:00', 4)):
            day = '2026-12-23'
            with self.subTest(dwd=dwd, published=published):
                self.assertEqual(gate.newer_candidates({'dwd_run': day + dwd}, day + published), expected)
        for dwd, published in (('', '2026-12-23T17:00'), ('2026-12-23T17:00', ''), ('bad', 'bad')):
            self.assertEqual(gate.newer_candidates({'dwd_run': dwd}, published), 4)

    def test_unfinished_newest_run_does_not_hide_the_complete_run_behind_it(self):
        # 51829567653: 16Z public, 17Z complete, 18Z already listed without its last members.
        listed = [f'2026-12-25T{hour}:00' for hour in (18, 17, 16, 15, 14)]
        self.assertEqual(gate.listed_newer(listed, '2026-12-25T16:00'), 2)
        self.assertEqual(gate.listed_newer(listed[1:], '2026-12-25T16:00'), 1)
        self.assertEqual(gate.listed_newer(listed, '2026-12-25T10:00'), 4)
        self.assertEqual(gate.listed_newer(listed, '2026-12-25T18:00'), 1)
        result, _ = self.run_plan([('true', '2026-12-25T17:00', '2026-12-25T16:00')], [False], observed=None)
        self.assertEqual(result['known_run'], '2026-12-25T16:00')
        # A deliberate rebuild of the known run keeps the builder's original range.
        result, _ = self.run_plan([('true', '2026-12-25T17:00', '2026-12-25T17:00')], [False], observed=None)
        self.assertEqual((result['candidate_count'], result['known_run']), ('4', ''))

    def test_unavailable_evidence_keeps_the_guard_decision_visibly(self):
        def broken():
            raise OSError('unavailable')
        self.assertIsNone(gate.attempt(broken, None))

    def test_builder_receives_only_the_planned_range(self):
        workflow = (gate.ROOT / '.github/workflows/produce.yml').read_text()
        self.assertIn('python ../tools/full_plan.py --pages-base', workflow)
        self.assertIn('CANDIDATE_COUNT: ${{ steps.freshness.outputs.candidate_count }}', workflow)
        self.assertIn('KNOWN_RUN: ${{ steps.freshness.outputs.known_run }}', workflow)

    def test_builder_is_tried_twice_only_after_an_early_rejection(self):
        script = (gate.ROOT / 'tools/produce_full.sh').read_text()
        block = script[script.index('build() {'):script.index('# RUC-Wire')]
        for name, elapsed, codes, expected in (('ready', 0, '0', (0, 1)), ('late member', 60, '1 0', (0, 2)),
                                               ('still incomplete', 60, '1 1', (1, 2)), ('late failure', 900, '1 0', (1, 1))):
            with self.subTest(name), tempfile.TemporaryDirectory() as folder:
                root = Path(folder)
                (root / 'codes').write_text('\n'.join(codes.split()) + '\n')
                (root / 'python').write_text('#!/bin/bash\necho "$*" >> calls\ncode=$(sed -n 1p codes); sed -i 1d codes; exit "$code"\n')
                (root / 'python').chmod(0o755)
                done = subprocess.run(['bash', '-c', f'set -euo pipefail\nsleep() {{ :; }}\nSECONDS={elapsed}\n{block}'],
                                      cwd=root, env={'PATH': f'{root}:/usr/bin:/bin', 'CANDIDATE_COUNT': '1'}, capture_output=True)
                calls = (root / 'calls').read_text().splitlines()
                self.assertEqual((done.returncode, len(calls)), expected)
                self.assertTrue(all(call.endswith('--output .ruc-out --candidate-count 1') for call in calls))

    def test_listed_runs_are_counted_before_every_attempt_with_a_safe_fallback(self):
        script = (gate.ROOT / 'tools/produce_full.sh').read_text()
        block = script[script.index('build() {'):script.index('# RUC-Wire')]
        for name, answers, expected in (('listed later', '1 2', ['1', '2']), ('listing unavailable', 'x x', ['3', '3'])):
            with self.subTest(name), tempfile.TemporaryDirectory() as folder:
                root = Path(folder)
                (root / 'answers').write_text('\n'.join(answers.split()) + '\n')
                (root / 'python').write_text('''#!/bin/bash
if [[ "$*" == *--count-listed-after* ]]; then
  value=$(sed -n 1p answers); sed -i 1d answers; [ "$value" = x ] && exit 1; echo "$value"; exit 0
fi
echo "${@: -1}" >> calls; exit 1
''')
                (root / 'python').chmod(0o755)
                subprocess.run(['bash', '-c', f'set -euo pipefail\nsleep() {{ :; }}\nSECONDS=0\n{block}'], cwd=root, capture_output=True,
                               env={'PATH': f'{root}:/usr/bin:/bin', 'CANDIDATE_COUNT': '3', 'KNOWN_RUN': '2026-12-25T16:00'})
                self.assertEqual((root / 'calls').read_text().split(), expected)

if __name__ == '__main__':
    unittest.main()

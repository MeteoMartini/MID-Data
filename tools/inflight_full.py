"""Avoid calculating a sealed Full model run again while its publication is running.

Scheduling aid only, never admission: every missing or unverifiable fact raises
and the caller then keeps the promoted freshness guard's original decision.
"""
import argparse
import datetime as dt
import hashlib
import io
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
import zipfile

ROOT = Path(__file__).resolve().parents[1]
REPOSITORY = 'MeteoMartini/MID-Data'
ACTIVE = {'queued', 'in_progress', 'waiting', 'pending', 'requested'}
RUN = re.compile(r'20\d\d-\d\d-\d\dT\d\d:00')
POLL, LIMIT = 20, 900


def instant(value):
    return dt.datetime.fromisoformat(value.replace('Z', '+00:00'))


def model_time(value):
    if not RUN.fullmatch(value):
        raise ValueError('invalid model run')
    return dt.datetime.strptime(value, '%Y-%m-%dT%H:%M')


def own(run, workflow, publisher_sha):
    return (run.get('path') == f'.github/workflows/{workflow}' and run.get('head_branch') == 'main'
            and run.get('head_sha') == publisher_sha
            and run.get('head_repository', {}).get('full_name') == REPOSITORY)


def sealed_run(get, download, producer):
    """Read the model run from the producer's own digest-bound evidence."""
    run_id, attempt = producer['id'], producer['run_attempt']
    name = f'mid-full-calculation-evidence-{run_id}-{attempt}'
    rows = [row for row in get(f'actions/runs/{run_id}/artifacts?per_page=100')['artifacts'] if row['name'] == name]
    if (len(rows) != 1 or rows[0]['expired'] is not False or rows[0]['workflow_run']['id'] != run_id
            or not 0 < rows[0]['size_in_bytes'] < 1_000_000):
        raise ValueError('sealed Full evidence unavailable')
    raw = download(rows[0]['id'])
    if 'sha256:' + hashlib.sha256(raw).hexdigest() != rows[0]['digest']:
        raise ValueError('sealed Full evidence digest')
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        if archive.getinfo('full-seal.json').file_size > 1_000_000:
            raise ValueError('sealed Full evidence size')
        seal = json.loads(archive.read('full-seal.json'))
    if (seal['schema'] != 'mid.data.full-prepared.v1' or seal['producer']['runId'] != run_id
            or seal['producer']['runAttempt'] != attempt):
        raise ValueError('sealed Full evidence identity')
    model_time(seal['snapshot']['run'])
    return seal['snapshot']['run']


def observe(get, download, publisher_sha, own_run_id, now):
    publications = [run for run in get('actions/workflows/publish.yml/runs?branch=main&event=workflow_dispatch&per_page=30')['workflow_runs']
                    if own(run, 'publish.yml', publisher_sha) and run.get('status') in ACTIVE]
    if not publications:
        return None
    producers = [run for run in get('actions/workflows/produce.yml/runs?branch=main&status=success&per_page=30')['workflow_runs']
                 if own(run, 'produce.yml', publisher_sha) and run['id'] != own_run_id
                 and run.get('display_title') == 'MID native RUC full'
                 and instant(now) - instant(run['created_at']) < dt.timedelta(hours=3)]
    for producer in sorted(producers, key=lambda run: run['created_at'], reverse=True)[:4]:
        jobs = get(f"actions/runs/{producer['id']}/attempts/{producer['run_attempt']}/jobs?per_page=100")['jobs']
        for job in jobs:
            if job['name'] != 'dispatch' or job['conclusion'] != 'success':
                continue
            # The dispatch job creates exactly this producer's publication.
            started, ended = instant(job['started_at']), instant(job['completed_at'])
            for publication in publications:
                if started <= instant(publication['created_at']) <= ended:
                    return {'run': sealed_run(get, download, producer), 'publicationRunId': publication['id']}
    return None


def would_repeat(guard, observed, listing_complete):
    if not observed or guard.get('should_run') != 'true' or not guard.get('dwd_run') or not guard.get('published_run'):
        return False
    sealed, dwd = model_time(observed['run']), model_time(guard['dwd_run'])
    if sealed <= model_time(guard['published_run']):
        return False
    if dwd == sealed:
        return True
    # An incomplete next run makes the builder fall back to the sealed one.
    return dwd - sealed == dt.timedelta(hours=1) and listing_complete(guard['dwd_run']) is False


def await_publication(get, run_id, *, sleeper=time.sleep):
    for waited in range(0, LIMIT + 1, POLL):
        if get(f'actions/runs/{run_id}').get('status') == 'completed':
            return True
        if waited < LIMIT:
            sleeper(POLL)
    return False


def gh(path):
    return subprocess.check_output(['gh', 'api', '--hostname', 'github.com', '--method', 'GET',
                                    f'repos/{REPOSITORY}/{path}'], timeout=30)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode', choices=('observe', 'await'))
    parser.add_argument('--observed', type=Path)
    parser.add_argument('--guard', type=Path)
    args = parser.parse_args()
    get = lambda path: json.loads(gh(path))
    if args.mode == 'observe':
        now = dt.datetime.now(dt.timezone.utc).isoformat()
        print(json.dumps(observe(get, lambda item: gh(f'actions/artifacts/{item}/zip'),
                                 os.environ['GITHUB_SHA'], int(os.environ['GITHUB_RUN_ID']), now)))
        return 0
    observed = json.loads(args.observed.read_text())
    guard = dict(line.split('=', 1) for line in args.guard.read_text().splitlines() if '=' in line)
    # The caller runs inside the verified science checkout.
    sys.path.insert(0, str(Path('tools/ruc').resolve()))
    from check_ruc_schedule_guard import bounded_eps_listing_complete
    if not would_repeat(guard, observed, bounded_eps_listing_complete):
        return 3
    print(f"Full {observed['run']} is sealed; waiting for publication {observed['publicationRunId']}")
    return 0 if await_publication(get, observed['publicationRunId']) else 3


if __name__ == '__main__':
    sys.exit(main())

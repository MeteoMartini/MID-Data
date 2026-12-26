"""Plan a Full calculation so that it can only produce a newer model run.

The promoted freshness guard still decides whether a calculation is needed.
This plan adds what the guard cannot see: an original that is sealed but still
being published, and how many advertised runs are newer than the known one.
Scheduling aid only, never admission: without verifiable evidence the guard's
decision and the builder's original candidate range stay unchanged.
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
import tempfile
import time
import zipfile

ROOT = Path(__file__).resolve().parents[1]
REPOSITORY = 'MeteoMartini/MID-Data'
ACTIVE = {'queued', 'in_progress', 'waiting', 'pending', 'requested'}
RUN = re.compile(r'20\d\d-\d\d-\d\dT\d\d:00')
POLL, RECHECK, LIMIT = 20, 180, 1200
CANDIDATES = 4  # original range of the promoted builder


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


def newer_candidates(guard, known):
    """Number of hourly runs after the known one, within the builder's own range."""
    try:
        hours = (model_time(guard['dwd_run']) - model_time(known)) / dt.timedelta(hours=1)
    except (KeyError, TypeError, ValueError):
        return CANDIDATES
    # An equal run is the guard's deliberate safety rebuild of an old snapshot.
    return min(CANDIDATES, int(hours)) if hours >= 1 else CANDIDATES


def listed_newer(listed, known):
    """Listed runs after the known one: the builder walks this list from the top.

    DWD lists a run before its last member. Counting only up to the newest
    complete run therefore spends the whole range on the unfinished one and
    skips the complete run right behind it (51829567653).
    """
    newer = sum(model_time(run) > model_time(known) for run in listed)
    return min(CANDIDATES, max(1, newer))


def plan(read_guard, observed, publication_active, listing_complete, *, sleeper=time.sleep):
    """Return the guard rows of the final decision plus the candidate count."""
    waited = 0
    while True:
        guard = read_guard()
        if observed and not publication_active(observed['publicationRunId']):
            # Finished either way: only the public state read afterwards counts.
            observed = None
            guard = read_guard()
        if not would_repeat(guard, observed, listing_complete):
            break
        if waited >= LIMIT:
            return {**guard, 'should_run': 'false', 'candidate_count': str(CANDIDATES),
                    'reason': f"Full {observed['run']} ist versiegelt und wird noch veröffentlicht; keine doppelte Berechnung"}
        print(f"Full {observed['run']} is sealed; waiting for publication {observed['publicationRunId']}", flush=True)
        for _ in range(RECHECK // POLL):
            sleeper(POLL)
            waited += POLL
            if not publication_active(observed['publicationRunId']):
                break
    known = guard.get('published_run', '')
    if observed and RUN.fullmatch(known) and model_time(observed['run']) > model_time(known):
        known = observed['run']
    count = newer_candidates(guard, known)
    # Known to the builder step only where the count excludes that run.
    return {**guard, 'candidate_count': str(count), 'known_run': known if count < CANDIDATES else ''}


def gh(path):
    return subprocess.check_output(['gh', 'api', '--hostname', 'github.com', '--method', 'GET',
                                    f'repos/{REPOSITORY}/{path}'], timeout=30)


def attempt(action, default):
    """Unavailable evidence never changes the guard's decision."""
    try:
        return action()
    except Exception as error:  # noqa: BLE001 - deliberately fail open, but visibly
        print(f'Full plan evidence unavailable: {type(error).__name__}: {error}', file=sys.stderr, flush=True)
        return default


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--pages-base')
    mode.add_argument('--count-listed-after', metavar='RUN')
    parser.add_argument('--github-output', type=Path)
    args = parser.parse_args()
    if args.count_listed_after:
        # Asked immediately before each attempt, with the builder's own discovery.
        sys.path.insert(0, str(Path('tools/ruc').resolve()))
        from fetch_and_build_ruc import common_runs, session
        print(listed_newer(common_runs(session()), args.count_listed_after))
        return
    if args.github_output is None:
        parser.error('--github-output is required')
    get = lambda path: json.loads(gh(path))
    # The caller runs inside the verified science checkout.
    guard_script = Path('tools/ruc/check_ruc_schedule_guard.py').resolve()
    sys.path.insert(0, str(guard_script.parent))
    from check_ruc_schedule_guard import bounded_eps_listing_complete

    def read_guard():
        with tempfile.TemporaryDirectory() as folder:
            rows = Path(folder) / 'rows'
            subprocess.run([sys.executable, str(guard_script), '--pages-base', args.pages_base,
                            '--github-output', str(rows)], check=True)
            return dict(line.split('=', 1) for line in rows.read_text().splitlines())

    now = dt.datetime.now(dt.timezone.utc).isoformat()
    # Observe before the guard, so a finishing publication is never missed.
    observed = attempt(lambda: observe(get, lambda item: gh(f'actions/artifacts/{item}/zip'),
                                       os.environ['GITHUB_SHA'], int(os.environ['GITHUB_RUN_ID']), now), None)
    active = lambda run_id: attempt(lambda: get(f'actions/runs/{run_id}').get('status') in ACTIVE, False)
    result = plan(read_guard, observed, active, bounded_eps_listing_complete)
    print(f"Full plan: should_run={result['should_run']} candidates={result['candidate_count']}", flush=True)
    with args.github_output.open('a') as output:
        output.writelines(f'{key}={value}\n' for key, value in result.items())


if __name__ == '__main__':
    main()

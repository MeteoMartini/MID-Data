"""Build the ICON/IFS/GFS maps beside the RUC core instead of in front of it.

The `maps` job calculates them with the unchanged promoted builder while the
`prepare` job loads RUC. `prepare` takes the finished maps; if they are late it
publishes the newest complete maps that are still valid, with their own model
runs and generation time. Nothing is relabelled and no value is invented.
"""
import argparse
import datetime as dt
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile

from full_plan import own

REPOSITORY = 'MeteoMartini/MID-Data'
JOB = 'maps'
LIMIT = 600_000_000
POLL = 15
LATE = 180  # with valid maps at hand RUC waits no longer than this
MISSING = 2700  # without any valid maps: wait as the single job always did


def science():
    """The caller runs inside the verified science checkout."""
    path = str(Path('tools/ruc').resolve())
    if path not in sys.path:
        sys.path.insert(0, path)


def attempt(action, default):
    """A failed lookup only means that these maps are not available."""
    try:
        return action()
    except Exception as error:  # noqa: BLE001 - visible, and the next source follows
        print(f'::notice::maps source unavailable: {type(error).__name__}: {error}', flush=True)
        return default


def gh(path, timeout=30):
    return subprocess.check_output(['gh', 'api', '--hostname', 'github.com', '--method', 'GET',
                                    f'repos/{REPOSITORY}/{path}'], timeout=timeout)


def api(path):
    return json.loads(gh(path))


def download(artifact_id):
    return gh(f'actions/artifacts/{artifact_id}/zip', 300)


def artifact_of(get, run_id, publisher_sha):
    """The newest finished maps artifact of one producer run, from any attempt."""
    name = re.compile(rf'mid-synoptic-maps-{run_id}-[1-9]\d*')
    rows = [row for row in get(f'actions/runs/{run_id}/artifacts?per_page=100')['artifacts']
            if name.fullmatch(row['name']) and row['expired'] is False
            and row['workflow_run']['id'] == run_id and row['workflow_run']['head_sha'] == publisher_sha
            and 0 < row['size_in_bytes'] < LIMIT and re.fullmatch(r'sha256:[a-f0-9]{64}', str(row.get('digest')))]
    return max(rows, key=lambda row: row['id'], default=None)


def unpack(raw, row, target):
    """Write exactly the files the index names, each bound to its digest."""
    from synoptic_inventory import FILENAME_RE, all_frames
    if 'sha256:' + hashlib.sha256(raw).hexdigest() != row['digest']:
        raise ValueError('maps artifact digest')
    target.mkdir(parents=True)
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        if sum(item.file_size for item in archive.infolist()) >= LIMIT:
            raise ValueError('maps artifact size')
        index = archive.read('index.json')
        payload = json.loads(index)
        if payload.get('schema') != 'mid.synoptic.fields.v1' or not payload.get('models'):
            raise ValueError('maps artifact schema')
        for product in payload['models'].values():
            for frame in all_frames(product):
                if not FILENAME_RE.fullmatch(frame['file']):
                    raise ValueError('maps artifact file name')
                data = archive.read(frame['file'])
                if len(data) != frame['bytes'] or hashlib.sha256(data).hexdigest() != frame['sha256']:
                    raise ValueError('maps artifact file digest')
                (target / frame['file']).write_bytes(data)
        (target / 'index.json').write_bytes(index)
    return payload


class Local:
    """A downloaded artifact, readable through the builder's own cache reader."""

    def __init__(self, folder, base):
        self.folder, self.base = folder, base
        self.sha = hashlib.sha256((folder / 'index.json').read_bytes()).hexdigest()[:16]

    def __call__(self, url, timeout):
        name = url.removeprefix(self.base)
        if name == 'latest.json':
            key = f'runs/artifact__synoptic_{self.sha}/synoptic-fields/index.json'
            return Response(json.dumps({'synopticFields': {'key': key}}).encode())
        return Response((self.folder / name.rsplit('/', 1)[1]).read_bytes())


class Response:
    def __init__(self, content):
        self.content = content

    def json(self):
        return json.loads(self.content)


def restore(builder, output, folder=None):
    """Valid maps through the promoted cache check: age, axis, names and digests.

    Returns the index as it may be published again, or None.
    """
    original, seen = builder._get, {}
    source = Local(folder, builder.BASE) if folder else original

    def reader(url, timeout):
        response = source(url, timeout)
        if url.endswith('/index.json'):
            seen['index'] = response.content
        return response

    builder._get = reader
    try:
        models = getattr(builder, 'promoted_cache', builder.restore_cache)(output)
    finally:
        builder._get = original
    if not models:
        return None
    payload = json.loads(seen['index'])
    dropped = {model: 'earlier maps are no longer valid' for model in payload['models'] if model not in models}
    return {**payload, 'models': models, 'unavailable': {**payload.get('unavailable', {}), **dropped}}


def earlier_artifact(get, fetch, own_run, publisher_sha, published, target):
    """Maps an earlier run finished too late to publish, if newer than the public ones."""
    runs = [run for run in get('actions/workflows/produce.yml/runs?branch=main&per_page=30')['workflow_runs']
            if own(run, 'produce.yml', publisher_sha) and run['id'] != own_run
            and run.get('display_title') == 'MID native RUC full']
    for run in sorted(runs, key=lambda run: run['created_at'], reverse=True)[:3]:
        row = artifact_of(get, run['id'], publisher_sha)
        if row is None:
            continue
        # An artifact is stored after its maps were generated.
        if published and instant(row['created_at']) <= published:
            return None
        payload = unpack(fetch(row['id']), row, target)
        if published and instant(payload['generatedAt']) <= published:
            return None
        print(f"maps: unpublished original of run {run['id']}, generated {payload['generatedAt']}", flush=True)
        return target
    return None


def instant(value):
    return dt.datetime.fromisoformat(value.replace('Z', '+00:00'))


def published_at(builder):
    value = builder._get(builder.BASE + 'latest.json', 15).json().get('synopticFields', {}).get('generatedAt')
    return instant(value) if value else None


def newest_valid(builder, output, get, fetch, own_run, publisher_sha):
    """Unpublished original first, public maps second."""
    with tempfile.TemporaryDirectory(dir=output.parent) as folder:
        def unpublished():
            return earlier_artifact(get, fetch, own_run, publisher_sha, published_at(builder), Path(folder) / 'maps')
        local = attempt(unpublished, None)
        if local and (payload := restore(builder, output, local)):
            return payload
        shutil.rmtree(output, ignore_errors=True)
    return restore(builder, output)


def finished(get, run_id):
    """True as soon as this run's maps job can deliver nothing more."""
    jobs = [job for job in get(f'actions/runs/{run_id}/jobs?filter=latest&per_page=100')['jobs'] if job['name'] == JOB]
    return len(jobs) != 1 or jobs[0]['status'] == 'completed'


def collect(builder, output, get, fetch, run_id, publisher_sha, *, sleeper=time.sleep, clock=time.monotonic):
    """This run's maps, or the newest valid ones. Returns (index or None, origin)."""
    started, fallback, looked = clock(), None, False
    earlier = output.with_name(output.name + '-earlier')
    while True:
        # Asked before the artifact: a job that ends in between is seen next time.
        done = attempt(lambda: finished(get, run_id), False)
        row = attempt(lambda: artifact_of(get, run_id, publisher_sha), None)
        if row:
            shutil.rmtree(output, ignore_errors=True)
            if payload := attempt(lambda: unpack(fetch(row['id']), row, output), None):
                shutil.rmtree(earlier, ignore_errors=True)
                return payload, 'this-run'
            done = True
        if not looked:
            looked, fallback = True, newest_valid(builder, earlier, get, fetch, run_id, publisher_sha)
            if not done:
                continue
        if done or clock() - started >= (LATE if fallback else MISSING):
            break
        sleeper(POLL)
    shutil.rmtree(output, ignore_errors=True)
    if not fallback:
        shutil.rmtree(earlier, ignore_errors=True)
        return None, 'none'
    earlier.rename(output)
    (output / 'index.json').write_text(json.dumps(fallback, separators=(',', ':'), ensure_ascii=False) + '\n')
    return fallback, 'earlier'


def build(builder, output, get, fetch, run_id, publisher_sha):
    """The promoted calculation, starting from the newest maps already finished."""
    output.parent.mkdir(parents=True, exist_ok=True)
    builder.promoted_cache = builder.restore_cache

    def seed(target):
        payload = newest_valid(builder, target, get, fetch, run_id, publisher_sha)
        return payload['models'] if payload else {}

    builder.restore_cache = seed
    return builder.build(output)


def pages(arguments):
    """The promoted page preparation; only the source of the maps is different."""
    import prepare_ruc_pages
    import run_ruc_native_sidecar as sidecar
    stages = sidecar.run_all_stages
    if sidecar.STAGES[-1] != 'synoptic':
        raise ValueError('promoted sidecar order changed')
    sidecar.STAGES = sidecar.STAGES[:-1]

    def with_maps(source, **options):
        stages(source, **options)
        started = time.monotonic()
        # Own process: ecCodes never shares an interpreter with the packing step.
        subprocess.run([sys.executable, str(Path(__file__).resolve()), 'collect', '--source', str(source)], check=True)
        sidecar.emit_timing({'stage': 'native/synoptic-collect', 'event': 'finish',
                             'elapsedSeconds': round(time.monotonic() - started, 3), 'exitCode': 0})

    sidecar.run_all_stages = with_maps
    sys.argv = [prepare_ruc_pages.__file__, *arguments]
    prepare_ruc_pages.main()


def describe(payload, origin):
    now = dt.datetime.now(dt.timezone.utc)
    runs = {model: product['run'] for model, product in payload['models'].items()}
    age = round((now - instant(payload['generatedAt'])).total_seconds() / 60)
    print('MAPS ' + json.dumps({'origin': origin, 'generatedAt': payload['generatedAt'], 'ageMinutes': age, 'runs': runs}), flush=True)


def main():
    science()
    if sys.argv[1:2] == ['pages']:
        return pages(sys.argv[2:])
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode', choices=('build', 'collect'))
    parser.add_argument('--source', type=Path, required=True)
    args = parser.parse_args()
    import build_synoptic_fields as builder
    output = args.source / 'synoptic-fields'
    context = (builder, output, api, download, int(os.environ['GITHUB_RUN_ID']), os.environ['GITHUB_SHA'])
    if args.mode == 'build':
        return describe(build(*context), 'built')
    payload, origin = collect(*context)
    if payload is None:
        return print('::warning::No valid synoptic maps; RUC is published without them', flush=True)
    if origin != 'this-run':
        print('::warning::New maps are late or failed; the newest valid maps are published again', flush=True)
    describe(payload, origin)


if __name__ == '__main__':
    main()

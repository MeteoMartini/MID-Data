"""Hourly RADOLAN measurement beside the model data.

The full model run takes hours on bad days, so the measured sums have their own
small pointer. The Fast lane refreshes it under the same publication lease. The
model snapshot and the root pointer are never touched. A missing or failed
measurement never blocks model data and is never replaced by zeros.
"""
import argparse
import datetime as dt
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time
import urllib.error

from data_plane import digest,instant,packed,read_public

POINTER='observed/latest.json'
SCHEMA='mid.radolan.observed-pointer.v1'
PRODUCT='mid.radolan.observed.v1'
MAX_BYTES=8_000_000
# DWD serves the RW hour ending at H:50 about 26 minutes later.
NEXT_HOUR=dt.timedelta(minutes=85)
MAX_AGE=dt.timedelta(hours=3)


def reference(raw):
    ref=json.loads(raw)
    sha=str(ref.get('sha256',''))
    if (ref.get('schema')!=SCHEMA or not re.fullmatch('[a-f0-9]{64}',sha) or ref.get('key')!=f'observed/{sha}.json'
            or type(ref.get('bytes')) is not int or not 0<ref['bytes']<=MAX_BYTES):
        raise ValueError('invalid measurement pointer')
    instant(ref['run'])
    return ref


def published(fetch=read_public):
    try:return reference(fetch(POINTER,16000))
    except urllib.error.HTTPError as error:
        if error.code==404:return None
        raise


def due(ref,now):
    return ref is None or now-instant(ref['run'])>=NEXT_HOUR


def product(raw,now):
    data=json.loads(raw)
    if data.get('schema')!=PRODUCT or data.get('kind')!='observed' or data.get('scale')!=.1:
        raise ValueError('not a measured precipitation product')
    stamp=instant(data['run'])
    if stamp.minute!=50 or not dt.timedelta(0)<=now-stamp<=MAX_AGE:
        raise ValueError('measurement hour outside its validity')
    cells=len(data['lats'])*len(data['lons'])
    if not data.get('frames') or any(len(f['values'])!=cells for f in data['frames']) or len(raw)>MAX_BYTES:
        raise ValueError('incomplete or oversized measurement grid')
    return data


def verify_local(root):
    """Return the measurement pointer of a site tree after checking its bytes."""
    root=Path(root);file=root/POINTER
    if not file.is_file():return None
    ref=reference(file.read_bytes());data=(root/ref['key']).read_bytes()
    if len(data)!=ref['bytes'] or digest(data)!=ref['sha256']:raise ValueError('archived measurement bytes')
    return ref


def carry(baseline,site):
    """Keep the published measurement across a full model publication."""
    if verify_local(baseline):shutil.copytree(Path(baseline)/'observed',Path(site)/'observed')


def stage(site,candidate,*,now=None):
    """Install a newer measurement in a site tree. Returns the publication facts or None."""
    site=Path(site);candidate=Path(candidate);now=now or dt.datetime.now(dt.timezone.utc)
    if not candidate.is_file():return None
    raw=candidate.read_bytes();data=product(raw,now)
    current=verify_local(site)
    if current and instant(current['run'])>=instant(data['run']):return None
    sha=digest(raw);folder=site/'observed';folder.mkdir(parents=True,exist_ok=True)
    # Keep the replaced file for a reader that still holds the previous pointer.
    keep={f'{sha}.json'}|({Path(current['key']).name} if current else set())
    for old in folder.iterdir():
        if old.name not in keep:old.unlink()
    (folder/f'{sha}.json').write_bytes(raw)
    (site/POINTER).write_bytes(packed({'schema':SCHEMA,'run':data['run'],'key':f'observed/{sha}.json','sha256':sha,'bytes':len(raw)}))
    return {'observedRun':data['run'],'observedSha256':sha,'observedBytes':len(raw)}


def verify_public(expected,*,fetch=read_public,sleeper=time.sleep):
    sha=expected['observedSha256']
    for delay in (0,5,10,20,30,30,30):
        if delay:sleeper(delay)
        ref=published(fetch)
        if ref and ref['sha256']==sha:break
    else:raise ValueError('published measurement pointer did not become visible')
    data=fetch(ref['key'],ref['bytes'])
    if len(data)!=ref['bytes'] or digest(data)!=sha:raise ValueError('public measurement integrity')
    return {'observedRun':ref['run'],'observedSha256':sha}


def candidate(science,output,*,now=None,fetch=read_public,run=subprocess.run):
    """Build with the pinned science builder only when a newer hour can exist."""
    now=now or dt.datetime.now(dt.timezone.utc)
    output=Path(output).resolve()
    try:
        old=published(fetch)
        if not due(old,now):return False
        run([sys.executable,'tools/ruc/build_observed_precipitation.py','--output',str(output)],cwd=science,check=True,timeout=300)
        data=product(output.read_bytes(),dt.datetime.now(dt.timezone.utc) if now is None else now)
        return old is None or instant(data['run'])>instant(old['run'])
    except (OSError,ValueError,KeyError,TypeError,subprocess.SubprocessError) as error:
        print(f'::warning::RADOLAN measurement not refreshed: {error}',file=sys.stderr,flush=True)
        return False


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--science',required=True,type=Path);parser.add_argument('--output',required=True,type=Path)
    args=parser.parse_args()
    ready=candidate(args.science,args.output)
    with open(os.environ['GITHUB_OUTPUT'],'a') as handle:handle.write('candidate='+('true' if ready else 'false')+'\n')

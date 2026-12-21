#!/usr/bin/env python3
"""Read-only resolution of the original deployed MID-Data Pages artifact."""
import argparse
import datetime as dt
import re
import json

REPO='MeteoMartini/MID-Data'

def deployment_completed(step):
    value=step.get('completed_at')
    if not isinstance(value,str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?Z',value):
        raise ValueError('missing or invalid original deployment completion time')
    try:return dt.datetime.fromisoformat(value[:-1]+'+00:00')
    except ValueError as error:raise ValueError('invalid original deployment completion time') from error

def resolve(api, *, run_id=None, exclude_run_id=None):
    if run_id is not None:
        if type(run_id) is not int or run_id<1 or run_id==exclude_run_id:raise ValueError('original rollback run identity')
        rows=[api('actions/runs/'+str(run_id))]
    else:
        # Bounded candidate discovery only, never a claim that older history is
        # absent. Caller must compare the original archive's complete pointer
        # with the current public pointer before AND after assembly.
        runs=api('actions/runs?event=workflow_dispatch&per_page=100')
        rows=runs.get('workflow_runs')
        if not isinstance(rows,list) or not 0<=len(rows)<=100 or runs.get('total_count',-1)<len(rows):
            raise ValueError('invalid independent data candidate inventory')
    candidates=[]
    for run in rows:
        if run.get('id')==exclude_run_id:continue
        if run.get('path')!='.github/workflows/publish.yml' or run.get('head_branch')!='main':continue
        if run.get('status')!='completed':continue
        if run.get('repository',{}).get('full_name')!=REPO or run.get('head_repository',{}).get('full_name')!=REPO:
            raise ValueError('foreign data publication')
        jobs=api(f"actions/runs/{run['id']}/attempts/{run['run_attempt']}/jobs?per_page=100")
        if jobs.get('total_count')!=len(jobs.get('jobs',[])) or len(jobs['jobs'])>99:raise ValueError('incomplete publisher jobs')
        data=[j for j in jobs['jobs'] if j['name']=='data']
        if len(data)!=1:continue
        job=data[0]
        if job.get('run_id')!=run['id'] or job.get('run_attempt')!=run['run_attempt'] or job.get('head_sha')!=run['head_sha']:raise ValueError('data publisher job identity')
        steps=job.get('steps',[])
        # Original deploy is required. A failed subsequent readback does not
        # invent a deployment; all bytes are independently admitted by caller.
        deployed=[s for s in steps if s['name'].startswith('Run actions/deploy-pages@')]
        if not deployed or deployed[0].get('conclusion')=='skipped':continue
        if len(deployed)!=1:raise ValueError('data deploy identity ambiguous')
        if deployed[0].get('conclusion')!='success':
            # Discovery never adopts an unsuccessful deployment or claims that
            # it did not change the site. Try an earlier qualified original;
            # assemble_site must still match its COMPLETE pointer to the live
            # public pointer before AND after assembly. A changed/unknown live
            # site therefore remains HOLD. Explicit rollback is never skipped.
            if run_id is not None or deployed[0].get('conclusion') not in ('failure','cancelled','timed_out'):
                raise ValueError('data deploy failed')
            continue
        candidates.append((deployment_completed(deployed[0]),run,steps))
    if not candidates:raise ValueError('no original deployed independent data site')
    # Queue admission and dispatch order need not match actual deployment order.
    # Never use an opaque run ID to order successful site replacements.
    latest=max(at for at,_,_ in candidates)
    winners=[(run,steps) for at,run,steps in candidates if at==latest]
    if len(winners)!=1:raise ValueError('ambiguous original deployment completion order')
    run,steps=winners[0]
    required=['Stage immutable snapshots and legacy-compatible atomic pointer',
              'Fence data publication against promoted decoder changes']
    for name in required:
        match=[s for s in steps if s['name']==name]
        if len(match)!=1 or match[0].get('conclusion')!='success':raise ValueError('unqualified original data publisher')
    artifacts=api(f"actions/runs/{run['id']}/artifacts?per_page=100")
    if artifacts.get('total_count')!=len(artifacts.get('artifacts',[])) or len(artifacts['artifacts'])>99:raise ValueError('incomplete publisher artifacts')
    match=[a for a in artifacts['artifacts'] if a['name']==f"mid-data-pages-{run['id']}-{run['run_attempt']}" and a.get('expired') is False]
    if len(match)!=1:raise ValueError('original data site artifact unavailable')
    a=match[0]
    if type(a.get('size_in_bytes')) is not int or not 0<a['size_in_bytes']<1000000000 or not re.fullmatch('sha256:[a-f0-9]{64}',a.get('digest','')) or a.get('workflow_run',{}).get('id')!=run['id']:
        raise ValueError('data artifact digest identity')
    return {'repository':REPO,'artifact_id':a['id'],'run_id':run['id'],'publisher_sha':run['head_sha'],'run_attempt':run['run_attempt'],'digest':a['digest']}


def main():
    # gh_api in prepared_snapshot is MID-scoped; use a fixed target GET only.
    import subprocess
    def api(path):return json.loads(subprocess.check_output(['gh','api','--hostname','github.com','--method','GET',f'repos/{REPO}/{path}'],timeout=30))
    import os
    parser=argparse.ArgumentParser();parser.add_argument('--run-id',type=int);args=parser.parse_args()
    own=int(os.environ.get('GITHUB_RUN_ID','0'))
    print(json.dumps(resolve(api,run_id=args.run_id,exclude_run_id=own)))

if __name__=='__main__':main()

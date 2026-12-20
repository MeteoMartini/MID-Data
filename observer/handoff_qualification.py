"""Read-only exact native qualification evidence for the temporary observer handoff.

The original protected Data publisher verifies the dynamic profile / owner and
original data bytes. Reuse those successful, exact checked runs, not a local
profile claim, a probe, a static predecessor, or an observation as production
authority. This is intentionally a bounded temporary transition fence.
"""
from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request

API = 'https://api.github.com'
DATA = API + '/repos/MeteoMartini/MID-Data'
REPOSITORY = 'MeteoMartini/MID-Data'
REPO_ID = 1495237160
OBSERVE = 455828504
ARCHIVE = 455828505
PUBLISH = 452485916
SHA = re.compile(r'[a-f0-9]{40}')
DIGEST = re.compile(r'sha256:[a-f0-9]{64}')
# GitHub's filtered workflow-run search is bounded to 1,000 results.
MAX_RUNS = 1000


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def api_json(url, *, token=None, opener=None):
    """Existing scoped job token; never send it to a weather URL or redirect."""
    u = urllib.parse.urlsplit(url)
    permitted = (u.path.startswith('/repos/MeteoMartini/MID/actions/') or
                 u.path.startswith('/repos/MeteoMartini/MID-Data/actions/') or
                 u.path == '/repos/MeteoMartini/MID-Data/branches/main')
    if (u.scheme != 'https' or u.netloc != 'api.github.com' or not permitted
            or u.fragment or '..' in u.path.split('/') or '%' in u.path):
        raise ValueError('observer handoff GitHub API boundary')
    token = token if token is not None else os.environ.get('GH_TOKEN', '')
    if not isinstance(token, str) or not token or any(x.isspace() for x in token):
        raise ValueError('observer handoff requires existing GitHub read token')
    req = urllib.request.Request(url, headers={
        'Authorization': 'Bearer ' + token, 'Accept': 'application/vnd.github+json',
        'X-GitHub-Api-Version': '2022-11-28', 'User-Agent': 'MID-Data-observer-handoff'})
    opener = opener or urllib.request.build_opener(NoRedirect())
    with opener.open(req, timeout=15) as response:
        if response.status != 200 or response.geturl() != url:
            raise ValueError('observer handoff GitHub API response identity')
        raw = response.read(3_000_001)
    if not raw or len(raw)>3_000_000:
        raise ValueError('observer handoff GitHub API response bound')
    result = json.loads(raw)
    if not isinstance(result, dict):
        raise ValueError('observer handoff GitHub API response schema')
    return result


def positive(x):
    return type(x) is int and x > 0


def current_head(get, sha):
    b = get(DATA + '/branches/main')
    if (not SHA.fullmatch(sha or '') or b.get('name') != 'main'
            or b.get('protected') is not True or b.get('commit',{}).get('sha') != sha):
        raise ValueError('observer handoff protected Data Main drift')


def own(row):
    return isinstance(row, dict) and row.get('id') == REPO_ID and row.get('full_name') == REPOSITORY


def inventory(result, field):
    rows = result.get(field)
    n = result.get('total_count')
    if (not isinstance(rows,list) or type(n) is not int or n != len(rows)
            or n > 100 or any(not isinstance(row, dict) or not positive(row.get('id')) for row in rows)
            or len({row['id'] for row in rows}) != len(rows)):
        raise ValueError('observer qualification incomplete or duplicate '+field)
    return rows


def run_inventory(get, url):
    """Complete bounded run search; never select from one truncated page.

    Count, page sizes, IDs and the first page must remain consistent. New
    successful runs during pagination cause HOLD, not a retry or admission.
    Jobs/artifacts retain their separate strict single-page inventories.
    """
    first = get(url)
    total = first.get('total_count')
    if type(total) is not int or not 0 <= total <= MAX_RUNS:
        raise ValueError('observer qualification workflow_runs search bound')
    if total <= 100:
        return inventory(first, 'workflow_runs')

    def page(result, expected):
        rows = result.get('workflow_runs')
        if (result.get('total_count') != total or type(result.get('total_count')) is not int
                or not isinstance(rows, list) or len(rows) != expected):
            raise ValueError('observer qualification workflow_runs page drift')
        # Reuse the original row/duplicate validator at each page boundary.
        return inventory({'total_count': expected, 'workflow_runs': rows}, 'workflow_runs')

    rows = list(page(first, 100))
    for number in range(2, (total + 99) // 100 + 1):
        rows.extend(page(get(url + f'&page={number}'), min(100, total - len(rows))))
    if len({row['id'] for row in rows}) != total:
        raise ValueError('observer qualification duplicate workflow_runs across pages')
    if page(get(url), 100) != first['workflow_runs']:
        raise ValueError('observer qualification workflow_runs first page drift')
    return rows


def identity(run, workflow, path, sha):
    if (not positive(run.get('id')) or not positive(run.get('run_attempt'))
            or run.get('workflow_id') != workflow or run.get('path') != path
            or run.get('head_sha') != sha or run.get('head_branch') != 'main'
            or run.get('event') != 'workflow_dispatch' or run.get('status') != 'completed'
            or run.get('conclusion') != 'success' or not own(run.get('repository'))
            or not own(run.get('head_repository'))):
        raise ValueError('observer qualification non-original run identity')
    return run['id'], run['run_attempt']


def successful_job(jobs, name, sha, run_id, attempt, step_names):
    matches = [j for j in jobs if j.get('name') == name]
    if len(matches) != 1:
        return False
    j=matches[0]
    if (j.get('head_sha') != sha or j.get('run_id') != run_id or j.get('run_attempt') != attempt
            or j.get('status') != 'completed' or j.get('conclusion') != 'success'):
        return False
    steps=j.get('steps') or []
    for name in step_names:
        s=[s for s in steps if s.get('name')==name]
        if len(s)!=1 or s[0].get('status')!='completed' or s[0].get('conclusion')!='success':
            return False
    return j['id']


def originals(get, workflow, path, sha):
    query=f'?head_sha={sha}&branch=main&event=workflow_dispatch&status=success&per_page=100'
    rows=run_inventory(get, f'{DATA}/actions/workflows/{workflow}/runs'+query)
    # We intentionally fail closed rather than silently choose from a partial inventory.
    for run in sorted(rows,key=lambda r:r['id'],reverse=True):
        rid,attempt=identity(run,workflow,path,sha)
        jobs=inventory(get(f'{DATA}/actions/runs/{rid}/attempts/{attempt}/jobs?per_page=100'),'jobs')
        yield run,rid,attempt,jobs


def evidence(get, run, rid, attempt, sha, workflow, path, jobs, artifacts):
    rows=inventory(get(f'{DATA}/actions/runs/{rid}/artifacts?per_page=100'),'artifacts')
    selected=[]
    for label in artifacts:
        name=f'{label}-{rid}-{attempt}'
        matches=[a for a in rows if a.get('name')==name]
        if len(matches)!=1:
            raise ValueError('missing or ambiguous original handoff artifact')
        a=matches[0]; l=a.get('workflow_run') or {}
        if (a.get('expired') is not False or not DIGEST.fullmatch(str(a.get('digest','')))
                or l.get('id') != rid or l.get('head_sha') != sha or l.get('head_branch') != 'main'
                or l.get('repository_id') != REPO_ID or l.get('head_repository_id') != REPO_ID):
            raise ValueError('untrusted original handoff artifact')
        selected.append({'id':a['id'],'digest':a['digest'],'name':name})
    final=get(f'{DATA}/actions/runs/{rid}')
    if identity(final,workflow,path,sha)!=(rid,attempt):
        raise ValueError('observer qualification original run drift')
    return {'runId':rid,'runAttempt':attempt,'jobIds':jobs,'artifacts':selected}


def manual(get, sha, workflow, path, job, steps, label):
    for run,rid,attempt,jobs in originals(get,workflow,path,sha):
        jid=successful_job(jobs,job,sha,rid,attempt,steps)
        if jid:
            return evidence(get,run,rid,attempt,sha,workflow,path,[jid],[label])
    raise ValueError('missing exact native manual '+job+' qualification')


def qualify(get, sha):
    current_head(get,sha)
    obs=manual(get,sha,OBSERVE,'.github/workflows/mid-ruc-availability-observer.yml','observe',(
        'Verify native Data source and executing workflow identity',
        'DWD directory availability without downloading GRIB data',
        'Observe authoritative public Data Pages and MID Worker separately',
        'Record actual execution and no-measurement state',
        'Preserve original read-only observation and status'),'dwd-ruc-observation')
    archive=manual(get,sha,ARCHIVE,'.github/workflows/mid-ruc-observer-evidence-archive.yml','archive',(
        'Verify native protected Data archive source',
        'Authenticate native MID-Data original observation artifacts',
        'Compute interval-censored observations (never production SLO)',
        'Archive native provenance and reports (never rewrite historical MID records)'),'mid-data-original-observer-168h')
    results={}; path='.github/workflows/publish.yml'
    base=('Independently admit protected Data production profile',
          'Stage immutable snapshots and legacy-compatible atomic pointer',
          'Fence data publication against promoted decoder changes',
          'Run actions/deploy-pages@368f82528645a54fb793d4d04e342629a3f51346',
          'Public pointer, immutable manifest and original byte readback',
          'Shipped catalog reader, public CORS and old-client original bytes in real browsers')
    lanes={'full':('Full byte, lineage, freshness, Python codec and independent JS record admission',),
           'fast':('Native Fast from independent immutable science without application build',
                   'Independent shipped JavaScript Fast record and UTC admission',
                   'Sign independent native Fast original manifest with exact GitHub issuer authority')}
    for run,rid,attempt,jobs in originals(get,PUBLISH,path,sha):
        authority=successful_job(jobs,'authority / issue',sha,rid,attempt,(
            'Bind immutable reusable policy checkout to original GitHub issuer',
            'Independently verify current Data tree, owner authorization and original checks; seal'))
        if not authority: continue  # static predecessor or read-only probe cannot qualify
        matches=[(lane,successful_job(jobs,'data',sha,rid,attempt,base+steps)) for lane,steps in lanes.items()]
        valid=[x for x in matches if x[1]]
        if len(valid)>1: raise ValueError('ambiguous original publisher lane')
        if not valid: continue
        lane,jid=valid[0]
        if lane not in results:
            results[lane]=evidence(get,run,rid,attempt,sha,PUBLISH,path,[authority,jid],(
                'mid-data-publisher-authority','mid-data-qualification','mid-data-browser'))
        if set(results)==set(lanes): break
    if set(results)!=set(lanes): raise ValueError('missing exact dynamic Full/Fast original qualification')
    current_head(get,sha)
    return {'schema':'mid.data.observer-handoff-qualification.v1','dataSha':sha,
            'manualObserver':obs,'manualArchive':archive,'dynamicFull':results['full'],
            'dynamicFast':results['fast'],'publicationAuthorized':False,
            'productionSloAuthorized':False}

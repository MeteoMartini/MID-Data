"""Exact-head original dynamic/full/fast/manual activation and API safety tests."""
import io
import json
import unittest
from copy import deepcopy
from urllib.parse import urlsplit
from handoff_qualification import DATA, OBSERVE, ARCHIVE, PUBLISH, REPO_ID, REPOSITORY, api_json, qualify, NoRedirect, run_inventory, inventory

SHA='a'*40
REPO={'id':REPO_ID,'full_name':REPOSITORY}
AUTH=('Bind immutable reusable policy checkout to original GitHub issuer','Independently verify current Data tree, owner authorization and original checks; seal')
BASE=('Independently admit protected Data production profile','Stage immutable snapshots and legacy-compatible atomic pointer','Fence data publication against promoted decoder changes','Run actions/deploy-pages@368f82528645a54fb793d4d04e342629a3f51346','Public pointer, immutable manifest and original byte readback','Shipped catalog reader, public CORS and old-client original bytes in real browsers')
MANUAL={OBSERVE:('observe','.github/workflows/mid-ruc-availability-observer.yml',('Verify native Data source and executing workflow identity','DWD directory availability without downloading GRIB data','Observe authoritative public Data Pages and MID Worker separately','Record actual execution and no-measurement state','Preserve original read-only observation and status'),'dwd-ruc-observation'),
        ARCHIVE:('archive','.github/workflows/mid-ruc-observer-evidence-archive.yml',('Verify native protected Data archive source','Authenticate native MID-Data original observation artifacts','Compute interval-censored observations (never production SLO)','Archive native provenance and reports (never rewrite historical MID records)'),'mid-data-original-observer-168h')}
LANES={'full':('Full byte, lineage, freshness, Python codec and independent JS record admission',),'fast':('Native Fast from independent immutable science without application build','Independent shipped JavaScript Fast record and UTC admission','Sign independent native Fast original manifest with exact GitHub issuer authority')}


def fixture():
    responses={DATA+'/branches/main':{'name':'main','protected':True,'commit':{'sha':SHA}}}; lists={OBSERVE:[],ARCHIVE:[],PUBLISH:[]}
    for i,(wid,role) in enumerate(((OBSERVE,'observe'),(ARCHIVE,'archive'),(PUBLISH,'full'),(PUBLISH,'fast')),1):
        rid=100+i; attempt=2; jobs=[]
        path=MANUAL[wid][1] if wid in MANUAL else '.github/workflows/publish.yml'
        run={'id':rid,'run_attempt':attempt,'workflow_id':wid,'path':path,'head_sha':SHA,'head_branch':'main','event':'workflow_dispatch','status':'completed','conclusion':'success','repository':REPO,'head_repository':REPO}
        def job(name,steps):
            return {'id':rid*10+len(jobs),'name':name,'run_id':rid,'run_attempt':attempt,'head_sha':SHA,'status':'completed','conclusion':'success','steps':[{'name':s,'status':'completed','conclusion':'success'} for s in steps]}
        if wid in MANUAL:
            jobs.append(job(role,MANUAL[wid][2])); labels=[MANUAL[wid][3]]
        else:
            jobs.append(job('authority / issue',AUTH));jobs.append(job('data',BASE+LANES[role]));labels=['mid-data-publisher-authority','mid-data-qualification','mid-data-browser']
        artifacts=[{'id':rid*100+j,'name':f'{label}-{rid}-{attempt}','expired':False,'digest':'sha256:'+'1'*64,'workflow_run':{'id':rid,'head_sha':SHA,'head_branch':'main','repository_id':REPO_ID,'head_repository_id':REPO_ID}} for j,label in enumerate(labels)]
        lists[wid].append(deepcopy(run));responses[f'{DATA}/actions/runs/{rid}/attempts/{attempt}/jobs?per_page=100']={'total_count':len(jobs),'jobs':jobs};responses[f'{DATA}/actions/runs/{rid}/artifacts?per_page=100']={'total_count':len(artifacts),'artifacts':artifacts};responses[f'{DATA}/actions/runs/{rid}']=deepcopy(run)
    for wid,runs in lists.items(): responses[f'{DATA}/actions/workflows/{wid}/runs?head_sha={SHA}&branch=main&event=workflow_dispatch&status=success&per_page=100']={'total_count':len(runs),'workflow_runs':runs}
    return deepcopy(responses)


class HandoffOriginalTests(unittest.TestCase):
    def test_paginated_search_complete_and_bounded(self):
        url=DATA+'/actions/workflows/452485916/runs?per_page=100'
        for count in (0, 1, 100, 101, 200, 1000):
            rows=[{'id':i} for i in range(count,0,-1)]
            calls=[]
            def get(address):
                calls.append(address)
                number=int(address.split('&page=')[-1]) if '&page=' in address else 1
                return {'total_count':count,'workflow_runs':deepcopy(rows[(number-1)*100:number*100])}
            self.assertEqual(run_inventory(get,url),rows)
            self.assertEqual(len(calls),1 if count<=100 else (count+99)//100+1)
        for count in (-1, True, 1001, '101', None):
            calls=[]
            def invalid(address):
                calls.append(address)
                return {'total_count':count,'workflow_runs':[]}
            with self.assertRaises(ValueError):run_inventory(invalid,url)
            self.assertEqual(calls,[url])

    def test_paginated_search_rejects_partial_duplicate_and_drift(self):
        url=DATA+'/actions/workflows/452485916/runs?per_page=100'
        first={'total_count':101,'workflow_runs':[{'id':i} for i in range(101,1,-1)]}
        second={'total_count':101,'workflow_runs':[{'id':1}]}
        changed=deepcopy(first);changed['workflow_runs'][0]['run_attempt']=2
        for bad in (
            {'total_count':101,'workflow_runs':[]},
            {'total_count':102,'workflow_runs':[{'id':1}]},
            {'total_count':101,'workflow_runs':[{'id':2}]},
            {'total_count':101,'workflow_runs':[None]},
            {'total_count':101,'workflow_runs':[{'id':True}]},
        ):
            with self.assertRaises(ValueError):run_inventory(lambda a:deepcopy(bad if '&page=' in a else first),url)
        for final in (changed, {'total_count':102,'workflow_runs':first['workflow_runs']}):
            replies=iter((deepcopy(first),deepcopy(second),final))
            with self.assertRaises(ValueError):run_inventory(lambda a:next(replies),url)
        with self.assertRaises(ValueError):inventory({'total_count':101,'jobs':[{'id':i} for i in range(1,102)]},'jobs')

    def test_qualification_finds_original_lanes_beyond_first_hundred(self):
        f=fixture()
        url=f'{DATA}/actions/workflows/{PUBLISH}/runs?head_sha={SHA}&branch=main&event=workflow_dispatch&status=success&per_page=100'
        originals=deepcopy(f[url]['workflow_runs'])
        rows=[]
        for rid in range(1000,900,-1):
            run=deepcopy(originals[0]);run['id']=rid;rows.append(run)
            f[f'{DATA}/actions/runs/{rid}/attempts/2/jobs?per_page=100']={'total_count':0,'jobs':[]}
        f[url]={'total_count':102,'workflow_runs':rows}
        f[url+'&page=2']={'total_count':102,'workflow_runs':originals}
        result=qualify(f.__getitem__,SHA)
        self.assertEqual((result['dynamicFull']['runId'],result['dynamicFast']['runId']),(103,104))
        self.assertIs(result['publicationAuthorized'],False)
        self.assertIs(result['productionSloAuthorized'],False)

    def test_exact_native_manual_and_dynamic_full_fast_required(self):
        f=fixture(); result=qualify(f.__getitem__,SHA)
        self.assertEqual([result[k]['runId'] for k in ('manualObserver','manualArchive','dynamicFull','dynamicFast')],[101,102,103,104])
        self.assertIs(result['publicationAuthorized'],False)
        self.assertEqual(result['dynamicFast']['runAttempt'],2)
        self.assertEqual(len(result['dynamicFast']['artifacts']),3)

    def test_static_probe_stale_and_missing_artifact_fail_closed(self):
        for mutate in (
            lambda f:f[f'{DATA}/actions/runs/104/attempts/2/jobs?per_page=100']['jobs'][0].update(conclusion='skipped'),
            lambda f:f[f'{DATA}/actions/runs/103/attempts/2/jobs?per_page=100']['jobs'][1].update(conclusion='skipped'),
            lambda f:f[f'{DATA}/actions/runs/102/artifacts?per_page=100']['artifacts'][0].update(expired=True),
            lambda f:f[f'{DATA}/actions/runs/101'].update(head_sha='b'*40),
        ):
            f=fixture(); mutate(f)
            with self.assertRaises(ValueError):qualify(f.__getitem__,SHA)
        f=fixture(); f[f'{DATA}/actions/runs/104']['run_attempt']=3
        with self.assertRaises(ValueError):qualify(f.__getitem__,SHA)
        f=fixture(); f[f'{DATA}/actions/runs/102/attempts/2/jobs?per_page=100']['jobs'][0]['steps'][2]['conclusion']='skipped'
        with self.assertRaises(ValueError):qualify(f.__getitem__,SHA)

    def test_authenticated_bound_get_cannot_redirect_or_use_weather(self):
        class Response(io.BytesIO):
            status=200
            def geturl(self): return DATA+'/branches/main'
        class Opener:
            def open(self,request,timeout):
                self.req=request;self.timeout=timeout;return Response(b'{"ok":true}')
        o=Opener(); self.assertEqual(api_json(DATA+'/branches/main',token='test-token',opener=o),{'ok':True})
        self.assertEqual(o.req.get_header('Authorization'),'Bearer test-token')
        self.assertEqual(o.timeout,15)
        self.assertIsNone(NoRedirect().redirect_request(None,None,None,None,None,None))
        for url in ('https://example.com/weather','https://api.github.com@evil.example/repos/MeteoMartini/MID/actions/x','https://api.github.com/repos/other/actions/x','http://api.github.com/repos/MeteoMartini/MID/actions/x'):
            with self.assertRaises(ValueError):api_json(url,token='test-token',opener=o)
        with self.assertRaises(ValueError):api_json(DATA+'/branches/main',token='',opener=o)

if __name__=='__main__':unittest.main()

import assert from 'node:assert/strict';
import test from 'node:test';
import {checkAndRecover, config, publisherAuthorityGet} from './src/index.js';

const publisherSha = 'a'.repeat(40);
test('native authority reads use the existing token only on fixed repository origins', async () => {
 const original=globalThis.fetch,calls=[];
 globalThis.fetch=async(url,options)=>{calls.push({url,options});return Response.json({ok:true})};
 try {
  const get=publisherAuthorityGet({GITHUB_TOKEN:'synthetic-only',TRIGGER_SOURCE:'github-watchdog'});
  for(const path of ['/repos/MeteoMartini/MID/branches/mid-stable','/repos/MeteoMartini/MID-Data/commits/'+('a'.repeat(40))+'/check-runs?check_name=tests&per_page=100'])await get(path);
  for(const call of calls){assert.equal(call.options.headers.Authorization,'Bearer synthetic-only');assert.equal(call.options.redirect,'error')}
  await assert.rejects(get('https://example.com/repos/MeteoMartini/MID/branches/mid-stable'),/API boundary/);
  assert.equal(calls.length,2);
 } finally {globalThis.fetch=original}
});

test('Cloudflare dispatch credentials are never forwarded to public authority reads', async () => {
 const original=globalThis.fetch;
 globalThis.fetch=async(url,options)=>{assert.equal(options.headers.Authorization,undefined);return Response.json({ok:true})};
 try {await publisherAuthorityGet({GITHUB_TOKEN:'synthetic-only',TRIGGER_SOURCE:'cloudflare-watchdog'})('/repos/MeteoMartini/MID/branches/mid-stable')}
 finally {globalThis.fetch=original}
});

test('native authority denial remains terminal with no anonymous retry or dispatch', async () => {
 const original=globalThis.fetch,calls=[];
 globalThis.fetch=async(url,options)=>{calls.push({url,options});return new Response(null,{status:403})};
 try {
  await assert.rejects(publisherAuthorityGet({GITHUB_TOKEN:'synthetic-only',TRIGGER_SOURCE:'github-watchdog'})('/repos/MeteoMartini/MID/branches/mid-stable'),/HTTP 403/);
  assert.equal(calls.length,1);assert.ok(calls.every(c=>!c.options.method||c.options.method==='GET'));
 } finally {globalThis.fetch=original}
});
const env = {GITHUB_TOKEN: 'synthetic-only', GITHUB_PUBLISHER_SHA: publisherSha};
const now = Date.parse('2026-12-14T20:00:00Z');
const run = (lane, minutes, extra = {}) => ({
  id: lane === 'full' ? 100 : 200,
  display_title: `MID native RUC ${lane}`,
  head_sha: publisherSha, head_branch: 'main',
  path: '.github/workflows/produce.yml',
  head_repository: {full_name: 'MeteoMartini/MID-Data'},
  created_at: new Date(now - minutes * 60_000).toISOString(),
  status: 'completed', conclusion: 'success', event: 'schedule', ...extra
});

async function observe(rows, {mainSha = publisherSha, protectedMain = true, publications = []} = {}) {
  const calls = [];
  const original = globalThis.fetch;
  globalThis.fetch = async (url, options) => {
    calls.push({url, options});
    assert.ok(url.startsWith('https://api.github.com/repos/MeteoMartini/MID-Data/'));
    if (url.endsWith('/branches/main')) {
      return Response.json({protected: protectedMain, commit: {sha: mainSha}});
    }
    if (url.endsWith('/dispatches')) return new Response(null, {status: 204});
    if (url.includes('/workflows/publish.yml/')) return Response.json({workflow_runs: publications});
    return Response.json({workflow_runs: rows});
  };
  try {
    return {decisions: await checkAndRecover(env, now), calls};
  } finally {
    globalThis.fetch = original;
  }
}

test('a current Fast run does not conceal missing Full coverage', async () => {
  const {decisions, calls} = await observe([run('fast', 5), run('full', 80)]);
  assert.equal(decisions[0].dispatched, true);
  assert.equal(decisions[1].dispatched, false);
  const posts = calls.filter(call => call.options.method === 'POST');
  assert.equal(posts.length, 1);
  assert.deepEqual(JSON.parse(posts[0].options.body), {ref: 'main', inputs: {
    expected_publisher_sha: publisherSha, lane: 'full', force: 'false',
    publish: 'true', trigger_source: 'cloudflare-watchdog'
  }});
});

test('active Full and current Fast preserve both original runs', async () => {
  const {decisions, calls} = await observe([
    run('full', 60, {status: 'in_progress', conclusion: null}), run('fast', 8)
  ]);
  assert.ok(decisions.every(item => !item.dispatched));
  assert.ok(calls.every(call => call.options.method !== 'POST'));
});

test('an original explicit dispatch retains the existing cooldown', async () => {
  const {decisions} = await observe([
    run('full', 6, {event: 'workflow_dispatch', conclusion: 'failure'}), run('fast', 5)
  ]);
  assert.equal(decisions[0].reason, 'dispatch-cooldown');
  assert.equal(decisions[0].dispatched, false);
});

test('a failed publication after a fresh producer is recovered once in its own lane', async () => {
  const publication = (minutes, extra = {}) => run('full', minutes, {
    display_title: 'MID independent RUC data full', path: '.github/workflows/publish.yml',
    event: 'workflow_dispatch', conclusion: 'failure', ...extra});
  // 51412986718 failed 25 minutes after its producer start; recovery took 42 minutes.
  const producers = [run('full', 28), run('fast', 5)];
  const lanes = async (rows, publications) => (await observe(rows, {publications})).decisions.map(d => [d.reason, d.dispatched]);
  assert.deepEqual(await lanes(producers, [publication(3)]), [['latest-publication-failed', true], ['fresh-run', false]]);
  for (const publications of [[publication(3, {conclusion: 'success'})], [publication(1, {status: 'in_progress', conclusion: null}), publication(3)],
    [publication(2, {conclusion: 'success'}), publication(3)], [publication(3, {head_sha: 'b'.repeat(40)})],
    [publication(3, {display_title: 'MID independent RUC data'})], [publication(3, {path: '.github/workflows/other.yml'})]]) {
    assert.deepEqual(await lanes(producers, publications), [['fresh-run', false], ['fresh-run', false]]);
  }
  assert.deepEqual((await lanes([run('full', 2), run('fast', 5)], [publication(3)]))[0], ['fresh-run', false]);
  assert.deepEqual((await lanes([run('full', 1, {status: 'in_progress', conclusion: null}), run('fast', 5)], [publication(3)]))[0], ['active-run', false]);
  assert.deepEqual((await lanes([run('full', 10, {event: 'workflow_dispatch'}), run('fast', 5)], [publication(3)]))[0], ['dispatch-cooldown', false]);
});

test('publisher drift and unprotected Main stop before any dispatch', async () => {
  await assert.rejects(observe([], {mainSha: 'b'.repeat(40)}), /publisher drift/);
  await assert.rejects(observe([], {protectedMain: false}), /publisher drift/);
});

test('missing reviewed publisher cannot authorize a recovery target', () => {
  assert.throws(() => config({}), /publisher SHA/);
  const fixed = config({...env, GITHUB_REPO: 'other', GITHUB_WORKFLOW: 'other.yml'});
  assert.equal(fixed.repo, 'MID-Data');
  assert.equal(fixed.workflow, 'produce.yml');
});

test('reviewed production profile permits observer-only Data SHA drift; unknown profile or changed ref stays HOLD',async()=>{
 const {publisherProfileFromRestTree}=await import('./src/index.js');
 const next='b'.repeat(40),treeSha='c'.repeat(40),root={
  sha:treeSha,truncated:false,tree:[
   {path:'.github',mode:'040000',type:'tree',sha:'d'.repeat(40)},
   {path:'tools',mode:'040000',type:'tree',sha:'e'.repeat(40)},
   {path:'observer',mode:'040000',type:'tree',sha:'f'.repeat(40)},
   {path:'README.md',mode:'100644',type:'blob',sha:'1'.repeat(40)}
  ]};
 const profile=await publisherProfileFromRestTree(root);
 assert.equal(profile,await publisherProfileFromRestTree({...root,tree:root.tree.map(v=>v.path==='observer'?{...v,sha:'2'.repeat(40)}:v)}));
 assert.notEqual(profile,await publisherProfileFromRestTree({...root,tree:root.tree.map(v=>v.path==='tools'?{...v,sha:'2'.repeat(40)}:v)}));
 const invoke=async({allowed=[profile],drift=false}={})=>{
  const original=globalThis.fetch,calls=[];let branchReads=0;
  globalThis.fetch=async(url,options)=>{
   calls.push({url,options});assert.equal(options.redirect,'error');
   if(url.endsWith('/branches/main'))return Response.json({protected:true,commit:{sha:drift&&++branchReads>1?'9'.repeat(40):next}});
   if(url.endsWith('/git/commits/'+next))return Response.json({sha:next,tree:{sha:treeSha}});
   if(url.endsWith('/git/trees/'+treeSha))return Response.json(root);
   if(url.endsWith('/dispatches'))return new Response(null,{status:204});
   return Response.json({workflow_runs:[run('fast',5,{head_sha:next})]});
  };
  try{const decisions=await checkAndRecover({...env,GITHUB_PUBLISHER_PROFILES:JSON.stringify(allowed)},now);return{decisions,calls}}finally{globalThis.fetch=original}
 };
 const result=await invoke();
 const posted=result.calls.filter(c=>c.options.method==='POST');
 assert.equal(posted.length,1);assert.equal(JSON.parse(posted[0].options.body).inputs.expected_publisher_sha,next);
 await assert.rejects(invoke({allowed:['0'.repeat(64)]}),/profile drift/);
 await assert.rejects(invoke({drift:true}),/drift before dispatch/);
 await assert.rejects(publisherProfileFromRestTree({...root,tree:root.tree.map(v=>v.path==='observer'?{...v,mode:'120000',type:'blob'}:v)}),/observer namespace type/);
});

test('dynamic recovery requires promoted immutable signer, exact owner marker and original GitHub check',async()=>{
 const {publisherProfileFromRestTree}=await import('./src/index.js');
 const next='b'.repeat(40),treeSha='c'.repeat(40),head='d'.repeat(40),stable='e'.repeat(40),signer='26b6dfea910474bbbdb5c2503617700e224a9bd8',id=1495237160;
 const tree={sha:treeSha,truncated:false,tree:[{path:'.github',mode:'040000',type:'tree',sha:'1'.repeat(40)},{path:'tools',mode:'040000',type:'tree',sha:'2'.repeat(40)}]};
 const profile=await publisherProfileFromRestTree(tree),dataRoot='https://api.github.com/repos/MeteoMartini/MID-Data';
 async function invoke({approved=true,promoted=true,foreignCheck=false,source='github-watchdog',rows=[run('fast',5,{head_sha:next})]}={}){
  const calls=[],orig=globalThis.fetch;
  globalThis.fetch=async(url,options)=>{
   calls.push({url,options});
   if(url.includes('/repos/MeteoMartini/MID/branches/mid-stable'))return Response.json({protected:true,commit:{sha:stable}});
   if(url.includes('/repos/MeteoMartini/MID/contents/contracts/'))return Response.json({content:Buffer.from(JSON.stringify({repository:'MeteoMartini/MID-Data',activationQualified:true,publisherAuthoritySignerSha:promoted?signer:'z'})).toString('base64')});
   if(url.endsWith('/branches/main'))return Response.json({name:'main',protected:true,commit:{sha:next}});
   if(url.endsWith('/git/commits/'+next))return Response.json({sha:next,tree:{sha:treeSha}});
   if(url.endsWith('/git/commits/'+head))return Response.json({sha:head,tree:{sha:treeSha}});
   if(url.endsWith('/git/trees/'+treeSha))return Response.json(tree);
   const pr={number:13,merged_at:'2026-12-14T19:00:00Z',merged:true,state:'closed',merge_commit_sha:next,base:{ref:'main',repo:{id}},head:{sha:head,repo:{id}}};
   if(url.includes('/commits/'+next+'/pulls?'))return Response.json([pr]);
   if(url.endsWith('/pulls/13'))return Response.json(pr);
   if(url.includes('/issues/13/comments?'))return Response.json(approved?[{id:123,user:{id:75040651,type:'User'},author_association:'OWNER',created_at:'2026-12-14T19:01:00Z',updated_at:'2026-12-14T19:01:00Z',body:['MID_DATA_PUBLISHER_AUTHORITY_V1',next,treeSha,profile].join(' ')}]:[]);
   if(url.includes('/actions/runs?event=pull_request'))return Response.json({total_count:1,workflow_runs:[{id:456,run_attempt:1,path:'.github/workflows/publish.yml',event:'pull_request',head_sha:head,head_repository:{id},status:'completed',conclusion:'success'}]});
   if(url.includes('/actions/runs/456/attempts/1/jobs'))return Response.json({total_count:1,jobs:[{id:789,name:'tests',head_sha:head,run_id:456,run_attempt:1,status:'completed',conclusion:'success',steps:[{name:'Native read-only observer qualification',conclusion:'success'}]}]});
   if(url.includes('/commits/'+head+'/check-runs?'))return Response.json({total_count:1,check_runs:[{id:789,name:'tests',head_sha:head,app:{id:foreignCheck?1:15368},status:'completed',conclusion:'success',details_url:'https://github.com/MeteoMartini/MID-Data/actions/runs/456/job/789'}]});
   if(url.endsWith('/dispatches'))return new Response(null,{status:204});
   assert.ok(url.startsWith(dataRoot));return Response.json({workflow_runs:rows});
  };
  try{const decisions=await checkAndRecover({...env,GITHUB_PUBLISHER_PROFILES:JSON.stringify(['0'.repeat(64)]),GITHUB_PUBLISHER_AUTHORITY_SIGNER_SHA:signer,TRIGGER_SOURCE:source},now);return{decisions,calls}}finally{globalThis.fetch=orig}
 }
 const x=await invoke();assert.equal(x.decisions[0].dispatched,true);assert.equal(x.calls.filter(c=>c.options.method==='POST').length,1);assert.equal(JSON.parse(x.calls.find(c=>c.options.method==='POST').options.body).inputs.expected_publisher_sha,next);
 for(const options of [{approved:false},{promoted:false},{foreignCheck:true}])await assert.rejects(invoke(options),/not independently approved|not promoted/);
 // The external Worker needs no anonymous authority read: one start for both lanes.
 const external=await invoke({source:'cloudflare-watchdog',rows:[]}),posts=external.calls.filter(c=>c.options.method==='POST');
 assert.deepEqual(posts.map(c=>[c.url,JSON.parse(c.options.body)]),[[dataRoot+'/actions/workflows/mid-ruc-schedule-watchdog.yml/dispatches',{ref:'main'}]]);
 assert.ok(external.decisions.every(d=>d.delegated&&!d.dispatched));
 assert.ok(external.calls.every(c=>c.options.headers.Authorization&&!c.url.includes('/repos/MeteoMartini/MID/')));
 const quiet=await invoke({source:'cloudflare-watchdog',rows:[run('fast',5,{head_sha:next}),run('full',5,{head_sha:next})]});
 assert.ok(quiet.calls.every(c=>c.options.method!=='POST'));
 assert.throws(()=>config({...env,GITHUB_PUBLISHER_AUTHORITY_SIGNER_SHA:'d'.repeat(40)}),/signer not qualified/);
});

// Production Workers must support the existing redirect:'error' protection.
test('watchdog deployment opts into fail-closed fetch redirects', async () => {
  const {readFile} = await import('node:fs/promises');
  const config = await readFile(new URL('./wrangler.toml', import.meta.url), 'utf8');
  assert.match(config, /^compatibility_flags\s*=\s*\[\s*"fetch_redirect_error"\s*\]$/m);
});

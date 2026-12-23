import {inspectPublisherApproval} from './publisher-authority.js';
const ACTIVE_STATUSES = new Set(['queued', 'in_progress', 'waiting', 'pending', 'requested']);
const FAILED_CONCLUSIONS = new Set(['failure', 'cancelled', 'timed_out', 'action_required', 'startup_failure']);

function positiveInt(value, fallback) {
  const parsed = Number.parseInt(String(value ?? ''), 10);
  return Number.isFinite(parsed) && parsed > 0 ? parsed : fallback;
}

function runTimeMs(run) {
  const started = Date.parse(String(run?.run_started_at ?? ''));
  const parsed = Number.isFinite(started) ? started : Date.parse(String(run?.created_at ?? ''));
  return Number.isFinite(parsed) ? parsed : 0;
}

export async function discardStaleUnstartedRuns(runs, nowMs, staleMinutes, loadJobs) {
  const kept=[];
  for (const run of runs) {
    const stamp=runTimeMs(run);
    if (['queued','pending','requested'].includes(run?.status) && stamp && nowMs-stamp>staleMinutes*60000 && Number.isSafeInteger(run.id) && run.id>0) {
      const payload=await loadJobs(run.id);
      if (payload?.total_count===0 && Array.isArray(payload.jobs) && payload.jobs.length===0) continue;
    }
    kept.push(run);
  }
  return kept;
}

export function decideRecovery(runs, nowMs, staleMinutes = 42, cooldownMinutes = 18) {
  const list = Array.isArray(runs) ? [...runs].sort((a,b)=>runTimeMs(b)-runTimeMs(a)) : [];
  const active = list.find(run => ACTIVE_STATUSES.has(String(run?.status ?? '')));
  if (active) {
    return { action: 'noop', reason: 'active-run', run: active };
  }

  const recentDispatch = list.find(run => String(run?.event ?? '') === 'workflow_dispatch');
  const recentDispatchMs = runTimeMs(recentDispatch);
  if (recentDispatchMs && nowMs - recentDispatchMs < cooldownMinutes * 60_000) {
    return { action: 'noop', reason: 'dispatch-cooldown', run: recentDispatch };
  }

  const latest = list[0];
  if (!latest) {
    return { action: 'dispatch', reason: 'no-runs' };
  }

  const latestMs = runTimeMs(latest);
  const ageMinutes = latestMs ? Math.max(0, (nowMs - latestMs) / 60_000) : Number.POSITIVE_INFINITY;
  const failed = FAILED_CONCLUSIONS.has(String(latest?.conclusion ?? ''));
  if (!failed && ageMinutes <= staleMinutes) {
    return { action: 'noop', reason: 'fresh-run', run: latest, ageMinutes };
  }

  return {
    action: 'dispatch',
    reason: failed ? 'latest-run-failed' : 'stale-run',
    run: latest,
    ageMinutes
  };
}

// A producer can succeed while its publication fails; the public data then age
// although the producer looks fresh. A later producer start supersedes the
// failure, so each failed publication causes at most one recovery.
export function decidePublicationRecovery(decision, producers, publications, nowMs, cooldownMinutes = 18) {
  if (decision.reason !== 'fresh-run') return decision;
  const newest = list => [...list].sort((a,b)=>runTimeMs(b)-runTimeMs(a))[0];
  const publication = newest(publications), producer = newest(producers);
  if (!publication || ACTIVE_STATUSES.has(publication.status) || !FAILED_CONCLUSIONS.has(String(publication.conclusion ?? '')))return decision;
  if (runTimeMs(producer) > runTimeMs(publication)) return decision;
  if (producers.some(run => run.event === 'workflow_dispatch' && nowMs-runTimeMs(run) < cooldownMinutes*60_000)) {
    return {action: 'noop', reason: 'dispatch-cooldown', run: publication};
  }
  return {action: 'dispatch', reason: 'latest-publication-failed', run: publication};
}

// Authenticated GitHub REST root inventory. Same canonical profile as the
// application-side proof verifier; no generic repository/ref allowlist.
export async function publisherProfileFromRestTree(tree){
 if(tree?.truncated!==false||!Array.isArray(tree.tree)||tree.tree.length<1||tree.tree.length>128)throw Error('Publisher profile tree incomplete');
 const names=new Set(),rows=[];
 for(const item of tree.tree){
  const name=item?.path,mode=item?.mode==='040000'?'40000':item?.mode,oid=item?.sha;
  if(typeof name!=='string'||!/^[A-Za-z0-9._-]{1,128}$/.test(name)||['.','..'].includes(name)||names.has(name)||
     !['40000','100644','100755','120000','160000'].includes(mode)||typeof oid!=="string"||!(/^[a-f0-9]{40}$/.test(oid))||/^0+$/.test(oid)||
     item.type!==({'40000':'tree','160000':'commit'}[mode]||'blob'))throw Error('Publisher profile root entry');
  names.add(name);rows.push([mode,name,oid]);
 }
 for(const path of ['.github','tools'])if(!rows.some(r=>r[0]==='40000'&&r[1]===path))throw Error('Publisher profile missing production namespace');
 const kept=rows.filter(([mode,name])=>{
  if(name==='observer'){if(mode!=='40000')throw Error('Publisher observer namespace type');return false}
  if(name==='README.md'){if(mode!=='100644')throw Error('Publisher README type');return false}
  return true;
 }).sort((a,b)=>a[1]<b[1]?-1:a[1]>b[1]?1:0);
 const bytes=new TextEncoder().encode(JSON.stringify(['mid.data.publisher-profile.v1',kept]));
 return Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',bytes)),b=>b.toString(16).padStart(2,'0')).join('');
}

export function config(env) {
  if (!/^[a-f0-9]{40}$/.test(env.GITHUB_PUBLISHER_SHA || '')) {
    throw new Error('Exact reviewed MID-Data publisher SHA is missing');
  }
  const profiles=env.GITHUB_PUBLISHER_PROFILES?JSON.parse(env.GITHUB_PUBLISHER_PROFILES):[];
  if(!Array.isArray(profiles)||profiles.length>4||new Set(profiles).size!==profiles.length||
     profiles.some(p=>typeof p!=="string"||!(/^[a-f0-9]{64}$/.test(p))))throw Error('Publisher profile authority malformed');
  const signer=env.GITHUB_PUBLISHER_AUTHORITY_SIGNER_SHA||'';
  if(signer&&signer!=='26b6dfea910474bbbdb5c2503617700e224a9bd8')throw Error('Publisher authority signer not qualified');
  return {
    owner: 'MeteoMartini',
    repo: 'MID-Data',
    workflow: 'produce.yml',
    ref: 'main',
    publisherSha: env.GITHUB_PUBLISHER_SHA,
    publisherProfiles: profiles,
    publisherAuthoritySignerSha: signer,
    triggerSource: env.TRIGGER_SOURCE === 'github-watchdog' ? 'github-watchdog' : 'cloudflare-watchdog',
    staleMinutes: positiveInt(env.STALE_MINUTES, 42),
    cooldownMinutes: positiveInt(env.DISPATCH_COOLDOWN_MINUTES, 18)
  };
}

function githubHeaders(env) {
  const token = String(env.GITHUB_TOKEN || '').trim();
  if (!token) throw new Error('GITHUB_TOKEN secret is missing');
  return {
    Authorization: `Bearer ${token}`,
    Accept: 'application/vnd.github+json',
    'X-GitHub-Api-Version': '2022-11-28',
    'User-Agent': 'MID-RUC-External-Watchdog'
  };
}

async function githubRequest(env, url, init = {}) {
  const response = await fetch(url, {
    ...init,
    redirect: 'error',
    headers: {
      ...githubHeaders(env),
      ...(init.headers || {})
    }
  });
  if (!response.ok) {
    const detail = (await response.text()).slice(0, 500);
    throw new Error(`GitHub API ${response.status}: ${detail}`);
  }
  if (response.status === 204) return null;
  return response.json();
}

// Use only the already supplied native GitHub workflow token for its public
// authority reads. Cloudflare's dispatch token stays on its existing boundary.
// Denials remain terminal; never fall back anonymously or repeat a POST.
export function publisherAuthorityGet(env) {
 const headers={Accept:'application/vnd.github+json','X-GitHub-Api-Version':'2022-11-28','User-Agent':'MID-RUC-Authority-Readback'};
 if(env.TRIGGER_SOURCE==='github-watchdog')Object.assign(headers,githubHeaders(env));
 return async path=>{
  const u=new URL(path,'https://api.github.com');
  if(u.origin!=='https://api.github.com'||(!u.pathname.startsWith('/repos/MeteoMartini/MID-Data/')&&!u.pathname.startsWith('/repos/MeteoMartini/MID/')))throw Error('Publisher authority API boundary');
  const r=await fetch(u.toString(),{redirect:'error',signal:AbortSignal.timeout(15000),headers});
  if(!r.ok)throw Error('Publisher authority public readback HTTP '+r.status);return r.json();
 };
}

export async function checkAndRecover(env, nowMs = Date.now()) {
  const cfg = config(env);
  const workflow = encodeURIComponent(cfg.workflow);
  const branch = encodeURIComponent(cfg.ref);
  const runsUrl = `https://api.github.com/repos/${encodeURIComponent(cfg.owner)}/${encodeURIComponent(cfg.repo)}/actions/workflows/${workflow}/runs?branch=${branch}&per_page=30`;
  const payload = await githubRequest(env, runsUrl);
  if (!Array.isArray(payload?.workflow_runs)) throw new Error('Invalid RUC run list');
  const root = `https://api.github.com/repos/${cfg.owner}/${cfg.repo}`;
  const published = await githubRequest(env, `${root}/actions/workflows/publish.yml/runs?branch=${branch}&event=workflow_dispatch&per_page=30`);
  if (!Array.isArray(published?.workflow_runs)) throw new Error('Invalid RUC publication list');
  const current = await githubRequest(env, `${root}/branches/main`);
  const effectiveSha=current.commit?.sha;
  if (current.protected !== true || !/^[a-f0-9]{40}$/.test(effectiveSha??''))throw Error('MID-Data publisher drift; watchdog recovery held');
  let dynamicProfile=null;
  if(effectiveSha!==cfg.publisherSha){
    if(!cfg.publisherProfiles.length&&!cfg.publisherAuthoritySignerSha)throw Error('MID-Data publisher drift; watchdog recovery held');
    const commit=await githubRequest(env,`${root}/git/commits/${effectiveSha}`);
    const treeSha=commit?.tree?.sha;
    if(commit?.sha!==effectiveSha||!(/^[a-f0-9]{40}$/.test(treeSha??'')))throw Error('MID-Data publisher commit identity');
    const tree=await githubRequest(env,`${root}/git/trees/${treeSha}`);
    if(tree.sha!==treeSha)throw Error('MID-Data publisher tree drift');
    const profile=await publisherProfileFromRestTree(tree);
    if(!cfg.publisherProfiles.includes(profile)){
      if(!cfg.publisherAuthoritySignerSha)throw Error('MID-Data publisher profile drift; watchdog recovery held');
      dynamicProfile=profile;
    }
  }
  const runs = await discardStaleUnstartedRuns(payload.workflow_runs, nowMs, cfg.staleMinutes, id=>githubRequest(env, `https://api.github.com/repos/${encodeURIComponent(cfg.owner)}/${encodeURIComponent(cfg.repo)}/actions/runs/${id}/jobs?filter=latest&per_page=1`));
  const decisions = [];
  let dynamicApproved=false;
  // Anonymous authority reads from Cloudflare's shared addresses regularly hit
  // GitHub's rate limit (HTTP 403). Start the existing GitHub watchdog instead:
  // it repeats this decision and the full authority check with its own token.
  const delegate = Boolean(dynamicProfile) && cfg.triggerSource === 'cloudflare-watchdog';
  let delegated = false;
  for (const lane of ['full', 'fast']) {
    const original = runs.filter(run => run.head_sha === effectiveSha
      && run.head_branch === 'main' && run.path === '.github/workflows/produce.yml'
      && run.head_repository?.full_name === 'MeteoMartini/MID-Data'
      && run.display_title === `MID native RUC ${lane}`);
    const publications = published.workflow_runs.filter(run => run.head_sha === effectiveSha
      && run.head_branch === 'main' && run.path === '.github/workflows/publish.yml'
      && run.head_repository?.full_name === 'MeteoMartini/MID-Data'
      && run.display_title === `MID independent RUC data ${lane}`);
    const decision = decidePublicationRecovery(
      decideRecovery(original, nowMs, cfg.staleMinutes, cfg.cooldownMinutes),
      original, publications, nowMs, cfg.cooldownMinutes);
    if (decision.action === 'dispatch' && delegate) {
      if (!delegated) {
        await githubRequest(env, `${root}/actions/workflows/mid-ruc-schedule-watchdog.yml/dispatches`, {
          method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({ref: cfg.ref})
        });
        delegated = true;
        console.warn(`MID-Data GitHub watchdog started (${lane}: ${decision.reason})`);
      }
    } else if (decision.action === 'dispatch') {
      if(dynamicProfile&&!dynamicApproved){
        // Public metadata only; existing token is not broadened. No anonymous
        // fallback for writes; if GitHub denies reads, fail closed before POST.
        const publicGet=publisherAuthorityGet(env);
        const stable=await publicGet('/repos/MeteoMartini/MID/branches/mid-stable');
        if(stable.protected!==true||!/^[a-f0-9]{40}$/.test(stable.commit?.sha??''))throw Error('Publisher authority protected app Stable');
        const raw=await publicGet('/repos/MeteoMartini/MID/contents/contracts/ruc-data-publisher.json?ref='+stable.commit.sha);
        const authority=JSON.parse(new TextDecoder().decode(Uint8Array.from(atob(raw.content.replace(/\s/g,'')),c=>c.charCodeAt(0))));
        if(authority.repository!=='MeteoMartini/MID-Data'||authority.activationQualified!==true||authority.publisherAuthoritySignerSha!==cfg.publisherAuthoritySignerSha)throw Error('Publisher authority not promoted');
        const accepted=await inspectPublisherApproval({get:publicGet,sha:effectiveSha,profileForTree:publisherProfileFromRestTree});
        if(accepted.profileSha256!==dynamicProfile)throw Error('Publisher authority profile drift before recovery');
        dynamicApproved=true;
      }
      const latest=await githubRequest(env,`${root}/branches/main`);
      if(latest.protected!==true||latest.commit?.sha!==effectiveSha)throw Error('MID-Data publisher drift before dispatch');
      await githubRequest(env, `${root}/actions/workflows/${workflow}/dispatches`, {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({ref: cfg.ref, inputs: {
          expected_publisher_sha: effectiveSha, lane, force: 'false',
          publish: 'true', trigger_source: cfg.triggerSource
        }})
      });
      console.warn(`MID-Data ${lane} recovery dispatched (${decision.reason})`);
    }
    decisions.push({lane, ...decision, dispatched: decision.action === 'dispatch' && !delegate, delegated: decision.action === 'dispatch' && delegate});
  }
  return decisions;
}

export default {
  async scheduled(_controller, env, ctx) {
    ctx.waitUntil(checkAndRecover(env).catch(error => {
      console.error(`MID RUC external watchdog failed: ${error instanceof Error ? error.message : String(error)}`);
      throw error;
    }));
  },

  async fetch() {
    return Response.json({
      service: 'MID RUC external watchdog',
      scheduler: 'Cloudflare Cron Trigger',
      interval: '10 minutes',
      status: 'configured'
    }, {
      headers: {'Cache-Control': 'no-store'}
    });
  }
};

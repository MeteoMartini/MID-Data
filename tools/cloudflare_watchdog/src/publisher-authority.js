// Read-only recovery admission, mirrored from the pinned independent MID
// authority signer policy 26b6dfea910474bbbdb5c2503617700e224a9bd8.
// Never issues a certificate and cannot publish or authorize a data artifact.
const REPO='MeteoMartini/MID-Data', ID=1495237160, OWNER=75040651, APP=15368;
const sha40=v=>typeof v==='string'&&/^[a-f0-9]{40}$/.test(v);
const positive=v=>Number.isSafeInteger(v)&&v>0;
const absent=()=>{throw Error('Publisher authority not independently approved')};
async function approvedComment({get,pr,sha,treeSha,profileSha256,mergedAt}){
 const suffix=[sha,treeSha,profileSha256].join(' ');
 const comments=await get('/repos/'+REPO+'/issues/'+pr+'/comments?per_page=100');
 if(!Array.isArray(comments)||comments.length===100||!Number.isFinite(Date.parse(mergedAt)))absent();
 const owner=c=>c?.user?.id===OWNER&&c.user.type==='User'&&c.author_association==='OWNER'&&positive(c.id);
 if(comments.some(c=>owner(c)&&c.body==='MID_DATA_PUBLISHER_AUTHORITY_REVOKE_V1 '+suffix))absent();
 const found=comments.filter(c=>owner(c)&&c.body==='MID_DATA_PUBLISHER_AUTHORITY_V1 '+suffix&&
   c.created_at===c.updated_at&&Date.parse(c.created_at)>=Date.parse(mergedAt));
 if(found.length!==1)absent();
 return found[0].id;
}
export async function inspectPublisherApproval({get,sha,profileForTree}){
 if(!sha40(sha)||typeof profileForTree!=='function')absent();
 const root='/repos/'+REPO;
 const branch=async()=>{const b=await get(root+'/branches/main');if(b.name!=='main'||b.protected!==true||b.commit?.sha!==sha)absent()};
 await branch();
 const commit=await get(root+'/git/commits/'+sha);
 const treeSha=commit?.tree?.sha;
 if(commit?.sha!==sha||!sha40(treeSha))absent();
 const tree=await get(root+'/git/trees/'+treeSha);
 if(tree.sha!==treeSha)absent();
 const profileSha256=await profileForTree(tree);
 const prs=await get(root+'/commits/'+sha+'/pulls?per_page=100');
 if(!Array.isArray(prs)||prs.length===100)absent();
 const candidates=prs.filter(p=>p?.merged_at&&p.merge_commit_sha===sha&&p.base?.ref==='main'&&p.base?.repo?.id===ID&&p.head?.repo?.id===ID&&positive(p.number));
 if(candidates.length!==1)absent();
 const pr=candidates[0].number,p=await get(root+'/pulls/'+pr);
 if(p?.number!==pr||p.merged!==true||p.state!=='closed'||p.merge_commit_sha!==sha||p.base?.ref!=='main'||p.base?.repo?.id!==ID||p.head?.repo?.id!==ID||!sha40(p.head?.sha))absent();
 const headSha=p.head.sha,head=await get(root+'/git/commits/'+headSha);
 // Strict required checks must cover the exact merged tree, not an earlier
 // PR version with a different tree or a synthetic test name on another ref.
 if(head.sha!==headSha||head.tree?.sha!==treeSha)absent();
 const ownerCommentId=await approvedComment({get,pr,sha,treeSha,profileSha256,mergedAt:p.merged_at});
 const runs=await get(root+'/actions/runs?event=pull_request&head_sha='+headSha+'&per_page=100');
 if(!Array.isArray(runs?.workflow_runs)||runs.total_count>100)absent();
 const passed=runs.workflow_runs.filter(r=>r?.path==='.github/workflows/publish.yml'&&r.event==='pull_request'&&r.head_sha===headSha&&r.head_repository?.id===ID&&r.conclusion==='success'&&r.status==='completed'&&positive(r.id)&&positive(r.run_attempt))
  .sort((a,b)=>b.id-a.id||b.run_attempt-a.run_attempt);
 if(!passed.length)absent();
 const r=passed[0];
 const jobs=await get(root+'/actions/runs/'+r.id+'/attempts/'+r.run_attempt+'/jobs?per_page=100');
 if(!Array.isArray(jobs?.jobs)||jobs.total_count>100)absent();
 const tests=jobs.jobs.filter(j=>j.name==='tests'&&j.head_sha===headSha&&j.run_id===r.id&&j.run_attempt===r.run_attempt&&j.conclusion==='success'&&j.status==='completed'&&Array.isArray(j.steps)&&j.steps.some(s=>s.conclusion==='success'&&s.name==='Native read-only observer qualification'));
 if(tests.length!==1)absent();
 // Require original successful GitHub Actions required check attached to the
 // same exact head. Do not equate any third-party status named "tests".
 const checks=await get(root+'/commits/'+headSha+'/check-runs?check_name=tests&per_page=100');
 if(!Array.isArray(checks?.check_runs)||checks.total_count>100||!checks.check_runs.some(c=>c.name==='tests'&&c.head_sha===headSha&&c.app?.id===APP&&c.status==='completed'&&c.conclusion==='success'&&c.details_url==='https://github.com/'+REPO+'/actions/runs/'+r.id+'/job/'+tests[0].id))absent();
 await branch();
 return {publisherSha:sha,treeSha,profileSha256,pr,headSha,ownerCommentId,ciRunId:r.id,ciRunAttempt:r.run_attempt};
}

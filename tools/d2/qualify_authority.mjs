// A native candidate may sign only after the actual protected Data main has
// exact Owner/PR/tree/CI authorization. Nothing here publishes model data.
import {inspectPublisherAuthority} from '../../.mid/tools/ruc/publisher_authority_policy.mjs';
import {writeFile} from 'node:fs/promises';
const e=process.env,sha=e.GITHUB_SHA;
if(e.GITHUB_REPOSITORY!=='MeteoMartini/MID-Data'||e.GITHUB_REF!=='refs/heads/main'||e.GITHUB_REF_PROTECTED!=='true'||e.GITHUB_EVENT_NAME!=='workflow_dispatch'||e.EXPECTED_PUBLISHER_SHA!==sha||e.GITHUB_WORKFLOW_SHA!==sha||e.GITHUB_WORKFLOW_REF!=='MeteoMartini/MID-Data/.github/workflows/d2-original-qualification.yml@refs/heads/main')throw Error('D2 candidate protected caller mismatch');
const get=async path=>{
 const u=new URL(path,'https://api.github.com');
 if(u.origin!=='https://api.github.com'||!u.pathname.startsWith('/repos/MeteoMartini/MID-Data/'))throw Error('D2 candidate authority API boundary');
 const r=await fetch(u,{redirect:'error',signal:AbortSignal.timeout(15000),headers:{Authorization:'Bearer '+e.GH_TOKEN,Accept:'application/vnd.github+json','X-GitHub-Api-Version':'2022-11-28','User-Agent':'MID-Data-D2-qualification'}});
 if(!r.ok)throw Error('D2 candidate authority GET '+r.status);return r.json();
};
const q=await inspectPublisherAuthority({get,sha,runId:Number(e.GITHUB_RUN_ID),runAttempt:Number(e.GITHUB_RUN_ATTEMPT)});
await writeFile(process.argv[2],JSON.stringify(q)+'\n',{flag:'wx',mode:0o600});

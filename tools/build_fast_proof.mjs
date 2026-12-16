import {readFile,writeFile} from 'node:fs/promises';
import {webcrypto,createHash} from 'node:crypto';
import {independentFastAudience,verifyIndependentFastOidcProof} from '../.mid/tools/ruc/independent_fast_oidc.mjs';
import {collectPublisherGitProfile} from '../.mid/tools/ruc/publisher_profile_git.mjs';
// Target layout places the exact promoted MID checkout in .mid/.

const env=process.env;
if(env.GITHUB_REPOSITORY!=='MeteoMartini/MID-Data'||env.GITHUB_REF!=='refs/heads/main'||env.GITHUB_EVENT_NAME!=='workflow_dispatch'||!/^[a-f0-9]{40}$/.test(env.GITHUB_SHA??'')||!/^[a-f0-9]{40}$/.test(env.MID_DECODER_SHA??''))throw Error('Independent Fast signer host');
if(env.GITHUB_REF_PROTECTED!=='true'||env.GITHUB_WORKFLOW_SHA!==env.GITHUB_SHA)throw Error('Independent Fast signer protected workflow identity');
const authority=JSON.parse(await readFile('.mid/contracts/ruc-data-publisher.json','utf8'));
if(authority.repository!=='MeteoMartini/MID-Data'||authority.activationQualified!==true||
   !/^[a-f0-9]{40}$/.test(authority.publisherSha??''))throw Error('Independent Fast signer authority');
const binding=await collectPublisherGitProfile({sha:env.GITHUB_SHA});
const dynamic=env.MID_PUBLISHER_AUTHORITY_MODE==='dynamic';
if(dynamic){
 if(typeof authority.publisherAuthoritySignerSha!=='string'||!/^[a-f0-9]{40}$/.test(authority.publisherAuthoritySignerSha))throw Error('Independent Fast authority signer not promoted');
}else if(!Array.isArray(authority.publisherProfiles)||!authority.publisherProfiles.includes(binding.publisherProfileSha256))throw Error('Independent Fast production profile not promoted');
const proof=JSON.parse(await readFile('fast-admission.json','utf8'));
const nativeBytes=await readFile('site/fast/paged-shadow.json');
if(createHash('sha256').update(nativeBytes).digest('hex')!==proof.fastManifestSha256)throw Error('Independent Fast admitted manifest mismatch');
const payload={schema:'mid.ruc.fast-oidc-proof.v2',manifestSha256:proof.fastManifestSha256,run:proof.run,publisherSha:env.GITHUB_SHA,decoderSha:env.MID_DECODER_SHA,runId:Number(env.GITHUB_RUN_ID),runAttempt:Number(env.GITHUB_RUN_ATTEMPT),...(dynamic?{publisherAuthority:JSON.parse(await readFile('.authority-receipt/publisher-authority.json','utf8'))}:{publisherProfile:binding.publisherProfile})};
const target=new URL(env.ACTIONS_ID_TOKEN_REQUEST_URL);
if(target.protocol!=='https:'||!target.hostname.endsWith('.actions.githubusercontent.com')||target.username||target.password)throw Error('Independent Fast issuer endpoint');
target.searchParams.set('audience',independentFastAudience(payload.manifestSha256,payload.decoderSha));
const get=async(url,headers)=>{const r=await fetch(url,{headers,redirect:'error',signal:AbortSignal.timeout(15000)});if(!r.ok)throw Error('Independent issuer HTTP '+r.status);return r.json()};
const protectedMain=async()=>{
 const b=await get('https://api.github.com/repos/MeteoMartini/MID-Data/branches/main',{
  Authorization:'Bearer '+env.GH_TOKEN,Accept:'application/vnd.github+json','X-GitHub-Api-Version':'2022-11-28','User-Agent':'MID-Data-profile-signer'});
 if(b.name!=='main'||b.protected!==true||b.commit?.sha!==env.GITHUB_SHA)throw Error('Publisher protected Main drift');
};
await protectedMain();
payload.oidcToken=(await get(target,{Authorization:'Bearer '+env.ACTIONS_ID_TOKEN_REQUEST_TOKEN})).value;
await protectedMain();
const jwks=await get('https://token.actions.githubusercontent.com/.well-known/jwks',{Accept:'application/json'});
const accepted=await verifyIndependentFastOidcProof(payload,jwks,{publisherSha:authority.publisherSha,publisherProfiles:authority.publisherProfiles,publisherAuthoritySignerSha:authority.publisherAuthoritySignerSha});
if(!accepted||accepted.publisherProfileSha256!==binding.publisherProfileSha256)throw Error('Independent profile issuer signature rejected');
if(Buffer.byteLength(JSON.stringify(payload)+'\n')>16000)throw Error('Independent Fast proof exceeds existing bounded transfer');
await writeFile('site/fast/publisher-proof.v3.json',JSON.stringify(payload)+'\n',{flag:'wx'});
const native=JSON.parse(nativeBytes);
await writeFile('admission.json',JSON.stringify({schema:'mid.independent-fast-admission.v1',publisherSha:payload.publisherSha,decoderSha:payload.decoderSha,runId:payload.runId,runAttempt:payload.runAttempt,run:payload.run,manifestSha256:payload.manifestSha256,sourceGribSha256:native.sourceGribSha256,sourceNativeBytes:native.sourceNativeBytes,issuerSignatureVerified:true,publicationVerified:false})+'\n');

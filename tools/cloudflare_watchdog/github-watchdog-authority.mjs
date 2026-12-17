// Use the same reviewed App authority contract as the Cloudflare watchdog.
// The workflow's own SHA is provenance, not publisher permission.
const BASE='https://api.github.com/repos/MeteoMartini/MID/';
export async function promotedWatchdogEnvironment(env,fetchImpl=fetch){
 // The existing workflow-scoped token is already present; use it for the
 // same two public read-only GitHub endpoints. No new scopes, public fallback,
 // redirects or token forwarding to the weather service.
 const token=env.GITHUB_TOKEN;
 if(typeof token!=='string'||!token||/\s/.test(token))throw Error('Existing GitHub watchdog token required');
 const get=async path=>{
  if(path!=='branches/mid-stable'&&!/^contents\/contracts\/ruc-data-publisher\.json\?ref=[a-f0-9]{40}$/.test(path))throw Error('Promoted authority read boundary');
  const r=await fetchImpl(BASE+path,{redirect:'error',signal:AbortSignal.timeout(15000),headers:{Authorization:'Bearer '+token,Accept:'application/vnd.github+json','X-GitHub-Api-Version':'2022-11-28','User-Agent':'MID-Data-GitHub-Watchdog-Authority'}});
  if(!r.ok)throw Error('Promoted App authority readback '+r.status);return r.json();
 };
 const stable=await get('branches/mid-stable');
 const sha=stable.commit?.sha;
 if(stable.name!=='mid-stable'||stable.protected!==true||!(/^[a-f0-9]{40}$/.test(sha??'')))throw Error('Protected App Stable authority unavailable');
 const raw=await get('contents/contracts/ruc-data-publisher.json?ref='+sha);
 if(raw?.encoding!=='base64'||typeof raw.content!=='string'||raw.content.length>10000)throw Error('Promoted authority JSON identity');
 const a=JSON.parse(Buffer.from(raw.content,'base64').toString('utf8'));
 if(a.repository!=='MeteoMartini/MID-Data'||a.activationQualified!==true||!(/^[a-f0-9]{40}$/.test(a.publisherSha??'')))throw Error('Promoted publisher not qualified');
 const profiles=a.publisherProfiles??[];
 if(!Array.isArray(profiles)||profiles.length>4||new Set(profiles).size!==profiles.length||profiles.some(v=>!(/^[a-f0-9]{64}$/.test(v))))throw Error('Promoted publisher profiles malformed');
 const signer=a.publisherAuthoritySignerSha??'';
 if(signer&&signer!=='26b6dfea910474bbbdb5c2503617700e224a9bd8')throw Error('Promoted signer unknown');
 const final=await get('branches/mid-stable');
 if(final.name!=='mid-stable'||final.protected!==true||final.commit?.sha!==sha)throw Error('Promoted App Stable drift during watchdog authority read');
 return {...env,GITHUB_PUBLISHER_SHA:a.publisherSha,GITHUB_PUBLISHER_PROFILES:JSON.stringify(profiles),GITHUB_PUBLISHER_AUTHORITY_SIGNER_SHA:signer,TRIGGER_SOURCE:'github-watchdog'};
}

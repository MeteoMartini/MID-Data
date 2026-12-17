import test from 'node:test';
import assert from 'node:assert/strict';
import {promotedWatchdogEnvironment} from './github-watchdog-authority.mjs';
const a='a'.repeat(40),b='b'.repeat(40),profile='c'.repeat(64),signer='26b6dfea910474bbbdb5c2503617700e224a9bd8';
const authority={repository:'MeteoMartini/MID-Data',activationQualified:true,publisherSha:b,publisherProfiles:[profile],publisherAuthoritySignerSha:signer};
const stable={name:'mid-stable',protected:true,commit:{sha:a}};
const env={GITHUB_SHA:'d'.repeat(40),GITHUB_TOKEN:'synthetic',GITHUB_PUBLISHER_SHA:'d'.repeat(40)};
function fetchFor({branch=stable,contract=authority}={}){
 return async(url,opt)=>{
  assert.equal(opt.redirect,'error');assert.equal(opt.headers.Authorization,'Bearer synthetic');
  if(url.endsWith('/branches/mid-stable'))return Response.json(branch);
  assert.equal(url,'https://api.github.com/repos/MeteoMartini/MID/contents/contracts/ruc-data-publisher.json?ref='+a);
  return Response.json({encoding:'base64',content:Buffer.from(JSON.stringify(contract)).toString('base64')});
 };
}
test('GitHub watchdog uses promoted authority, never its own event SHA',async()=>{
 const v=await promotedWatchdogEnvironment(env,fetchFor());
 assert.equal(v.GITHUB_PUBLISHER_SHA,b);assert.equal(v.GITHUB_PUBLISHER_PROFILES,JSON.stringify([profile]));assert.equal(v.GITHUB_PUBLISHER_AUTHORITY_SIGNER_SHA,signer);assert.equal(v.TRIGGER_SOURCE,'github-watchdog');assert.equal(v.GITHUB_TOKEN,'synthetic');
});
test('unprotected Stable, invalid publisher or arbitrary signer fail closed',async()=>{
 for(const fixture of [{branch:{...stable,protected:false}},{contract:{...authority,activationQualified:false}},{contract:{...authority,publisherAuthoritySignerSha:'e'.repeat(40)}},{contract:{...authority,publisherProfiles:[profile,profile]}},{contract:{...authority,publisherSha:'bad'}}])await assert.rejects(promotedWatchdogEnvironment(env,fetchFor(fixture)));
});

test('missing token and 403 are fail-closed without anonymous retry',async()=>{
 for(const bad of [undefined,'','a b']){
  let calls=0;
  await assert.rejects(promotedWatchdogEnvironment({...env,GITHUB_TOKEN:bad},async()=>{calls++;throw Error('unexpected network')}),/token required/);
  assert.equal(calls,0);
 }
 let calls=0;
 await assert.rejects(promotedWatchdogEnvironment(env,async(url,opt)=>{
  calls++;assert.equal(url,'https://api.github.com/repos/MeteoMartini/MID/branches/mid-stable');
  assert.equal(opt.headers.Authorization,'Bearer synthetic');assert.equal(opt.redirect,'error');
  return new Response('',{status:403});
 }),/readback 403/);
 assert.equal(calls,1);
});
test('Stable recheck catches exact source drift before any recovery',async()=>{
 let reads=0;
 const initial=fetchFor();
 await assert.rejects(promotedWatchdogEnvironment(env,async(url,opt)=>{
  if(url.endsWith('/branches/mid-stable')&&++reads===2)return Response.json({...stable,commit:{sha:'f'.repeat(40)}});
  return initial(url,opt);
 }),/Stable drift/);
 assert.equal(reads,2);
});

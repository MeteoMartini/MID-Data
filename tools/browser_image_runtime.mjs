/** Data-only, secretless browser execution in the already qualified immutable image. */
import {readFile,writeFile,appendFile,mkdtemp,mkdir,realpath,lstat,rm,copyFile} from 'node:fs/promises';
import {constants} from 'node:fs';
import {createHash} from 'node:crypto';
import {execFileSync,spawnSync} from 'node:child_process';
import {join,resolve,dirname,basename,isAbsolute} from 'node:path';
import {pathToFileURL} from 'node:url';
import {runBounded} from './browser-runtime/tools/ci/bounded-process.mjs';

export const IMAGE='ghcr.io/meteomartini/mid-ab-system@sha256:1a95f0b6386920ce7704484cfc7e4cebd311cd05856091821f51208bf2127fe3';
export const PACKAGE_SHA='4305fb52ef5c00b4bfc42a30f173ce7195aa1b970e5acd44a0cf61abb1c32789';
const DOCKER='/usr/bin/docker',SHA=/^[a-f0-9]{40}$/;
export function context(env,mode){
 const integer=s=>/^[1-9][0-9]{0,15}$/.test(s??'')&&Number.isSafeInteger(Number(s));
 if(env.GITHUB_ACTIONS!=='true'||env.GITHUB_REPOSITORY!=='MeteoMartini/MID-Data'||!SHA.test(env.GITHUB_SHA??'')||!integer(env.GITHUB_RUN_ID)||!integer(env.GITHUB_RUN_ATTEMPT))throw Error('MID_DATA_BROWSER_HOST');
 const probe=mode==='probe';
 if(probe?(env.GITHUB_EVENT_NAME!=='pull_request'||env.GITHUB_JOB!=='tests'):(env.GITHUB_EVENT_NAME!=='workflow_dispatch'||env.GITHUB_JOB!=='data'||env.GITHUB_REF!=='refs/heads/main'||env.GITHUB_REF_PROTECTED!=='true'||env.GITHUB_WORKFLOW_SHA!==env.GITHUB_SHA))throw Error('MID_DATA_BROWSER_HOST');
 if(probe?!/^MeteoMartini\/MID-Data\/\.github\/workflows\/publish\.yml@refs\/pull\/[1-9][0-9]*\/merge$/.test(env.GITHUB_WORKFLOW_REF??''):env.GITHUB_WORKFLOW_REF!=='MeteoMartini/MID-Data/.github/workflows/publish.yml@refs/heads/main')throw Error('MID_DATA_BROWSER_WORKFLOW');
 if(env.DOCKER_HOST&&env.DOCKER_HOST!=='unix:///var/run/docker.sock'||env.DOCKER_CONTEXT&&env.DOCKER_CONTEXT!=='default')throw Error('MID_DATA_BROWSER_DOCKER_HOST');
 return {schema:'mid.data.browser-runtime.v1',sha:env.GITHUB_SHA,runId:env.GITHUB_RUN_ID,attempt:env.GITHUB_RUN_ATTEMPT,job:env.GITHUB_JOB,probe,image:IMAGE,publicationAuthorized:false};
}
export function imageAdmission(info){
 if(info?.Os!=='linux'||info.Architecture!=='amd64'||!/^sha256:[a-f0-9]{64}$/.test(info.Id??'')||!Array.isArray(info.RepoDigests)||!info.RepoDigests.includes(IMAGE))throw Error('MID_DATA_BROWSER_IMAGE');
 return info.Id;
}
export function runtimeAdmission(actual){
 if(actual?.node!=='v22.23.5'||actual.platform!=='linux'||actual.arch!=='x64'||actual.packages!==PACKAGE_SHA)throw Error('MID_DATA_BROWSER_PACKAGES');
 return true;
}
function safePath(value){if(typeof value!=='string'||!isAbsolute(value)||/[\r\n,]/.test(value))throw Error('MID_DATA_BROWSER_PATH');return value;}
export function dockerArgs({root,directory,uid,gid,verify=false,name}){
 [root,directory].forEach(safePath);if(!Number.isSafeInteger(uid)||uid<1||!Number.isSafeInteger(gid)||gid<1||!/^mid-data-browser-[a-zA-Z0-9-]+$/.test(name))throw Error('MID_DATA_BROWSER_USER');
 const args=['run','--rm','--name',name,'--platform','linux/amd64','--user',uid+':'+gid,'--read-only','--cap-drop=ALL','--security-opt=no-new-privileges','--pids-limit','512','--shm-size','1g','--tmpfs','/tmp:rw,mode=1777','--workdir','/work','--env','HOME=/home/mid','--env','XDG_CACHE_HOME=/home/mid/.cache','--env','MID_BROWSER_RUNTIME_PROFILE=qualified-immutable-v1','--mount','type=bind,src='+directory+'/home,dst=/home/mid','--mount','type=bind,src='+directory+'/out,dst=/work'];
 for(const path of ['tools','contracts','reference-reader',...(verify?['.mid','publication.json']:[])])args.push('--mount','type=bind,src='+root+'/'+path+',dst=/work/'+path+',readonly');
 const command=verify?'node tools/browser_image_runtime.mjs inside && node tools/verify_browser.mjs publication.json':'node tools/browser_image_runtime.mjs inside && node tools/browser-runtime/scripts/prepare-browser-runtimes.mjs';
 return [...args,IMAGE,'bash','-euc',command];
}
function dockerEnv(directory){return {PATH:process.env.PATH,HOME:directory,DOCKER_CONFIG:join(directory,'docker'),DOCKER_HOST:'unix:///var/run/docker.sock'};}
async function ordinary(path,type){const s=await lstat(path);if(s.isSymbolicLink()||!(type==='directory'?s.isDirectory():s.isFile()))throw Error('MID_DATA_BROWSER_INPUT_TYPE');return s;}
async function loadDirectory(path,ctx,runnerTemp){
 safePath(path);const parent=await realpath(runnerTemp);if(dirname(path)!==parent||!basename(path).startsWith('mid-data-browser-'+ctx.runId+'-'+ctx.attempt+'-'))throw Error('MID_DATA_BROWSER_DIRECTORY');
 const stat=await ordinary(path,'directory');if(stat.uid!==process.getuid()||(stat.mode&0o077)!==0||await realpath(path)!==path)throw Error('MID_DATA_BROWSER_DIRECTORY');
 await ordinary(join(path,'identity.json'),'file');const saved=JSON.parse(await readFile(join(path,'identity.json'),'utf8'));
 if(JSON.stringify(saved)!==JSON.stringify(ctx))throw Error('MID_DATA_BROWSER_BINDING');return path;
}
async function inspect(directory){const value=JSON.parse(execFileSync(DOCKER,['image','inspect',IMAGE],{encoding:'utf8',timeout:15000,maxBuffer:262144,env:dockerEnv(directory)}));if(!Array.isArray(value)||value.length!==1)throw Error('MID_DATA_BROWSER_IMAGE');imageAdmission(value[0]);}
async function execute(root,directory,ctx,verify){
 await inspect(directory);for(const path of ['tools','contracts','reference-reader',...(verify?['.mid','publication.json']:[])])await ordinary(join(root,path),path==='publication.json'?'file':'directory');
 if(verify){const p=spawnSync('git',['-C',join(root,'.mid'),'config','--local','--get-regexp','^(http\..*\.extraheader|credential\.)'],{encoding:'utf8',timeout:10000});if(p.error||p.status!==1||p.stdout)throw Error('MID_DATA_BROWSER_GIT_CREDENTIALS');}
 const name='mid-data-browser-'+ctx.runId+'-'+ctx.attempt+'-'+basename(directory).split('-').at(-1)+'-'+(verify?'verify':'prepare');
 console.log(JSON.stringify({schema:'mid.data.browser-container.v1',uid:process.getuid(),gid:process.getgid(),name,verify,image:IMAGE,publicationAuthorized:false}));
 try{await runBounded(DOCKER,dockerArgs({root,directory,uid:process.getuid(),gid:process.getgid(),verify,name}),{timeoutMs:verify?270000:540000,env:dockerEnv(directory)});}
 finally{try{execFileSync(DOCKER,['rm','-f',name],{timeout:10000,stdio:'ignore',env:dockerEnv(directory)})}catch{}}
}
async function cleanup(path,ctx,runnerTemp){if(!path)return;try{await loadDirectory(path,ctx,runnerTemp);}catch(e){if(e.code==='ENOENT')return;throw e;}await rm(path,{recursive:true});}
async function main(mode,env=process.env){
 if(mode==='inside'){
  const packages=execFileSync('dpkg-query',['-W','-f=${Package}=${Version}\n'],{encoding:'utf8',timeout:15000}).trim().split('\n').sort().join('\n');
  const actual={node:process.version,platform:process.platform,arch:process.arch,packages:createHash('sha256').update(packages).digest('hex')};runtimeAdmission(actual);console.log(JSON.stringify({schema:'mid.data.browser-image-consumption.v1',...actual,publicationAuthorized:false}));return;
 }
 const ctx=context(env,mode==='probe'?'probe':'production'),runnerTemp=env.RUNNER_TEMP,root=await realpath(process.cwd());safePath(runnerTemp);
 if(execFileSync('git',['rev-parse','HEAD'],{encoding:'utf8',timeout:15000}).trim()!==ctx.sha)throw Error('MID_DATA_BROWSER_CHECKOUT');
 if(mode==='cleanup'){await cleanup(env.MID_DATA_BROWSER_RUNTIME_DIR,ctx,runnerTemp);return;}
 if(mode==='verify'){
  const directory=await loadDirectory(env.MID_DATA_BROWSER_RUNTIME_DIR,ctx,runnerTemp);
  try{await execute(root,directory,ctx,true);await ordinary(join(directory,'out/browser-proof.json'),'file');await copyFile(join(directory,'out/browser-proof.json'),join(root,'browser-proof.json'),constants.COPYFILE_EXCL);}
  finally{await cleanup(directory,ctx,runnerTemp);}return;
 }
 if(mode!=='prepare'&&mode!=='probe')throw Error('MID_DATA_BROWSER_MODE');
 const directory=await mkdtemp(join(await realpath(runnerTemp),'mid-data-browser-'+ctx.runId+'-'+ctx.attempt+'-'));
 await writeFile(join(directory,'identity.json'),JSON.stringify(ctx),{flag:'wx',mode:0o600});for(const name of ['home','out','docker'])await mkdir(join(directory,name),{mode:0o700});
 if(mode==='prepare'){if(!env.GITHUB_OUTPUT)throw Error('MID_DATA_BROWSER_OUTPUT');await appendFile(env.GITHUB_OUTPUT,'runtime_dir='+directory+'\n');}
 try{await runBounded(DOCKER,['pull','--platform','linux/amd64',IMAGE],{timeoutMs:120000,env:dockerEnv(directory)});await execute(root,directory,ctx,false);}
 catch(e){await cleanup(directory,ctx,runnerTemp);throw e;}
 if(mode==='probe'){await cleanup(directory,ctx,runnerTemp);console.log(JSON.stringify({...ctx,runtimeQualified:true,originalReaderQualified:false}));}
}
if(process.argv[1]&&import.meta.url===pathToFileURL(resolve(process.argv[1])).href)main(process.argv[2]).catch(e=>{console.error(e.message);process.exitCode=1;});

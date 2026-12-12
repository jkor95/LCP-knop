import fs from 'node:fs';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import {spawn, spawnSync} from 'node:child_process';
import crypto from 'node:crypto';
export const ROOT = path.resolve(fileURLToPath(new URL('..', import.meta.url)));
export const PRIV = path.join(ROOT, 'private');
export const DATA = path.join(PRIV, 'data');
export const Z2M = path.join(ROOT, 'zigbee2mqtt-2.13.0');
export const TOOLS = path.join(ROOT, 'tools');
export const NODE = process.execPath;
export const PY = path.join(ROOT, 'runtime', 'python.exe');
export const PORT = 18883;
export const LOG = path.join(ROOT, 'LCP-rapport.txt');
export const ENV = {...process.env, PATH: [path.dirname(NODE), path.join(TOOLS,'node_modules','.bin'), process.env.PATH].join(path.delimiter), ZIGBEE2MQTT_DATA:DATA, PYTHONUTF8:'1', PYTHONUNBUFFERED:'1'};
// Only an allowlisted, non-secret summary is shared in this report.
export function report(text) {
 const safe=String(text).replace(/[\r\n]+/g,' ').slice(0,900);
 fs.appendFileSync(LOG, `${new Date().toISOString()} | ${safe}\r\n`, 'utf8');
 console.log(safe);
}
export function codeOf(e) { return String(e?.code || e?.name || 'onbekend').replace(/[^A-Za-z0-9_.-]/g,'').slice(0,80); }
export function run(exe,args,cwd=ROOT) {
 return new Promise((resolve,reject)=>{
  const c=spawn(exe,args,{cwd,env:ENV,stdio:'inherit',windowsHide:false});
  c.once('error',reject); c.once('exit',(code)=>code===0?resolve():reject(Object.assign(new Error('Onderdeel mislukt'),{code:`EXIT_${code}`})));
 });
}
export function ps(command, extraEnv={}) {
 const p=spawnSync('powershell.exe',['-NoLogo','-NoProfile','-NonInteractive','-Command',command],{cwd:ROOT,encoding:'utf8',env:{...ENV,...extraEnv},timeout:180000,windowsHide:true});
 if(p.error||p.status!==0) throw Object.assign(new Error('Windows-opdracht mislukt'),{code:p.error?.code || `POWERSHELL_${p.status}`});
 return p.stdout.trim();
}
export function randomHex(n=32) {return crypto.randomBytes(n).toString('hex');}
export function sameSecret(a,b) {a=Buffer.from(String(a||''));b=Buffer.from(String(b||''));return a.length===b.length&&crypto.timingSafeEqual(a,b);}
export function gitBlobHash(bytes) {return crypto.createHash('sha1').update(`blob ${bytes.length}\0`).update(bytes).digest('hex');}
export function networkConfig(password) {
 if(!/^[a-f0-9]{64}$/.test(password)) throw new Error('Ongeldig lokaal wachtwoord');
 return `version: 5\nmqtt:\n  base_topic: zigbee2mqtt\n  server: mqtt://127.0.0.1:${PORT}\n  user: lcp\n  password: '${password}'\n  version: 4\nserial:\n  port: COM3\n  adapter: zstack\nadvanced:\n  channel: 15\n  network_key: GENERATE\n  pan_id: GENERATE\n  ext_pan_id: GENERATE\n  log_level: info\n  cache_state_send_on_startup: false\n  log_output:\n    - console\nfrontend:\n  enabled: false\nhomeassistant:\n  enabled: false\n`;
}
export function pairedButton(devices) {
 return (Array.isArray(devices)?devices:[]).filter(d=>d.type!=='Coordinator'&&d.definition?.model==='SNZB-01P'&&d.interview_state==='SUCCESSFUL');
}

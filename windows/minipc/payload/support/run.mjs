import fs from 'node:fs';
import path from 'node:path';
import net from 'node:net';
import {createRequire} from 'node:module';
import {pathToFileURL} from 'node:url';
import {spawn,fork} from 'node:child_process';
import readline from 'node:readline';
import {ROOT,PRIV,DATA,Z2M,TOOLS,PY,PORT,ENV,LOG,report,run,ps,sameSecret,randomHex,codeOf,pairedButton} from './common.mjs';
let server,broker,client,zchild,wchild,rl,stopping=false,bridge=false,workerOnline=false;
let devices=[], pairing=false,renaming=false,workerRestarts=0,pairTimer,buttonSeen=false,lastCall=false;
const pending=new Map();
const statusFile=path.join(PRIV,'receiver-status.json');
function status(){
 try {
  fs.writeFileSync(statusFile+'.tmp',JSON.stringify({heartbeat:Date.now()/1000,bridge,workerOnline,devices:devices.map(d=>d.friendly_name).filter(Boolean),pid:process.pid}));
  fs.renameSync(statusFile+'.tmp',statusFile);
 }catch{}
}
const statusTimer=setInterval(status,2000); statusTimer.unref();
function menu(){console.log('\nK + Enter = knop koppelen | T = testoproep | R = rapport\nA = automatisch starten aan | U = automatisch starten uit | Q = stoppen\nLaat dit venster open/minimaal; alleen vergrendelen mag.');}
function viewReport(){spawn('notepad.exe',[LOG],{detached:true,stdio:'ignore'}).unref();}
function childLines(child,callback){for(const stream of [child.stdout,child.stderr]){if(!stream)continue;readline.createInterface({input:stream}).on('line',callback);}}
function stopChild(child,kind){if(!child||child.exitCode!==null)return;try{kind==='zigbee'?child.send('stop'):child.stdin.end('stop\n');}catch{}setTimeout(()=>{if(child.exitCode===null)child.kill();},27000).unref();}
function closeBroker(){return !broker?Promise.resolve():new Promise(resolve=>{broker.close(resolve);setTimeout(resolve,4000).unref();});}
async function shutdown(){
 if(stopping)return;stopping=true;bridge=false;workerOnline=false;status();clearTimeout(pairTimer);clearInterval(statusTimer);rl?.close();
 if(pairing&&bridge)try{await request('permit_join',{time:0});}catch{}
 stopChild(wchild,'worker');stopChild(zchild,'zigbee');
 const wait=c=>!c||c.exitCode!==null?Promise.resolve():new Promise(r=>{c.once('exit',r);setTimeout(r,28000).unref();});
 await Promise.all([wait(wchild),wait(zchild)]);
 client?.end(true);try{await closeBroker();}catch{}try{server?.close();}catch{}
 report('LCP gestopt. De computer ontvangt nu geen fysieke LCP-oproepen via dit programma.');
 process.exit(0);
}
async function request(command,data){
 if(!client?.connected)throw Object.assign(new Error('MQTT niet verbonden'),{code:'MQTT_OFFLINE'});
 const transaction=randomHex(8);
 return new Promise((resolve,reject)=>{
  const timer=setTimeout(()=>{pending.delete(transaction);reject(Object.assign(new Error('Geen antwoord'),{code:'ZIGBEE_TIMEOUT'}));},20000);
  pending.set(transaction,{resolve,reject,timer,command});
  client.publish('zigbee2mqtt/bridge/request/'+command,JSON.stringify({...data,transaction}),{qos:0,retain:false},err=>{if(err){clearTimeout(timer);pending.delete(transaction);reject(err);}});
 });
}
async function finishPairing(){
 if(!pairing||renaming)return;
 const named=devices.find(d=>d.friendly_name==='LCP_knop');
 const eligible=pairedButton(devices);
 const unnamed=eligible.filter(d=>d.friendly_name!=='LCP_knop');
 if(named&&named.definition?.model==='SNZB-01P'&&named.interview_state==='SUCCESSFUL'){pairing=false;clearTimeout(pairTimer);try{await request('permit_join',{time:0});}catch{}report('LCP_knop staat in het nieuwe netwerk. Druk nu EENMAAL kort op de grote knop.');return;}
 if(unnamed.length>1){report('Meer dan een SNZB-01P gevonden. Niets automatisch hernoemd; deel het rapport.');pairing=false;await request('permit_join',{time:0});return;}
 if(named){report('Naam LCP_knop bestaat maar de juiste knop is nog niet bevestigd. Geen naam overschreven.');return;}
 if(unnamed.length!==1)return;
 renaming=true;
 try{
  await request('device/rename',{from:unnamed[0].ieee_address,to:'LCP_knop'});
  pairing=false;clearTimeout(pairTimer);await request('permit_join',{time:0});
  report('Knop succesvol hernoemd naar LCP_knop; aanmelden weer gesloten. Druk eenmaal kort op de knop.');
 }catch(e){report('Koppeling/hernoemen nog niet bevestigd: '+codeOf(e));}
 finally{renaming=false;}
}
async function beginPairing(){
 if(!bridge){report('Wacht op: Zigbee-ontvanger ONLINE. Reset de knop nog niet.');return;}
 await request('permit_join',{time:180,device:'coordinator'});
 pairing=true;clearTimeout(pairTimer);
 pairTimer=setTimeout(()=>{pairing=false;report('Koppelvenster verlopen. K + Enter opent opnieuw 3 minuten.');},181000);
 report('Aanmelden open voor 3 minuten. Open achterklep SNZB-01P; houd het kleine RESET-knopje 5 seconden ingedrukt.');
 await finishPairing();
}
function startWorker(){
 if(stopping)return;
 wchild=spawn(PY,[path.join(ROOT,'support','account.py'),'worker'],{cwd:ROOT,env:ENV,windowsHide:true,stdio:['pipe','pipe','pipe']});
 childLines(wchild,line=>{
  if(line==='LCP_BACKEND_LOGIN_OK'){workerOnline=true;report('LCP-account aangemeld bij bestaande backend.');}
  else if(line==='LCP_WORKER_MQTT_OK')report('LCP-verzender luistert naar knopberichten.');
  else if(line==='LCP_OPROEP_OPGESLAGEN'){lastCall=true;report('Fysieke oproep opgeslagen bij LCP. Controleer de daadwerkelijke iPhone-melding.');}
  else if(/^LCP_(FOUT|WORKER_FOUT) [A-Za-z0-9_]+$/.test(line))report(line);
  else if(line==='LCP_WORKER_MQTT_VERBROKEN')report('LCP-verzender heeft geen lokale verbinding; probeert opnieuw.');
 });
 wchild.on('error',e=>report('LCP-verzender kon niet starten: '+codeOf(e)));
 wchild.once('exit',code=>{
  workerOnline=false;if(stopping)return;
  report('LCP-verzender gestopt met code '+code+'.');
  if(code===40){report('Geen automatische inlogpogingen meer. Stop met Q en controleer je LCP-account.');return;}
  setTimeout(startWorker,60000).unref();
 });
}
function autoStart(enabled){
 const command="$ErrorActionPreference='Stop'; $p=Join-Path ([Environment]::GetFolderPath('Startup')) 'LCP Werklaptop.lnk'; if($env:LCP_ENABLE -eq '1'){if(Test-Path $p){throw 'Snelkoppeling bestaat al'}; $w=New-Object -ComObject WScript.Shell; $s=$w.CreateShortcut($p); $s.TargetPath=Join-Path $env:LCP_ROOT '2-START-LCP.cmd'; $s.WorkingDirectory=$env:LCP_ROOT; $s.WindowStyle=7; $s.Save()}else{if(Test-Path $p){$w=New-Object -ComObject WScript.Shell; $s=$w.CreateShortcut($p); if($s.TargetPath -ne (Join-Path $env:LCP_ROOT '2-START-LCP.cmd')){throw 'Andere snelkoppeling'}; Remove-Item -LiteralPath $p}}";
 ps(command,{LCP_ROOT:ROOT,LCP_ENABLE:enabled?'1':'0'});
 report(enabled?'Automatisch starten aangezet voor JOUW Windows-aanmelding. Na herstart eerst inloggen; niet actief voor het inloggen.':'Deze LCP-opstartsnelkoppeling verwijderd.');
}
async function main(){
 if(process.platform!=='win32')throw Object.assign(new Error('Windows vereist'),{code:'WINDOWS_REQUIRED'});
 if(!fs.existsSync(path.join(PRIV,'installed')))throw Object.assign(new Error('Eerst installeren'),{code:'EERST_INSTALLEREN'});
 report('LCP Mini-PC 2.0 - start. Bestaand Zigbee-netwerk, geen wijzigingen aan energie- of beveiligingsbeleid.');
 // Refuse a second receiver BEFORE prompting or authenticating.
 const secret=JSON.parse(fs.readFileSync(path.join(PRIV,'local.json'),'utf8')).mqttPassword;
 const toolsReq=createRequire(path.join(TOOLS,'package.json'));
 const {Aedes}=await import(pathToFileURL(toolsReq.resolve('aedes')).href);
 broker=await Aedes.createBroker({authenticate:(c,user,pass,cb)=>cb(null,user==='lcp'&&sameSecret(pass?.toString(),secret))});
 broker.on('error',e=>{report('Lokale berichtendienst fout: '+codeOf(e));});
 server=net.createServer(broker.handle);
 await new Promise((resolve,reject)=>{server.once('error',reject);server.listen(PORT,'127.0.0.1',resolve);});
 if(!fs.existsSync(path.join(PRIV,'account.dpapi')))throw new Error('LCP-account niet ingesteld');
 const zreq=createRequire(path.join(Z2M,'package.json'));
 const mqtt=zreq('mqtt');
 client=mqtt.connect(`mqtt://127.0.0.1:${PORT}`,{username:'lcp',password:secret,protocolVersion:4,reconnectPeriod:1000});
 client.on('error',()=>{});
 client.on('connect',()=>client.subscribe(['zigbee2mqtt/bridge/state','zigbee2mqtt/bridge/devices','zigbee2mqtt/bridge/response/#','zigbee2mqtt/LCP_knop']));
 client.on('message',(topic,bytes,packet)=>{
  let msg;try{msg=JSON.parse(bytes.toString());}catch{return;}
  if(topic.startsWith('zigbee2mqtt/bridge/response/')){
   const p=pending.get(msg.transaction);if(!p)return;
   if(topic!=='zigbee2mqtt/bridge/response/'+p.command)return;
   clearTimeout(p.timer);pending.delete(msg.transaction);
   msg.status==='ok'?p.resolve(msg):p.reject(Object.assign(new Error('Zigbee-opdracht geweigerd'),{code:'ZIGBEE_REQUEST_FAILED'}));
  }else if(topic==='zigbee2mqtt/bridge/state'){
   bridge=msg.state==='online'; report(bridge?'Zigbee-ontvanger ONLINE. Bestaande Zigbee-koppelingen behouden.':'Zigbee-ontvanger OFFLINE. Geen fysieke oproepen ontvangen.');
  }else if(topic==='zigbee2mqtt/bridge/devices'){
   devices=Array.isArray(msg)?msg:[];finishPairing().catch(e=>report('Koppelcontrole: '+codeOf(e)));
  }else if(topic==='zigbee2mqtt/LCP_knop'&&!packet.retain&&msg.action==='single'){
   buttonSeen=true;report('Echte korte knopdruk ONTVANGEN. Dit alleen bevestigt nog geen iPhone-push.');
  }
 });
 zchild=fork(path.join(ROOT,'support','zigbee-child.cjs'),[],{cwd:Z2M,env:{...ENV,LCP_Z2M_INDEX:path.join(Z2M,'index.js')},execArgv:[],windowsHide:true,silent:true});
 childLines(zchild,line=>{
  // Raw Zigbee logs can contain a network key. Never copy them into the report.
  if(/PAN ID|panID|network key|network_key|Extended PAN/i.test(line)&&/mismatch|does not match|configuration/i.test(line))report('Zigbee meldt conflicterende netwerkgegevens. Niets handmatig verwijderen; deel dit rapport.');
  else if(/Resource busy|Access denied|Permission denied|Opening COM3.*Error/i.test(line))report('Zigbee kan de COM-poort niet openen: poort bezet of toegang geweigerd.');
  else if(/SRSP.*timeout|SRSP.*after|SREQ.*timeout|Failed to connect to the adapter/i.test(line))report('Zigbee-dongle reageert niet binnen de wachttijd. Controleer USB; niets flashen.');
  else if(/Error while starting zigbee-herdsman|Failed to start zigbee-herdsman|LCP_Z2M_LOAD_FAILED/i.test(line))report('Zigbee starten mislukt. Bewaar COM3 en stuur dit rapport; reset/flash niets.');
 });
 zchild.on('error',e=>report('Zigbee kon niet starten: '+codeOf(e)));
 zchild.once('exit',code=>{bridge=false;status();if(!stopping){report('Zigbee-proces gestopt: code '+code+'. Ontvanger wordt opnieuw gestart.');shutdown().catch(()=>process.exit(1));}});
 startWorker();menu();
 rl=readline.createInterface({input:process.stdin,output:process.stdout});
 let busy=false;
 rl.on('line',async input=>{
  const command=input.trim().toUpperCase();if(busy)return;busy=true;
  try{
   if(command==='Q')await shutdown();
   else if(command==='K')await beginPairing();
   else if(command==='T'){
    if(!workerOnline){report('Backendaanmelding nog niet bevestigd. Wacht of deel het rapport.');}
    else {await run(PY,[path.join(ROOT,'support','account.py'),'test']);report('Handmatige backendtest uitgevoerd. Ontvangst op iPhone moet je zelf bevestigen.');}
   }else if(command==='R'){
    report(`Status: Zigbee=${bridge?'online':'offline'}, backendlogin=${workerOnline?'bevestigd':'niet bevestigd'}, knopdruk=${buttonSeen?'gezien':'nog niet gezien'}, fysieke oproep opgeslagen=${lastCall?'ja':'nog niet bevestigd'}.`);viewReport();
   }else if(command==='A'){
    if(!buttonSeen||!lastCall)report('Test eerst een fysieke knopdruk plus ontvangst op je iPhone. Daarna A opnieuw.');else autoStart(true);
   }else if(command==='U')autoStart(false);
   else menu();
  }catch(e){report('Opdracht niet afgerond: '+codeOf(e)+'.');}
  finally{busy=false;}
 });
 process.on('SIGINT',shutdown);process.on('SIGTERM',shutdown);
}
main().catch(async e=>{
 report('START GESTOPT: '+codeOf(e)+'.');
 if(e.code==='EADDRINUSE')report('De lokale poort is bezet. Mogelijk staat LCP al open; er is niets afgesloten.');
 else report('Geen beveiliging uitschakelen of administrator gebruiken. Stuur het LCP-rapport.');
 try{await closeBroker();server?.close();}catch{}
 process.exitCode=1;
});

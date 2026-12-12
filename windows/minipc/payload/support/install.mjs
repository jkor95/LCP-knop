import fs from 'node:fs';
import net from 'node:net';
import path from 'node:path';
import {createRequire} from 'node:module';
import {ROOT,PRIV,DATA,TOOLS,Z2M,PY,NODE,report,run,ps,codeOf} from './common.mjs';

const exists=fs.existsSync;
let step='Voorcontrole';
try {
 if(process.platform!=='win32')throw new Error('Windows vereist');
 const port=String(process.argv[2]||'').trim().toUpperCase();
 if(!/^COM[1-9][0-9]{0,2}$/.test(port))throw new Error('Geen geldige COM-poort.');
 const detected=ps("$ErrorActionPreference='Stop'; $items=@(Get-CimInstance Win32_PnPEntity | Where-Object { $_.PNPDeviceID -like 'USB\\VID_10C4&PID_EA60*' -and $_.Name -match ('\\('+[regex]::Escape($env:LCP_COM)+'\\)') }); if($items.Count -eq 1){[Console]::Write('OK')}",{LCP_COM:port});
 if(detected!=='OK')throw new Error('De gekozen COM-poort hoort niet aantoonbaar bij de Sonoff CP210x-dongle. Controleer Apparaatbeheer.');

 if(!exists(path.join(PRIV,'migration.json')) || !exists(path.join(DATA,'coordinator_backup.json')) || !exists(path.join(DATA,'database.db')))throw new Error('Zigbee-overdracht ontbreekt.');
 const busy=await new Promise(resolve=>{const s=net.createConnection({host:'127.0.0.1',port:18883});s.on('connect',()=>{s.destroy();resolve(true)});s.on('error',()=>resolve(false));s.setTimeout(1500,()=>{s.destroy();resolve(true)})});
 if(busy)throw new Error('Lokale MQTT-poort bezet. Sluit andere LCP-processen.');
 step='Ingebouwde Python';
 report('1/4: ingebouwde Python en LCP-sensorworker controleren.');
 await run(PY,['-c','import requests, paho.mqtt.client, tzdata; print("Python gereed")']);
 await run(PY,[path.join(ROOT,'support','upstream_worker.py'),'--self-test']);
 step='Lokale MQTT';
 report('2/4: lokale MQTT en pakketbeheer automatisch installeren. Internet nodig.');
 fs.mkdirSync(TOOLS,{recursive:true});
 const pkg=path.join(TOOLS,'package.json');
 if(!exists(pkg))fs.writeFileSync(pkg,JSON.stringify({name:'lcp-local-tools',version:'2.0.0',private:true,type:'module',dependencies:{aedes:'1.1.1',pnpm:'10.18.3'}},null,2));
 if(!exists(path.join(TOOLS,'lcp-ready'))) {
  const npm=path.join(path.dirname(NODE),'node_modules','npm','bin','npm-cli.js');
  await run(NODE,[npm,exists(path.join(TOOLS,'package-lock.json'))?'ci':'install','--ignore-scripts','--no-fund','--no-audit'],TOOLS);
  fs.writeFileSync(path.join(TOOLS,'lcp-ready'),'1');
 }
 step='Zigbee2MQTT';
 report('3/4: Zigbee2MQTT 2.13.0 voorbereiden. Dit kan enkele minuten duren.');
 const zp=JSON.parse(fs.readFileSync(path.join(Z2M,'package.json'),'utf8'));
 if(zp.version!=='2.13.0'||zp.packageManager!=='pnpm@10.18.3')throw new Error('Onverwachte Zigbee2MQTT-versie');
 if(!exists(path.join(Z2M,'lcp-ready'))) {
  const pnpm=path.join(TOOLS,'node_modules','pnpm','bin','pnpm.cjs');
  await run(NODE,[pnpm,'install','--frozen-lockfile'],Z2M);
  await run(NODE,[pnpm,'run','build'],Z2M);
  fs.writeFileSync(path.join(Z2M,'lcp-ready'),'1');
 }
 step='Bestaande Zigbee-configuratie';
 report('4/4: bestaande Zigbee-netwerkgegevens behouden en alleen de USB-poort aanpassen.');
 const req=createRequire(path.join(Z2M,'package.json'));
 const yaml=req('js-yaml');
 const filename=path.join(DATA,'configuration.yaml');
 const old=yaml.load(fs.readFileSync(filename,'utf8'));
 if(!old||typeof old!=='object')throw new Error('De bestaande Zigbee-configuratie is niet leesbaar.');
 if(!old.serial||old.serial.adapter!=='zstack')throw new Error('Onverwachte Zigbee-adapter. Niet gereset.');
 const adv=old.advanced||{};
 if(!Array.isArray(adv.network_key)||adv.network_key.length!==16||!Number.isInteger(adv.pan_id)||!Array.isArray(adv.ext_pan_id)||adv.ext_pan_id.length!==8)
  throw new Error('Expliciete netwerkidentiteit niet gevonden. Geen nieuw Zigbee-netwerk gevormd.');
 const local=JSON.parse(fs.readFileSync(path.join(PRIV,'local.json'),'utf8'));
 if(old.mqtt?.server!=='mqtt://127.0.0.1:18883'||old.mqtt?.user!=='lcp'||old.mqtt?.password!==local.mqttPassword||(old.mqtt?.base_topic||'zigbee2mqtt')!=='zigbee2mqtt')
  throw new Error('De bestaande MQTT-instellingen wijken af. Niets overschreven.');
 // Change only the port. The existing Zigbee identity, names, and channels remain untouched.
 old.serial.port=port;
 // Local access only; no exposure to the school LAN.
 old.frontend={...(typeof old.frontend==='object'&&old.frontend?old.frontend:{}),enabled:true,host:'127.0.0.1',port:8080};
 const before=path.join(DATA,'configuration.van-werklaptop.yaml');
 if(!exists(before))fs.copyFileSync(filename,before,fs.constants.COPYFILE_EXCL);
 fs.writeFileSync(filename+'.tmp',yaml.dump(old,{lineWidth:-1,noRefs:true}));fs.renameSync(filename+'.tmp',filename);
 fs.writeFileSync(path.join(ROOT,'support','lcp_sensor_runtime.json'),JSON.stringify({launcher_state_isolated:true,state_file:path.join(PRIV,'sensor_state_v3.json'),health_file:path.join(ROOT,'sensor_worker_health.json'),mqtt_host:'127.0.0.1',mqtt_port:18883,topic_prefix:'zigbee2mqtt'},null,2));
 fs.writeFileSync(path.join(PRIV,'installed'),'LCP Mini-PC 2.0');
 report('Voorbereiding geslaagd. Eerst eenmalig aanmelden; daarna worden de echte verbindingen gecontroleerd.');
} catch(e) {
 report('GESTOPT bij '+step+': '+codeOf(e));
 // Print pre-defined local validation messages without secrets; never dump YAML or payload.
 console.error(step==='Voorcontrole' ? 'Controleer Sonoff USB/COM-poort en of de lokale MQTT-poort vrij is.' : 'Controleer de stap en het lokale LCP-rapport. Er is geen nieuw netwerk gestart.');
 process.exitCode=1;
}

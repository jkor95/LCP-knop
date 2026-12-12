"""Opt-in, outbound HTTPS bridge. Never exposes MQTT or a Windows listener."""
from __future__ import annotations
import json, os, re, secrets, sys, threading, time, uuid
from pathlib import Path
import account
from manage import message, yesno

PRIV = account.PRIVATE
CONFIG = PRIV / "lighting.dpapi"
STOP = PRIV / "stop.request"
MODELS = {"S4SW-001P8EU","S4SW-001P16EU","S4SW-001X8EU","S4SW-001X16EU"}
BASE_TOPIC = "zigbee2mqtt/"
STATES = ("ON","OFF")

def eligible(d):
    if not isinstance(d,dict): return False
    definition=d.get("definition") or {}
    name=d.get("friendly_name","")
    return (definition.get("vendor")=="Shelly" and definition.get("model") in MODELS
            and d.get("type")=="Router" and d.get("interview_state")=="SUCCESSFUL"
            and bool(re.fullmatch(r"0x[0-9a-f]{16}",str(d.get("ieee_address",""))))
            and isinstance(name,str) and 0<len(name)<=80
            and not any(c in name for c in ("#","+","/","\x00"))
            and all(ord(c)>=32 for c in name))

def load_config():
    raw=json.loads(account.dpapi(CONFIG.read_bytes(),decrypt=True))
    assert isinstance(raw,dict) and len(raw["devices"])<=3
    assert re.fullmatch(r"[a-f0-9]{64}",raw["secret"])
    uuid.UUID(raw["gateway"])
    assert all(re.fullmatch(r"0x[0-9a-f]{16}",x) for x in raw["devices"])
    return raw

class Cloud:
    def __init__(self):
        import requests
        self.session=requests.Session(); self.token=None; self.until=0
    def rpc(self,name,args=None):
        if time.monotonic()>self.until:
            self.token=account.auth(account.read_account())["access_token"]
            self.until=time.monotonic()+2400
        r=self.session.post(account.BASE+"/rest/v1/rpc/lcp_lights_"+name,
            headers={"apikey":account.KEY,"Authorization":"Bearer "+self.token},
            json=args or {}, timeout=(4,6))
        if r.status_code==401: self.until=0
        r.raise_for_status()
        return r.json()

class Zigbee:
    def __init__(self):
        import paho.mqtt.client as mqtt
        self.lock=threading.RLock(); self.connected=False; self.bridge=False
        self.devices={}; self.states={}
        local=json.loads((PRIV/"local.json").read_text())
        self.client=mqtt.Client(mqtt.CallbackAPIVersion.VERSION2,client_id="lcp-lighting-"+uuid.uuid4().hex[:10])
        self.client.username_pw_set("lcp",local["mqttPassword"])
        self.client.on_connect=self.on_connect; self.client.on_disconnect=self.on_disconnect
        self.client.on_message=self.on_message
        self.client.reconnect_delay_set(1,15)
        self.client.connect_async("127.0.0.1",18883,30); self.client.loop_start()
    def on_connect(self,client,userdata,flags,reason,props):
        with self.lock:
            self.connected=not reason.is_failure; self.bridge=False; self.devices={}; self.states={}
        if self.connected: client.subscribe([("zigbee2mqtt/bridge/state",0),("zigbee2mqtt/bridge/devices",0),("zigbee2mqtt/+",0)])
    def on_disconnect(self,*_):
        with self.lock: self.connected=False; self.bridge=False; self.devices={}; self.states={}
    def on_message(self,c,u,msg):
        try: obj=json.loads(msg.payload)
        except (ValueError,UnicodeError):return
        with self.lock:
            if msg.topic==BASE_TOPIC+"bridge/state":
                self.bridge=isinstance(obj,dict) and obj.get("state")=="online"
                if not self.bridge: self.states={}
            elif msg.topic==BASE_TOPIC+"bridge/devices":
                if not isinstance(obj,list): return
                allowed={d["ieee_address"]:d["friendly_name"] for d in obj if eligible(d)}
                self.states={k:v for k,v in self.states.items() if allowed.get(k)==self.devices.get(k) and k in allowed}
                self.devices=allowed
            elif self.bridge and not msg.retain and isinstance(obj,dict) and obj.get("state") in STATES:
                name=msg.topic.removeprefix(BASE_TOPIC)
                for k,v in self.devices.items():
                    if name==v: self.states[k]=(obj["state"],time.monotonic())
    def snapshot(self,ids):
        with self.lock:
            now=time.monotonic()
            return [{"id":i,"name":self.devices.get(i,i),"state":self.states[i][0]
                if self.connected and self.bridge and i in self.states and now-self.states[i][1]<25 else "UNKNOWN",
                "available":bool(self.connected and self.bridge and i in self.devices and i in self.states and now-self.states[i][1]<25)} for i in ids]
    def refresh(self,ids):
        with self.lock:
            if self.connected and self.bridge:
                for i in ids:
                    if i in self.devices: self.client.publish(BASE_TOPIC+self.devices[i]+"/get",'{"state":""}',qos=0,retain=False)
    def execute(self,cmd,config,begin):
        """One attempt only, no toggle, no retained command, no offline replay."""
        if not isinstance(cmd,dict): return "UNKNOWN"
        i=cmd.get("device_id"); desired=cmd.get("desired")
        ms=cmd.get("remaining_ms")
        if i not in config["devices"] or desired not in STATES or not isinstance(ms,(int,float)) or not 0<ms<=25000:
            return "UNKNOWN"
        deadline=begin+ms/1000
        with self.lock:
            if (time.monotonic()+6>=deadline or STOP.exists() or not CONFIG.exists()
                or load_config()!=config or not self.connected or not self.bridge
                or i not in self.devices or i not in self.states
                or time.monotonic()-self.states[i][1]>=25): return "UNKNOWN"
            sent=time.monotonic()
            result=self.client.publish(BASE_TOPIC+self.devices[i]+"/set",json.dumps({"state":desired}),qos=0,retain=False)
            if result.rc!=0:return "UNKNOWN"
        # Request readback after the set. Report only a new, non-retained observed state.
        end=min(deadline-1,sent+5)
        while time.monotonic()<end and not STOP.exists() and CONFIG.exists():
            with self.lock:
                if not self.connected or not self.bridge or i not in self.devices:break
                state,stamp=self.states.get(i,("UNKNOWN",0))
                if stamp>sent and state==desired:return state
            time.sleep(.2)
        return "UNKNOWN"
    def close(self):
        self.client.disconnect();self.client.loop_stop()

def configure():
    if not yesno("Activeer alleen gewone verlichting waarvoor de school toestemming heeft gegeven. Niet voor noodverlichting, veiligheidsfuncties of onbevoegde aansluiting. Online bediening blijft optioneel. Wil je doorgaan?","LCP lichtbeheer"):return
    z=Zigbee()
    try:
        limit=time.monotonic()+15
        while time.monotonic()<limit:
            with z.lock:
                if z.bridge and z.devices:break
            time.sleep(.25)
        with z.lock: devices=dict(z.devices) if z.bridge else {}
        if not devices:
            message("Geen ondersteunde Shelly Gen4 in Zigbee2MQTT gevonden. Koppel eerst de lichtmodules in de lokale Zigbee2MQTT-interface.","LCP lichtbeheer",True);return
        ids=[]
        for i,name in sorted(devices.items(),key=lambda item:item[1]):
            if yesno("Online bediening toestaan voor "+name+"? Controleer of dit de juiste gewone lichtgroep is.","LCP lichtbeheer"):ids.append(i)
            if len(ids)==3:break
        if not ids:message("Geen lichtgroepen gekozen; niets gewijzigd.","LCP lichtbeheer");return
        c=load_config() if CONFIG.exists() else {"gateway":str(uuid.uuid4()),"secret":secrets.token_hex(32)}
        c["devices"]=ids
        Cloud().rpc("register",{"p_gateway":c["gateway"],"p_secret":c["secret"]})
        tmp=CONFIG.with_suffix(".tmp");tmp.write_bytes(account.dpapi(json.dumps(c).encode()));os.replace(tmp,CONFIG)
        message("Lichtbeheer aangemeld. Gebruik LCP > Online lichtbeheer. Test elke groep ter plaatse; oorspronkelijke knoppen blijven leidend.","LCP lichtbeheer")
    finally:z.close()

def disable():
    if not CONFIG.exists():message("Online lichtbeheer is niet geactiveerd.","LCP lichtbeheer");return
    if not yesno("Online lichtbeheer lokaal uitschakelen? De LCP-knop en de sensoren blijven werken.","LCP lichtbeheer"):return
    c=load_config();CONFIG.unlink()
    try:Cloud().rpc("revoke",{"p_gateway":c["gateway"]})
    except Exception:pass
    message("Online opdrachten lokaal uitgeschakeld. De verlichting verandert niet door deze handeling.","LCP lichtbeheer")

def run():
    z=Zigbee();cloud=Cloud(); next_read=0;backoff=3
    try:
        while CONFIG.exists() and not STOP.exists():
            try:
                c=load_config();ids=c["devices"]
                if time.monotonic()>=next_read:z.refresh(ids);next_read=time.monotonic()+10
                args={"p_gateway":c["gateway"],"p_secret":c["secret"]}
                begin=time.monotonic()
                cmd=cloud.rpc("exchange",{**args,"p_devices":z.snapshot(ids),"p_claim":True}).get("command")
                if cmd:
                    confirmed=z.execute(cmd,c,begin)
                    cloud.rpc("complete",{**args,"p_id":cmd["id"],"p_confirmed":confirmed})
                backoff=3
            except Exception:
                backoff=min(60,backoff*2)
            end=time.monotonic()+backoff
            while time.monotonic()<end and CONFIG.exists() and not STOP.exists():time.sleep(.5)
    finally:z.close()

if __name__=="__main__":
    try:
        {"configure":configure,"disable":disable,"run":run}[sys.argv[1]]()
    except Exception:
        if len(sys.argv)>1 and sys.argv[1]!="run":
            message("Lichtbeheer niet gewijzigd of niet volledig bevestigd. Controleer LCP-beheerdersrechten, internet en of de online uitbreiding al is gepubliceerd. Geen netwerkbeveiliging aanpassen.","LCP lichtbeheer",True)
        raise SystemExit(1)

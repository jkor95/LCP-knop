"""Local Windows controls and supervisor; no network service or external exposure."""
from __future__ import annotations
import ctypes, json, os, subprocess, sys, time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PRIV = ROOT / "private"
STOP = PRIV / "stop.request"
STATUS = PRIV / "receiver-status.json"
WORKER = ROOT / "sensor_worker_health.json"
NODE = ROOT / "node-v24.22.0-win-x64" / "node.exe"
PYW = ROOT / "runtime" / "pythonw.exe"
NAMES = {"LCP_knop", "LCP kantoor", "LCP nooddeur", "TRAP nooddeur", "LCP reserve"}
CREATE_NO_WINDOW = 0x08000000
DETACHED_PROCESS = 0x8
CREATE_NEW_PROCESS_GROUP = 0x200

def read(p):
    try:
        return json.loads(p.read_text(encoding="utf8"))
    except (OSError, ValueError):
        return {}

def ready(now=None, since=0):
    now = time.time() if now is None else now
    s, w = read(STATUS), read(WORKER)
    def recent(obj):
        heartbeat=obj.get("heartbeat",0)
        return isinstance(heartbeat,(int,float)) and max(since, now-30) <= heartbeat <= now+10
    return (recent(s) and recent(w) and s.get("bridge") is True and s.get("workerOnline") is True
            and w.get("version") == "3.2.0" and w.get("mqtt_connected") is True
            and w.get("last_config_sync",0)>=max(since,now-90)
            and NAMES.issubset(set(s.get("devices",[])))
            and NAMES.issubset(set(w.get("devices",[]))))

def message(text, title="LCP Mini-PC", error=False):
    return ctypes.windll.user32.MessageBoxW(None, text, title, 0x10 if error else 0x40)

def yesno(text, title="LCP Mini-PC"):
    return ctypes.windll.user32.MessageBoxW(None, text, title, 0x24 | 0x100) == 6

def stop_child(p):
    if p.poll() is not None:
        return
    try:
        p.stdin.write(b"Q\n")
        p.stdin.flush()
        p.wait(timeout=38)
    except (OSError, subprocess.TimeoutExpired):
        # Killing only our own parent is a last resort; Zigbee gets IPC disconnect and stops.
        p.terminate()
        try:
            p.wait(timeout=10)
        except subprocess.TimeoutExpired:
            pass

def supervise():
    api=ctypes.WinDLL("kernel32",use_last_error=True)
    api.CreateMutexW.argtypes=[ctypes.c_void_p,ctypes.c_int,ctypes.c_wchar_p]
    api.CreateMutexW.restype=ctypes.c_void_p
    api.CloseHandle.argtypes=[ctypes.c_void_p]
    mutex=api.CreateMutexW(None,False,"Local\\LCP-MiniPC-Receiver-2")
    if not mutex:
        return 2
    if ctypes.get_last_error()==183:
        api.CloseHandle(mutex)
        return 0
    try:
        while not STOP.exists():
            if not NODE.is_file() or not (PRIV/"account.dpapi").is_file() or not (PRIV/"installed").is_file():
                return 1
            p=subprocess.Popen([str(NODE),"--use-system-ca",str(ROOT/"support"/"run.mjs")], cwd=ROOT,
                 stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,creationflags=CREATE_NO_WINDOW)
            lighting=None
            last_lighting_start=0
            while p.poll() is None and not STOP.exists():
                if (PRIV/"lighting.dpapi").exists() and (lighting is None or lighting.poll() is not None) and time.monotonic()-last_lighting_start>30:
                    last_lighting_start=time.monotonic()
                    try:
                        lighting=subprocess.Popen([str(PYW),str(ROOT/"support"/"lighting_agent.py"),"run"],cwd=ROOT,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,creationflags=CREATE_NO_WINDOW)
                    except OSError: pass
                time.sleep(1)
            if lighting is not None and lighting.poll() is None:
                lighting.terminate()
                try:lighting.wait(timeout=5)
                except subprocess.TimeoutExpired:pass
            if STOP.exists():
                stop_child(p)
                return 0
            # Delay retries after USB disconnect or a crash; never flash or recreate a network.
            for _ in range(20):
                if STOP.exists():
                    return 0
                time.sleep(1)
        return 0
    finally:
        api.CloseHandle(mutex)

def launch():
    STOP.unlink(missing_ok=True)
    subprocess.Popen([str(PYW),str(Path(__file__).resolve()),"supervise"], cwd=ROOT,
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
        creationflags=DETACHED_PROCESS|CREATE_NEW_PROCESS_GROUP)

def start_and_wait(initial=False):
    if ready():
        if not initial: message("LCP is actief: Zigbee, backend en alle vijf LCP-apparaten zijn bevestigd.")
        return 0
    started=time.time()
    launch()
    deadline=time.monotonic()+100
    while time.monotonic()<deadline:
        if ready(since=started-3):
            if not initial: message("LCP is actief. Test altijd de echte iPhone-melding.")
            return 0
        time.sleep(2)
    if initial:
        STOP.touch()
        # Let the supervisor close the receiver before setup permits another attempt.
        time.sleep(40)
    message("De volledige werking kon niet worden bevestigd. Controleer USB, internet en de vijf gekoppelde apparaten. Laat de bestaande werklaptopconfiguratie staan. Open 'LCP-rapport.txt' in de installatiemap.",error=True)
    return 1

def main():
    cmd=sys.argv[1] if len(sys.argv)>1 else "status"
    if cmd=="supervise":
        return supervise()
    if cmd=="autostart":
        if (PRIV/"setup.complete").is_file(): launch()
        return 0
    if cmd=="start":
        return start_and_wait()
    if cmd=="setup-start":
        return start_and_wait(initial=True)
    if cmd=="stop-silent":
        STOP.touch()
        time.sleep(40)
        return 0
    if cmd=="stop":
        if yesno("LCP stoppen? Dan ontvang je tijdelijk geen leerlingoproepen en deurmeldingen via de mini-pc."):
            STOP.touch()
            message("Stop aangevraagd. De Zigbee-ontvanger sluit gecontroleerd af. Gebruik LCP starten om hem opnieuw te activeren.")
        return 0
    if cmd=="frontend":
        os.startfile("http://127.0.0.1:8080")
        return 0
    if cmd=="report":
        log=ROOT/"LCP-rapport.txt"
        if log.exists(): os.startfile(log)
        else: message("Er is nog geen rapport.")
        return 0
    if cmd=="test":
        if yesno("Een echte LCP-testoproep versturen naar de bestaande LCP-app?"):
            result=subprocess.run([str(ROOT/"runtime"/"python.exe"),str(ROOT/"support"/"account.py"),"test"],creationflags=CREATE_NO_WINDOW,capture_output=True)
            message("Testoproep opgeslagen. Controleer je iPhone." if result.returncode==0 else "Test mislukt. Controleer internet en je bestaande LCP-account.", error=result.returncode!=0)
        return 0
    if cmd=="status":
        s,w=read(STATUS),read(WORKER)
        now=time.time()
        bridge=bool(s.get("bridge")) and now-30<=s.get("heartbeat",0)<=now+10
        backend=bool(s.get("workerOnline")) and now-30<=s.get("heartbeat",0)<=now+10
        count=len(NAMES.intersection(s.get("devices",[])))
        message("Zigbee: "+("online" if bridge else "offline")+"\nBackend: "+("aangemeld" if backend else "niet bevestigd")+"\nLCP-apparaten: "+str(count)+"/5\nVolledige werking: "+("bevestigd" if ready() else "niet bevestigd")+"\n\nTest de oproepknop en de sensoren ook fysiek.")
        return 0
    return 1

if __name__=="__main__":
    try:
        raise SystemExit(main())
    except Exception:
        if os.name=="nt" and (len(sys.argv)<2 or sys.argv[1]!="supervise"):
            message("LCP kon de handeling niet afronden. Controleer het lokale rapport. Er zijn geen accountgegevens weergegeven.",error=True)
        raise SystemExit(1)

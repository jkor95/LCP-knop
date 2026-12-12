"""LCP user-session launcher. No passwords in source, arguments, or log files.
The encrypted credential file is bound to the current Windows user by DPAPI.
"""
from __future__ import annotations
import ctypes
from ctypes import wintypes
import getpass
import importlib.util
import json
import os
from pathlib import Path
import sys
import threading
import _thread
import time

ROOT = Path(__file__).resolve().parent.parent
PRIVATE = ROOT / "private"
CREDENTIALS = PRIVATE / "account.dpapi"
BASE = "https://jrlcofhpxvnlqzirjdbd.supabase.co"
KEY = "sb_publishable_l-rXo1gmk9dGQ2QogsUexw_bAZfd84R"

class Blob(ctypes.Structure):
    _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_ubyte))]

def dpapi(data: bytes, decrypt: bool = False) -> bytes:
    if os.name != "nt":
        raise OSError("DPAPI vereist Windows")
    crypt = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.LocalFree.argtypes = [wintypes.HLOCAL]
    kernel.LocalFree.restype = wintypes.HLOCAL
    buffer = ctypes.create_string_buffer(data)
    incoming = Blob(len(data), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_ubyte)))
    outgoing = Blob()
    fn = crypt.CryptUnprotectData if decrypt else crypt.CryptProtectData
    fn.argtypes = [ctypes.POINTER(Blob), ctypes.c_void_p, ctypes.POINTER(Blob), ctypes.c_void_p,
                   ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(Blob)]
    fn.restype = wintypes.BOOL
    # UI forbidden; CurrentUser is the default. Do not use LOCAL_MACHINE.
    try:
        if not fn(ctypes.byref(incoming), None, None, None, None, 1, ctypes.byref(outgoing)):
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            return ctypes.string_at(outgoing.pbData, outgoing.cbData)
        finally:
            kernel.LocalFree(ctypes.cast(outgoing.pbData, wintypes.HLOCAL))
    finally:
        ctypes.memset(ctypes.addressof(buffer), 0, ctypes.sizeof(buffer))

def read_account() -> dict:
    result = json.loads(dpapi(CREDENTIALS.read_bytes(), decrypt=True))
    if not isinstance(result, dict) or not result.get("email") or not result.get("password"):
        raise ValueError("Accountbestand ongeldig")
    return result

def auth(account: dict) -> dict:
    import requests
    r = requests.post(BASE + "/auth/v1/token?grant_type=password", headers={"apikey": KEY},
                      json={"email": account["email"], "password": account["password"]}, timeout=20)
    r.raise_for_status()
    session = r.json()
    uid = session["user"]["id"]
    r = requests.get(BASE + "/rest/v1/lcp_members", params={"select": "role", "user_id": "eq." + uid},
                     headers={"apikey": KEY, "Authorization": "Bearer " + session["access_token"]}, timeout=20)
    r.raise_for_status()
    rows = r.json()
    if not isinstance(rows, list) or not rows or rows[0].get("role") == "viewer":
        raise PermissionError("LCP-account mag geen oproep doen")
    return session

def setup() -> None:
    print("\nEenmalig inloggen met je bestaande LCP-account.")
    print("Niet je Windows-/ICT-account. Het wachtwoord verschijnt niet op het scherm.")
    print("De gegevens gaan via HTTPS naar je bestaande LCP-backend.")
    print("Na controle worden ze met Windows DPAPI voor jouw gebruiker opgeslagen.")
    account = {"email": input("LCP e-mailadres: ").strip(), "password": getpass.getpass("LCP wachtwoord: ")}
    if not account["email"] or not account["password"]:
        raise ValueError("Lege invoer; niets opgeslagen")
    auth(account)  # Read-only membership check. No call or test notification is sent here.
    encrypted = dpapi(json.dumps(account).encode("utf8"))
    temporary = CREDENTIALS.with_suffix(".tmp")
    temporary.write_bytes(encrypted)
    os.replace(temporary, CREDENTIALS)
    print("LCP_ACCOUNT_OK", flush=True)


def _message(text, title="LCP Mini-PC"):
    ctypes.windll.user32.MessageBoxW(None, text, title, 0x40)

def setup_gui():
    """Prompt in the native Windows credential UI; password never enters arguments or files in plaintext."""
    if CREDENTIALS.exists():
        try:
            auth(read_account())
            return
        except Exception:
            pass
    class Info(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("hwndParent", wintypes.HWND),
                    ("pszMessageText", wintypes.LPCWSTR), ("pszCaptionText", wintypes.LPCWSTR),
                    ("hbmBanner", wintypes.HANDLE)]
    api = ctypes.WinDLL("credui", use_last_error=True)
    call = api.CredUIPromptForCredentialsW
    call.argtypes = [ctypes.POINTER(Info), wintypes.LPCWSTR, ctypes.c_void_p, wintypes.DWORD,
                     wintypes.LPWSTR, wintypes.ULONG, wintypes.LPWSTR, wintypes.ULONG,
                     ctypes.POINTER(wintypes.BOOL), wintypes.DWORD]
    call.restype = wintypes.DWORD
    info = Info(ctypes.sizeof(Info), None, "Log in met je bestaande LCP-account (niet je Windows-account).", "LCP eenmalig aanmelden", None)
    while True:
        user = ctypes.create_unicode_buffer(514)
        password = ctypes.create_unicode_buffer(514)
        save = wintypes.BOOL(False)
        rc = call(ctypes.byref(info), "LCP Mini-PC", None, 0, user, len(user), password, len(password), ctypes.byref(save), 0x40000 | 0x80 | 0x2)
        try:
            if rc:
                raise ValueError("Aanmelden afgebroken")
            account = {"email": user.value.strip(), "password": password.value}
            if not account["email"] or not account["password"]:
                _message("Vul je LCP e-mailadres en wachtwoord in.")
                continue
            try:
                auth(account)
                encrypted = dpapi(json.dumps(account).encode("utf8"))
                temporary = CREDENTIALS.with_suffix(".tmp")
                temporary.write_bytes(encrypted)
                os.replace(temporary, CREDENTIALS)
                return
            except Exception as exc:
                _message("LCP-aanmelding niet gelukt (" + error_code(exc) + "). Controleer inloggegevens, internet en LCP-rechten. Probeer opnieuw of annuleer.")
            finally:
                account.clear()
        finally:
            ctypes.memset(ctypes.addressof(password), 0, ctypes.sizeof(password))
            ctypes.memset(ctypes.addressof(user), 0, ctypes.sizeof(user))

def test_call() -> None:
    import requests
    session = auth(read_account())
    r = requests.post(BASE + "/rest/v1/lcp_calls", headers={"apikey": KEY,
                      "Authorization": "Bearer " + session["access_token"]}, json={
                      "source": "test", "message": "LCP test vanaf werklaptop",
                      "created_by": session["user"]["id"]}, timeout=20)
    r.raise_for_status()
    print("LCP_TEST_OPGESLAGEN - controleer de daadwerkelijke melding op je iPhone.", flush=True)

def worker() -> None:
    account = read_account()
    os.environ.update(LCP_EMAIL=account["email"], LCP_PASSWORD=account["password"], LCP_PUBLISHABLE_KEY=KEY)
    spec = importlib.util.spec_from_file_location("lcp_upstream", ROOT / "support" / "upstream_worker.py")
    if spec is None or spec.loader is None:
        raise RuntimeError("Worker ontbreekt")
    impl = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(impl)
    impl.MQTT_HOST = "127.0.0.1"
    impl.MQTT_PORT = 18883
    impl.STATE_FILE = PRIVATE / "sensor_state.json"
    # Do not print device payloads, network keys or request bodies into the share report.
    def safe_log(*args, **kwargs):
        message = str(args[0]) if args else ""
        if message.startswith("MQTT verbonden"):
            print("LCP_WORKER_MQTT_OK", flush=True)
        elif message.startswith("Oproep verzonden"):
            print("LCP_OPROEP_OPGESLAGEN", flush=True)
        elif message.startswith(("Fout", "Waarschuwing", "Instellingen synchroniseren mislukt")):
            print("LCP_WORKER_FOUT " + error_code(args[-1]), flush=True)
        elif message.startswith("MQTT-verbinding verbroken"):
            print("LCP_WORKER_MQTT_VERBROKEN", flush=True)
    impl.print = safe_log
    class LocalWorker(impl.LCPWorker):
        def login(self):
            super().login()
            print("LCP_BACKEND_LOGIN_OK", flush=True)
    local = json.loads((PRIVATE / "local.json").read_text())
    w = LocalWorker()
    w.client.username_pw_set("lcp", local["mqttPassword"])
    # Parent writes a stop command or closes the pipe. Only this worker stops.
    def watch_parent():
        try:
            sys.stdin.readline()
        finally:
            _thread.interrupt_main()
    threading.Thread(target=watch_parent, daemon=True).start()
    w.run()

def error_code(error) -> str:
    response = getattr(error, "response", None)
    if response is not None:
        return "HTTP_" + str(response.status_code)
    return type(error).__name__

def main() -> int:
    try:
        command = sys.argv[1] if len(sys.argv) > 1 else "worker"
        if command == "setup":
            setup()
        elif command == "setup-gui":
            setup_gui()
        elif command == "test":
            test_call()
        elif command == "worker":
            worker()
        else:
            raise ValueError("Onbekende opdracht")
        return 0
    except (KeyboardInterrupt, EOFError):
        if sys.stdout: print("LCP_GESTOPT", flush=True)
        return 0
    except Exception as exc:
        code = error_code(exc)
        if sys.stdout: print("LCP_FOUT " + code, flush=True)
        if code in ("HTTP_400", "HTTP_401", "HTTP_403", "PermissionError"):
            if sys.stdout: print("Controleer je LCP-account en toegangsrechten. Er worden geen rechten verruimd.", flush=True)
            return 40
        if code in ("SSLError", "ProxyError", "ConnectionError"):
            if sys.stdout: print("Netwerk/TLS-controle mislukt; geen certificaatcontrole uitschakelen.", flush=True)
        return 1

if __name__ == "__main__":
    raise SystemExit(main())

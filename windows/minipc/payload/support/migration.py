"""Private transfer of the existing Zigbee network; never exports account credentials."""
from __future__ import annotations
import hashlib, json, os, re, shutil, sys, tempfile, time, zipfile
from pathlib import Path

REQUIRED = {"local.json", "data/configuration.yaml", "data/database.db", "data/coordinator_backup.json"}
OPTIONAL = {"data/devices.yaml", "data/devices.yml", "data/groups.yaml", "data/groups.yml",
            "data/secret.yaml", "data/secrets.yaml", "data/state.json", "sensor_state_v3.json"}
ALLOWED = REQUIRED | OPTIONAL
MAX_FILE = 32 * 1024 * 1024
MAX_TOTAL = 64 * 1024 * 1024
MANIFEST = "manifest.json"

def sha(data):
    return hashlib.sha256(data).hexdigest()

def read_file(p):
    if p.is_symlink() or not p.is_file() or p.stat().st_size > MAX_FILE:
        raise ValueError("Een vereist Zigbee-bestand ontbreekt of is te groot")
    return p.read_bytes()

def validate(data):
    if not REQUIRED.issubset(data) or set(data) - ALLOWED:
        raise ValueError("De Zigbee-overdracht is niet compleet")
    if sum(map(len, data.values())) > MAX_TOTAL or any(len(v) > MAX_FILE for v in data.values()):
        raise ValueError("Overdracht is te groot")
    local = json.loads(data["local.json"])
    if not re.fullmatch(r"[0-9a-f]{64}", local.get("mqttPassword", "")):
        raise ValueError("Bestaande lokale MQTT-instelling niet herkend")
    backup = json.loads(data["data/coordinator_backup.json"])
    if not isinstance(backup, dict) or not backup:
        raise ValueError("Coordinatorback-up ontbreekt of is ongeldig")
    # The old Zigbee database is newline-delimited JSON. It must contain devices.
    records = [json.loads(line) for line in data["data/database.db"].splitlines() if line.strip()]
    if not records or not any(isinstance(rec, dict) and rec.get("type") != "Coordinator" for rec in records):
        raise ValueError("De Zigbee-database bevat geen bekende apparaten")
    if not data["data/configuration.yaml"].strip():
        raise ValueError("Zigbee-configuratie is leeg")

def source_file(src, name):
    if name == "sensor_state_v3.json" and (src.parent / name).is_file():
        return src.parent / name
    return src / name

def snapshot(src):
    files = REQUIRED | {name for name in OPTIONAL if source_file(src, name).is_file()}
    for _ in range(5):
        data = {name: read_file(source_file(src, name)) for name in files}
        if all(sha(read_file(source_file(src, name))) == sha(value) for name, value in data.items()):
            validate(data)
            return data
        time.sleep(.6)
    raise ValueError("Zigbee-bestanden veranderen nog. Sluit LCP af en probeer opnieuw.")

def export(src, dest):
    if not dest.suffix.lower() == ".zip":
        raise ValueError("Kies een ZIP-bestand")
    if dest.exists():
        raise ValueError("Kies een nieuwe bestandsnaam; bestaande back-up wordt niet overschreven")
    data = snapshot(src)
    meta = {"format": "LCP-Zigbee-overdracht-v1", "files": {k: sha(v) for k,v in data.items()}}
    dest.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix="lcp-transfer-", suffix=".pending",dir=dest.parent)
    os.close(fd)
    tmp=Path(name)
    try:
        with zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_DEFLATED) as z:
            for name, value in sorted(data.items()):
                z.writestr(name, value)
            z.writestr(MANIFEST, json.dumps(meta, indent=2))
        # Independently verify the archive before handing it to the user.
        load_archive(tmp)
        if dest.exists(): raise ValueError("De gekozen naam bestaat al; niets overschreven")
        os.rename(tmp, dest)
    finally:
        if tmp.exists():
            tmp.unlink()
    return len(data)

def load_archive(src):
    with zipfile.ZipFile(src) as z:
        entries = z.infolist()
        names = [i.filename for i in entries]
        if len(names) != len(set(names)) or set(names) - (ALLOWED | {MANIFEST}) or MANIFEST not in names:
            raise ValueError("Onbekende of dubbele bestanden in de overdracht")
        if any(i.is_dir() or i.file_size > MAX_FILE for i in entries) or sum(i.file_size for i in entries) > MAX_TOTAL:
            raise ValueError("Onveilige of te grote overdracht")
        meta = json.loads(z.read(MANIFEST))
        if meta.get("format") != "LCP-Zigbee-overdracht-v1":
            raise ValueError("Dit is geen LCP-overdrachtsbestand")
        data = {name: z.read(name) for name in names if name != MANIFEST}
        if meta.get("files") != {k: sha(v) for k,v in data.items()}:
            raise ValueError("De bestandshashes van de overdracht kloppen niet")
        validate(data)
        return data

def import_backup(src, root):
    if src.stat().st_size > MAX_TOTAL:
        raise ValueError("Overdrachtsbestand te groot")
    data = load_archive(src)
    digest = sha(src.read_bytes())
    dest = root / "private"
    marker = dest / "migration.json"
    if dest.exists():
        if marker.is_file() and json.loads(marker.read_text()).get("archive_sha256") == digest:
            print("Bestaande overdracht behouden; niets opnieuw gekopieerd.")
            return
        raise ValueError("Er staat al een andere LCP-configuratie. Niets overschreven.")
    stage = Path(tempfile.mkdtemp(prefix="lcp-import-", dir=root))
    try:
        for name, value in data.items():
            p = stage / name
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(value)
        (stage/"migration.json").write_text(json.dumps({"archive_sha256":digest}), encoding="utf8")
        os.rename(stage, dest)
    finally:
        if stage.exists():
            shutil.rmtree(stage)
    print("Zigbee-overdracht gecontroleerd en teruggezet. Accountgegevens zijn niet meegenomen.")

def main():
    try:
        cmd, path = sys.argv[1:3]
        root = Path(__file__).resolve().parent.parent
        if cmd == "export":
            src = Path(os.environ["LOCALAPPDATA"]) / "LCP" / "Werklaptop" / "private"
            n=export(src, Path(path))
            print(f"Overdracht opgeslagen en gecontroleerd ({n} bestanden).")
        elif cmd == "import":
            import_backup(Path(path), root)
        else:
            raise ValueError("Onbekende opdracht")
        return 0
    except ValueError as e:
        print("GESTOPT:", str(e) if type(e) is ValueError else "Ongeldig LCP-overdrachtsbestand")
    except (OSError, zipfile.BadZipFile, KeyError, TypeError):
        print("GESTOPT: Bestand niet toegankelijk, beschadigd of onvolledig.")
    return 1

if __name__ == "__main__":
    raise SystemExit(main())

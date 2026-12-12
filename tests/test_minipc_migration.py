import importlib.util, tempfile, unittest, json, zipfile
from pathlib import Path
spec=importlib.util.spec_from_file_location("migration",Path(__file__).resolve().parents[1]/"windows/minipc/payload/support/migration.py")
m=importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
class MigrationTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory()
  self.root=Path(self.tmp.name); self.src=self.root/"old"/"private"; (self.src/"data").mkdir(parents=True)
  self.dest=self.root/"lcp.zip"; self.target=self.root/"new"; self.target.mkdir()
  self.cfg=b"version: 5\nserial:\n  port: COM3\n  adapter: zstack\n"
  for name,value in {"local.json":json.dumps({"mqttPassword":"a"*64}).encode(),"data/configuration.yaml":self.cfg,
      "data/database.db":b'{"type":"Coordinator"}\n{"type":"EndDevice"}\n',
      "data/coordinator_backup.json":b'{"metadata":{"format":"zigpy/open-coordinator-backup"}}',
      "data/state.json":b'{}',"account.dpapi":b"SECRET_DATA","data/log.txt":b"log-secret"}.items():
   (self.src/name).write_bytes(value)
  (self.src.parent/"sensor_state_v3.json").write_text('{"states":{}}')
 def tearDown(self): self.tmp.cleanup()
 def test_roundtrip(self):
  m.export(self.src,self.dest)
  before=m.load_archive(self.dest)
  self.assertIn("sensor_state_v3.json",before)
  self.assertNotIn("account.dpapi",before)
  self.assertNotIn("data/log.txt",before)
  m.import_backup(self.dest,self.target)
  self.assertEqual((self.target/"private/data/configuration.yaml").read_bytes(),self.cfg)
  self.assertFalse((self.target/"private/account.dpapi").exists())
  self.assertTrue((self.target/"private/migration.json").exists())
  self.assertEqual((self.target/"private/sensor_state_v3.json").read_text(),'{"states":{}}')
 def test_existing_refusal(self):
  m.export(self.src,self.dest)
  with self.assertRaises(ValueError):m.export(self.src,self.dest)
  (self.target/"private").mkdir()
  with self.assertRaises(ValueError):m.import_backup(self.dest,self.target)
 def test_resume_same_backup_preserves_changes(self):
  m.export(self.src,self.dest); m.import_backup(self.dest,self.target)
  cfg=self.target/"private/data/configuration.yaml"; cfg.write_bytes(b"existing modified")
  m.import_backup(self.dest,self.target)
  self.assertEqual(cfg.read_bytes(),b"existing modified")
 def test_missing_coordinator(self):
  (self.src/"data/coordinator_backup.json").unlink()
  with self.assertRaises(ValueError):m.export(self.src,self.dest)
  self.assertFalse(self.dest.exists())
 def test_path_traversal_refused(self):
  m.export(self.src,self.dest)
  with zipfile.ZipFile(self.dest,"a") as z:z.writestr("../account.dpapi",b"evil")
  with self.assertRaises(ValueError):m.import_backup(self.dest,self.target)
  self.assertFalse((self.target/"private").exists())
 def test_tampered_manifest(self):
  m.export(self.src,self.dest)
  copy=self.root/"bad.zip"
  with zipfile.ZipFile(self.dest) as src, zipfile.ZipFile(copy,"w") as dst:
   for name in src.namelist():
    dst.writestr(name,b"tampered" if name=="data/configuration.yaml" else src.read(name))
  with self.assertRaises(ValueError):m.import_backup(copy,self.target)
  self.assertFalse((self.target/"private").exists())
 def test_other_backup_refused(self):
  m.export(self.src,self.dest); m.import_backup(self.dest,self.target)
  (self.src/"data/state.json").write_text('{"x":1}')
  other=self.root/"other.zip";m.export(self.src,other)
  with self.assertRaises(ValueError):m.import_backup(other,self.target)
 def test_empty_database_refused(self):
  (self.src/"data/database.db").write_text('{"type":"Coordinator"}\n')
  with self.assertRaises(ValueError):m.export(self.src,self.dest)
if __name__=="__main__":unittest.main()

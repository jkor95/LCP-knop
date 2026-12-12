import sys, unittest, time, threading, tempfile
from pathlib import Path
from unittest.mock import Mock, patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"windows/minipc/payload/support"))
import lighting_agent as a
ID="0x0123456789abcdef"
DEVICE={"definition":{"vendor":"Shelly","model":"S4SW-001P8EU"},"type":"Router","interview_state":"SUCCESSFUL","ieee_address":ID,"friendly_name":"Licht 1"}
class TestAgent(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.config=Path(self.tmp.name)/"lighting.dpapi";self.config.touch()
        self.c={"gateway":"x","secret":"x","devices":[ID]}
        self.z=a.Zigbee.__new__(a.Zigbee)
        self.z.lock=threading.RLock();self.z.connected=True;self.z.bridge=True
        self.z.devices={ID:"Licht 1"};self.z.states={ID:("OFF",time.monotonic())}
        self.z.client=Mock();self.z.client.publish.return_value.rc=0
        for name,value in [("CONFIG",self.config),("STOP",self.config.with_name("stop"))]:
            p=patch.object(a,name,value);p.start();self.addCleanup(p.stop)
        p=patch.object(a,"load_config",return_value=self.c);p.start();self.addCleanup(p.stop)
    def command(self,**kw):
        return dict({"id":"x","device_id":ID,"desired":"ON","remaining_ms":20000},**kw)
    def execute(self,**kw):
        return self.z.execute(self.command(**kw),self.c,time.monotonic())
    def test_shelly_only(self):
        self.assertTrue(a.eligible(DEVICE))
        for bad in [{"definition":{"vendor":"SONOFF","model":"S4SW-001P8EU"}},{"type":"EndDevice"},{"friendly_name":"bridge/request"},{"friendly_name":"#"},{"interview_state":"FAILED"},{"ieee_address":"0x1234"}]:
            self.assertFalse(a.eligible({**DEVICE,**bad}))
    def test_rejects_unapproved(self):
        self.assertEqual(self.execute(device_id="0x0000000000000000"),"UNKNOWN")
        self.z.client.publish.assert_not_called()
    def test_rejects_toggle(self):
        self.assertEqual(self.execute(desired="TOGGLE"),"UNKNOWN")
        self.z.client.publish.assert_not_called()
    def test_expired(self):
        self.assertEqual(self.execute(remaining_ms=1),"UNKNOWN")
        self.z.client.publish.assert_not_called()
    def test_stale(self):
        self.z.states[ID]=("OFF",time.monotonic()-100)
        self.assertFalse(self.z.snapshot([ID])[0]["available"])
        self.assertEqual(self.execute(),"UNKNOWN")
        self.z.client.publish.assert_not_called()
    def test_offline(self):
        self.z.connected=False
        self.assertEqual(self.execute(),"UNKNOWN");self.z.client.publish.assert_not_called()
    def test_disabled(self):
        self.config.unlink()
        self.assertEqual(self.execute(),"UNKNOWN");self.z.client.publish.assert_not_called()
    def test_only_explicit_state_publish(self):
        def publish(*args,**kwargs):
            self.z.states[ID]=("ON",time.monotonic()+.001)
            return Mock(rc=0)
        self.z.client.publish.side_effect=publish
        self.assertEqual(self.execute(),"ON")
        self.z.client.publish.assert_called_once_with("zigbee2mqtt/Licht 1/set",'{"state": "ON"}',qos=0,retain=False)
    def test_no_false_success_if_broker_rejects(self):
        self.z.client.publish.return_value.rc=4
        self.assertEqual(self.execute(),"UNKNOWN")
    def test_retained_state_ignored(self):
        msg=Mock(topic="zigbee2mqtt/Licht 1",payload=b'{"state":"ON"}',retain=True)
        self.z.on_message(None,None,msg)
        self.assertEqual(self.z.states[ID][0],"OFF")
    def test_manual_state_updates(self):
        msg=Mock(topic="zigbee2mqtt/Licht 1",payload=b'{"state":"ON"}',retain=False)
        self.z.on_message(None,None,msg)
        self.assertEqual(self.z.snapshot([ID])[0]["state"],"ON")
    def test_disconnect_clears_states(self):
        self.z.on_disconnect();self.assertFalse(self.z.snapshot([ID])[0]["available"])
if __name__=="__main__":unittest.main()

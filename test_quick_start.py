"""Fresh profile, schedule and access boundaries. No account, real scheduler or network."""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock,patch
from contextlib import nullcontext

sys.path.insert(0,str(Path(__file__).resolve().parent/"core"))
import service, portal, engine, extras_tw


class QuickStart(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.schedule=Mock()
        self.courses=[dict(id="101",name="普通心理學"),dict(id="102",name="統計學")]
        self.app=service.Service(self.root,schedule=self.schedule,connect=lambda *_:nullcontext(None))
        self.enterContext(patch.object(service,"courses_page",return_value=self.courses))
        self.scan=self.enterContext(patch.object(portal,"scan",return_value=[]))
        self.enterContext(patch.object(engine,"process",side_effect=lambda *_:dict(
            errors=[],created=1,failed=0,pending=0,cached=0)))
        self.digest=self.enterContext(patch.object(extras_tw,"digest",return_value="測試筆記"))
        self.data=dict(action="save",selected=["101"],enabled=True,time="20:00",
                       frequency="daily",weekdays=[1],visits=False,quick_start=True)
        self.assertFalse(self.app.state()["can_start"])
        self.app.execute({"action":"login","campus":portal.HOST})
        self.wait()
        self.assertTrue(self.app.state()["can_start"])
        self.assertFalse(self.app.prefs()["enabled"])
        self.assertFalse(self.app.prefs()["selected"])
        self.scan.assert_not_called()
        self.digest.assert_not_called()
        self.schedule.apply.assert_not_called()

    def wait(self):
        self.app.worker.join(5)
        self.assertFalse(self.app.worker.is_alive())
        self.assertFalse(self.app.state()["error"])

    def test_commit_and_first_sync_then_scheduled_sync(self):
        self.app.execute(self.data)
        self.wait()
        self.assertEqual(self.schedule.apply.call_count,1)
        saved=self.app.prefs()
        self.assertEqual(saved["time"],"20:00")
        self.assertTrue(saved["enabled"] and saved["quick_start"])
        self.assertFalse(self.app.state()["can_start"])
        self.assertFalse(self.app.state()["upgrade_schedule"])
        self.scan.assert_called_once_with(None,self.root,"101",allow_visits=False)
        self.digest.assert_called_once()
        self.assertEqual(self.digest.call_args.args[2],["101"])
        self.assertFalse((self.root/"private.enc").exists())
        self.assertIn("測試筆記",self.app.state()["message"])
        # Duplicate submit cannot re-run the initial scan or increase the selected scope.
        with self.assertRaises(service.Problem):self.app.execute(self.data)
        self.courses.append(dict(id="303",name="其他課程"))
        self.app.run("scheduled")
        self.assertEqual(self.app.prefs()["selected"],["101"])
        self.assertEqual(self.digest.call_count,2)
        self.assertEqual(self.scan.call_count,2)
        self.assertEqual(self.digest.call_args.args[2],["101"])
        self.app.execute(dict(action="pause"))
        self.app.run("scheduled")
        self.assertEqual(self.digest.call_count,2)

    def test_bad_form_or_schedule_error_never_starts_worker(self):
        for bad in [dict(visits=True),dict(quick_start=1),dict(quick_start="yes"),
                    dict(selected=[]),dict(selected=["999"]),dict(time="24:11")]:
            with self.assertRaises(service.Problem):self.app.execute({**self.data,**bad})
        self.schedule.apply.assert_not_called()
        self.schedule.apply.side_effect=service.Problem("拒絕建立排程")
        with self.assertRaises(service.Problem):self.app.execute(self.data)
        self.assertTrue(self.app.state()["can_start"])
        self.scan.assert_not_called()
        self.digest.assert_not_called()

    def test_manual_and_regular_edits_do_not_auto_enroll(self):
        self.app.execute({**self.data,"enabled":False})
        self.wait()
        self.app.run("scheduled")
        self.digest.assert_called_once()
        edit=self.data.copy()
        del edit["quick_start"]
        self.app.execute(dict(edit,time="16:00",frequency="weekly",weekdays=[2,5]))
        self.assertEqual(self.app.prefs()["weekdays"],[2,5])
        self.assertTrue(self.app.prefs()["quick_start"])
        self.digest.assert_called_once()
        self.app.execute(dict(action="logout"))
        self.assertFalse(self.app.state()["can_start"])
        self.assertFalse(self.app.prefs().get("quick_start"))

    def test_upgrade_keeps_explicit_choices_and_blocks_stale_consent(self):
        (self.root/"private.enc").write_bytes(b"unchanged")
        self.assertFalse(self.app.state()["can_start"])
        with self.assertRaises(service.Problem):self.app.execute(self.data)
        self.assertEqual((self.root/"private.enc").read_bytes(),b"unchanged")
        (self.root/"private.enc").unlink()
        saved=dict(self.app.prefs(),enabled=True,selected=["102"],frequency="weekly",weekdays=[3])
        service.store(self.app.config,saved)
        state=self.app.state()
        self.assertTrue(state["upgrade_schedule"])
        self.assertFalse(state["can_start"])
        self.app.execute(dict(saved,action="save"))
        self.assertFalse(self.app.state()["upgrade_schedule"])
        self.assertEqual(self.app.prefs()["weekdays"],[3])
        self.assertEqual(self.app.prefs()["selected"],["102"])
        self.assertFalse(self.app.prefs().get("quick_start"))
        self.digest.assert_not_called()
        self.scan.assert_not_called()


if __name__=="__main__":unittest.main()

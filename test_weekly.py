"""Offline checks for the day picker, preferences and macOS calendar intervals."""
import plistlib
from unittest.mock import patch

from test_service import OfflineCase, service


class WeeklyScheduleTests(OfflineCase):
    def launcher(self, verb, *args):
        # OfflineCase's fake launcher only knows the daily dictionary format.
        if verb == "bootstrap":
            job = plistlib.loads(self.schedule.file.read_bytes())
            intervals = job["StartCalendarInterval"]
            if isinstance(intervals, list):
                self.operations.append(verb)
                self.assertEqual(args, (self.schedule.target, str(self.schedule.file)))
                self.assertEqual(self.schedule.file.parent, self.jobs)
                if any(interval["Hour"] in self.reject for interval in intervals):
                    return False
                self.active = job
                return True
        return super().launcher(verb, *args)

    def save_weekly(self, days, **settings):
        self.app.execute(self.payload(frequency="weekly", weekdays=days, **settings))

    def assert_intervals(self, days, hour=8, minute=4):
        actual = self.active["StartCalendarInterval"]
        self.assertIsInstance(actual, list)
        expected = [{"Hour": hour, "Minute": minute, "Weekday": d} for d in days]
        self.assertCountEqual(expected, actual)
        self.assertEqual(plistlib.loads(self.schedule.file.read_bytes()), self.active)

    def test_old_settings_and_old_client_remain_daily(self):
        legacy = dict(logged_in=True, courses=self.courses, selected=["101"],
                      visits=True, enabled=True, time="18:45")
        service.store(self.app.config, legacy)
        self.assertEqual(self.app.prefs()["frequency"], "daily")
        self.assertEqual(self.app.state()["weekdays"], [1])
        self.assertEqual(service.read(self.app.config), legacy)
        self.assertFalse(self.operations)
        self.app.execute(self.payload(time="18:45", visits=True))
        self.assertEqual(self.active["StartCalendarInterval"], {"Hour": 18, "Minute": 45})
        self.assertTrue(self.app.prefs()["visits"])

    def test_sunday_single_day_and_every_iso_day(self):
        self.login()
        self.save_weekly([7], time="00:00")
        self.assert_intervals([0], 0, 0)
        self.assertEqual(self.app.state()["weekdays"], [7])
        self.save_weekly([1, 2, 3, 4, 5, 6, 7], time="23:59")
        self.assert_intervals([1, 2, 3, 4, 5, 6, 0], 23, 59)
        self.assertEqual(self.app.state()["frequency"], "weekly")

    def test_change_days_and_switch_to_daily(self):
        self.login()
        self.save_weekly([1, 3, 5])
        self.assert_intervals([1, 3, 5])
        self.save_weekly([1, 3, 5], visits=True)
        self.assertEqual(self.operations, ["bootstrap"])
        self.save_weekly([6, 7])
        self.assert_intervals([6, 0])
        self.assertEqual(self.operations, ["bootstrap", "bootout", "bootstrap"])
        fresh = service.Service(self.root, self.schedule, self.connect)
        self.assertEqual(fresh.state()["weekdays"], [6, 7])
        fresh.execute(self.payload(frequency="daily", weekdays=[6, 7]))
        self.assertEqual(self.active["StartCalendarInterval"], {"Hour": 8, "Minute": 4})
        self.assertEqual(fresh.state()["frequency"], "daily")
        self.connect.assert_not_called()

    def test_manual_mode_and_pause_preserve_weekly_choice(self):
        self.login()
        days = [2, 4, 7]
        self.save_weekly(days, enabled=False)
        self.assertFalse(self.operations)
        self.assertEqual(self.app.prefs()["weekdays"], days)
        self.save_weekly(days, visits=True)
        service.store(self.app.config, {**self.app.prefs(), "logged_in": False})
        before = self.app.prefs()
        self.app.execute({"action": "pause", "frequency": "daily", "weekdays": [1]})
        self.assertEqual(self.app.prefs(), {**before, "enabled": False})
        self.assertIsNone(self.active)
        self.assertFalse(self.schedule.file.exists())
        self.app.run("scheduled")
        self.connect.assert_not_called()

    def test_bad_input_never_replaces_active_schedule(self):
        self.login()
        self.save_weekly([4])
        initial, plist = self.app.config.read_bytes(), self.schedule.file.read_bytes()
        bad_days = [[], None, "1,2", 1, {"1": True}, [None], [True], [False],
                    [0], [-1], [8], [1.0], ["1"], [1, 1], [2, 7, 2],
                    [[1]], [{"day": 1}], [1, "</integer><key>Minute</key>"]]
        bad_modes = [None, "", 1, [], {}, "Weekly", "week", "monthly", "daily\n"]
        for field, values in (("weekdays", bad_days), ("frequency", bad_modes)):
            for value in values:
                data = self.payload(frequency="weekly", weekdays=[3])
                data[field] = value
                with self.subTest(field=field, value=value), self.assertRaises(service.Problem):
                    self.app.execute(data)
        self.assertEqual(self.app.config.read_bytes(), initial)
        self.assertEqual(self.schedule.file.read_bytes(), plist)
        self.assertEqual(self.operations, ["bootstrap"])
        self.assert_intervals([4])

    def test_failed_registration_restores_weekly_job_and_selection(self):
        self.login()
        self.save_weekly([2, 7], time="09:55")
        initial, plist = self.app.config.read_bytes(), self.schedule.file.read_bytes()
        self.reject.add(19)
        with patch.object(service.time, "sleep"), self.assertRaises(service.Problem):
            self.save_weekly([1, 5], time="19:30", selected=["202"])
        self.assertEqual(self.app.config.read_bytes(), initial)
        self.assertEqual(self.schedule.file.read_bytes(), plist)
        self.assert_intervals([2, 0], 9, 55)
        self.connect.assert_not_called()

"""Local-at-capture time zones: progress, learning hours, discovery cache, v1 migration.

Every zone is injected; nothing depends on the host's own time zone.
"""

from dataclasses import asdict
from datetime import datetime
import ctypes
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from zone import learning as L
from zone import local_zone as Z
from zone.core import Calibration, Face, Session, Settings
from zone.local_zone import FixedZoneClock, ZoneClock, named_zone
from zone.progress import DayProgress, HourProgress, ProgressStore, date_id, week_dates

CAL = Calibration(.40, .50, .62)
A = "a"*64
# Solvable movement sums (w, Σu, Σv, Σs, Σuu, Σuv, Σvv, Σus, Σvs).
STATS = [2000.0, 0.0, 0.0, 0.0, 20.0, 0.0, 20.0, 10.0, 0.0]


def instant(text):
    return datetime.fromisoformat(text).timestamp()


def track(store, start, seconds, band="Green", step=1.0):
    """Continuous eligible observations every `step` seconds (max gap 1.5s)."""
    count = int(round(seconds/step))
    for i in range(count+1):
        store.record(band, start+i*step)


class ProgressZoneTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.path = Path(self.temporary.name)/"daily-progress.json"
        self.clock = FixedZoneClock("Asia/Tokyo")
        self.now = instant("2026-11-11T23:00:00+00:00")   # 08:00 Nov 12 in Tokyo
        self.store = ProgressStore(self.path, now=lambda: self.now, zone=self.clock)

    def store_in(self, zone, now=None):
        return ProgressStore(self.path, now=lambda: now if now is not None else self.now, zone=FixedZoneClock(zone))

    def test_local_date_disagrees_with_utc(self):
        self.assertEqual(self.store.today(), "2026-11-12")
        self.assertEqual(date_id(self.now, named_zone("UTC")), "2026-11-11")
        self.store.record("Green", self.now)
        self.store.record("Green", self.now+1)
        day = self.store.day()
        self.assertEqual((day.date_id, day.hours[8].green_seconds, day.time_zones), ("2026-11-12", 1, ["Asia/Tokyo"]))
        self.assertEqual(self.store.day("2026-11-11").tracked_seconds, 0)

    def test_half_and_quarter_hour_zones_split_on_local_hours(self):
        for zone, text, hour in [("Asia/Kolkata", "2026-11-12T10:59:59.500000+05:30", 10),
                                 ("Asia/Kathmandu", "2026-11-12T10:59:59.500000+05:45", 10),
                                 ("Asia/Kolkata", "2026-11-12T23:59:59.500000+05:30", 23)]:
            self.clock.set(zone)
            store = ProgressStore(Path(self.temporary.name)/f"{zone.replace('/', '-')}-{hour}.json", zone=self.clock)
            start = instant(text)
            store.record("Yellow", start)
            store.record("Yellow", start+1)
            first = store.day(text[:10])
            self.assertEqual(first.hours[hour].yellow_seconds, .5, zone)
            following = first if hour < 23 else store.day("2026-11-13")
            self.assertEqual(following.hours[(hour+1) % 24].yellow_seconds, .5, zone)
            self.assertTrue(first.valid and following.valid)

    def test_new_york_dst_spring_and_fall_with_injected_zone(self):
        store = self.store_in("America/New_York")
        spring = instant("2026-03-08T01:59:59.500000-05:00")
        store.record("Yellow", spring)
        store.record("Yellow", spring+1)
        day = store.day("2026-03-08")
        self.assertEqual((day.hours[1].yellow_seconds, day.hours[2].yellow_seconds, day.hours[3].yellow_seconds), (.5, 0, .5))
        fall = instant("2026-11-01T00:59:59-04:00")
        track(store, fall, 2*3600+2)          # 00:59:59 EDT .. 01:00:01 EST, both 01:00 hours
        day = store.day("2026-11-01")
        self.assertEqual(day.hours[0].green_seconds, 1)
        self.assertEqual(day.hours[1].green_seconds, 7200)    # repeated hour shares one bucket
        self.assertEqual(day.hours[2].green_seconds, 1)
        self.assertTrue(day.valid)

    def test_lord_howe_half_hour_dst_transitions(self):
        self.clock.set("Australia/Lord_Howe")
        # Fall back 2026-04-05: 02:00 (+11:00) becomes 01:30 (+10:30); 01:30-02:00 repeats.
        start = instant("2026-04-05T00:59:59+11:00")
        track(self.store, start, 5400+2)
        day = self.store.day("2026-04-05")
        self.assertEqual((day.hours[0].green_seconds, day.hours[1].green_seconds, day.hours[2].green_seconds),
                         (1, 5400, 1))
        # Spring forward 2026-10-04: 02:00 (+10:30) becomes 02:30 (+11:00); hour 2 has 30 minutes.
        start = instant("2026-10-04T01:59:59+10:30")
        track(self.store, start, 1800+2, band="Red")
        day = self.store.day("2026-10-04")
        self.assertEqual((day.hours[1].red_seconds, day.hours[2].red_seconds, day.hours[3].red_seconds), (1, 1800, 1))
        self.assertTrue(self.store.flush())
        reloaded = ProgressStore(self.path, zone=self.clock)
        self.assertEqual(reloaded.day("2026-04-05").hours[1].green_seconds, 5400)

    def test_week_rollover_follows_local_zone(self):
        monday_tokyo = instant("2026-11-15T15:00:00+00:00")   # Mon 00:00 Tokyo, Sun 10:00 New York
        self.assertEqual(week_dates(monday_tokyo, zone=named_zone("Asia/Tokyo"))[0], "2026-11-16")
        self.assertEqual(week_dates(monday_tokyo, zone=named_zone("America/New_York"))[0], "2026-11-09")
        store = ProgressStore(self.path, now=lambda: monday_tokyo - .5, zone=self.clock)
        self.assertEqual(store.week()[-1], "2026-11-15")
        store.record("Green", monday_tokyo - .5)
        store.record("Green", monday_tokyo + .5)
        self.assertEqual(store.day("2026-11-15").hours[23].green_seconds, .5)
        self.assertEqual(store.day("2026-11-16").hours[0].green_seconds, .5)
        store.now = lambda: monday_tokyo + 1
        self.assertEqual(store.week()[0], "2026-11-16")
        self.assertEqual(store.week(-1)[0], "2026-11-09")

    def write_v1(self, days, zone="America/New_York"):
        self.path.write_text(json.dumps({"version": 1, "time_zone": zone, "days": days}))

    def v1_day(self):
        day = DayProgress(date_id="2026-10-26")
        day.add(100, "Green", 12)
        day.add(20, "Red", 23)
        return asdict(day) | {}

    def test_v1_new_york_history_migrates_unchanged_in_another_zone(self):
        legacy = self.v1_day()
        del legacy["time_zones"]
        self.write_v1([legacy])
        tokyo_morning = instant("2026-10-26T09:00:00+09:00")
        store = self.store_in("Asia/Tokyo", tokyo_morning)
        self.assertIsNone(store.error_message)
        day = store.day("2026-10-26")
        # Same recorded date and hour totals; never rebinned to Tokyo hours.
        self.assertEqual((day.green_seconds, day.hours[12].green_seconds, day.hours[23].red_seconds), (100, 100, 20))
        self.assertEqual(day.time_zones, ["America/New_York"])
        self.assertTrue(store.flush())                       # migration is an atomic v2 save
        saved = json.loads(self.path.read_text())
        self.assertEqual((saved["version"], saved["time_zone_policy"]), (2, "local-at-capture"))
        self.assertNotIn("time_zone", saved)
        self.assertEqual(saved["days"][0]["green_seconds"], 100)
        self.assertEqual(saved["days"][0]["time_zones"], ["America/New_York"])
        # Same date experienced in Tokyo: one aggregate with mixed provenance.
        store.record("Yellow", tokyo_morning)
        store.record("Yellow", tokyo_morning+1)
        self.assertTrue(store.flush())
        for zone in ("Asia/Tokyo", "America/New_York", "Asia/Kathmandu"):  # restart anywhere
            day = self.store_in(zone).day("2026-10-26")
            self.assertEqual((day.green_seconds, day.yellow_seconds, day.red_seconds), (100, 1, 20))
            self.assertEqual((day.hours[12].green_seconds, day.hours[9].yellow_seconds), (100, 1))
            self.assertEqual(day.time_zones, ["America/New_York", "Asia/Tokyo"])
            self.assertTrue(day.mixed_time_zones)
        self.assertEqual(list(self.path.parent.glob("*.unreadable-*")), [])

    def test_unknown_or_corrupt_history_still_preserved(self):
        legacy = self.v1_day()
        del legacy["time_zones"]
        v2 = self.v1_day() | {"time_zones": ["Asia/Tokyo"]}
        payloads = [
            {"version": 1, "time_zone": "Asia/Tokyo", "days": [legacy]},          # v1 was only ever New York
            {"version": 1, "time_zone": "America/New_York", "days": [v2]},        # v1 never had provenance
            {"version": 2, "time_zone_policy": "utc", "days": [v2]},
            {"version": 2, "time_zone_policy": "local-at-capture", "days": [v2], "extra": 1},
            {"version": 2, "time_zone_policy": "local-at-capture", "days": [v2 | {"time_zones": ["Asia/Tokyo"]*2}]},
            {"version": 2, "time_zone_policy": "local-at-capture", "days": [v2 | {"time_zones": [7]}]},
            {"version": 2, "time_zone_policy": "local-at-capture", "days": [v2 | {"green_seconds": 30}]},
            {"version": 3, "time_zone_policy": "local-at-capture", "days": []},
        ]
        for index, payload in enumerate(payloads):
            text = json.dumps(payload)
            self.path.write_text(text)
            store = ProgressStore(self.path, zone=self.clock)
            self.assertIsNotNone(store.error_message, index)
            self.assertEqual(store.days, [], index)
            retained = list(self.path.parent.glob("daily-progress.unreadable-*.json"))
            self.assertTrue(any(p.read_text() == text for p in retained), index)

    def test_travel_day_totals_survive_but_bounds_stay_finite(self):
        # Kiritimati (UTC+14) all of Nov 12, then Honolulu (UTC-10): Nov 12 again.
        self.clock.set("Pacific/Kiritimati")
        start = instant("2026-11-12T00:00:00+14:00")
        self.store._integrate(start, start+24*3600, "Green")
        self.clock.set("Pacific/Honolulu")
        self.store._integrate(start+24*3600, start+30*3600, "Green")  # 00:00-06:00 Nov 12 in Honolulu
        day = self.store.day("2026-11-12")
        self.assertEqual(day.tracked_seconds, 30*3600)
        self.assertEqual(day.hours[0].green_seconds, 7200)
        self.assertEqual(day.time_zones, ["Pacific/Kiritimati", "Pacific/Honolulu"])
        self.assertTrue(day.valid)
        self.assertTrue(self.store.flush())
        reloaded = ProgressStore(self.path, zone=self.clock)
        self.assertIsNone(reloaded.error_message)
        self.assertEqual(reloaded.day("2026-11-12").tracked_seconds, 30*3600)
        # A finite bound remains: impossible totals are still corrupt.
        long_trip = DayProgress(date_id="2026-11-13", time_zones=["Pacific/Kiritimati", "Pacific/Honolulu"])
        for hour in range(24):
            long_trip.add(2.9*3600, "Red", hour)         # 69.6h in one date: still legitimate
        self.assertTrue(long_trip.valid)
        long_trip.add(3*3600, "Red", 0)                  # 72.6h: beyond the shared 72h cap
        self.assertFalse(long_trip.valid)
        self.assertTrue(HourProgress(green_seconds=72*3600).valid)
        self.assertFalse(HourProgress(green_seconds=72*3600+1).valid)

    def test_live_zone_switch_uses_new_dates_without_touching_old(self):
        start = instant("2026-11-12T22:00:00+09:00")          # Tokyo evening
        self.store.record("Green", start)
        self.store.record("Green", start+1)
        self.clock.set("America/New_York")                     # system zone changed; 08:00 Nov 12 NY
        self.store.record("Green", start+2)
        self.store.record("Green", start+3)
        day = self.store.day("2026-11-12")
        # The anchor breaks on the switch: start+1..start+2 is binned in neither zone.
        self.assertEqual((day.hours[22].green_seconds, day.hours[8].green_seconds), (1, 1))
        self.assertEqual(day.tracked_seconds, 2)
        self.assertEqual(day.time_zones, ["Asia/Tokyo", "America/New_York"])


class DiscoveryTests(unittest.TestCase):
    def test_cache_refreshes_at_most_once_a_minute_or_when_forced(self):
        zones = iter(["Asia/Tokyo", "Asia/Kolkata", "Asia/Kathmandu", "UTC"])
        mono = [100.0]
        clock = ZoneClock(discover=lambda: named_zone(next(zones)), monotonic=lambda: mono[0])
        for _ in range(1000):
            self.assertEqual(clock.current().key, "Asia/Tokyo")   # per-frame reads never discover
        self.assertEqual(clock.discoveries, 1)
        mono[0] += 59
        self.assertEqual(clock.refresh().key, "Asia/Tokyo")
        mono[0] += 1
        self.assertEqual(clock.refresh().key, "Asia/Kolkata")
        self.assertEqual(clock.refresh(force=True).key, "Asia/Kathmandu")   # resume / time change
        self.assertEqual(clock.discoveries, 3)

    def test_failed_discovery_keeps_last_good_zone(self):
        results = [named_zone("Asia/Tokyo"), None]
        def discover():
            value = results.pop(0) if results else None
            if value is None:
                raise OSError("unavailable")
            return value
        clock = ZoneClock(discover=discover, monotonic=lambda: 0)
        self.assertEqual(clock.current().key, "Asia/Tokyo")
        self.assertEqual(clock.refresh(force=True).key, "Asia/Tokyo")

    def test_windows_ids_map_through_qt_cldr_table(self):
        try:
            import PySide6  # noqa: F401
        except ImportError:
            self.skipTest("Qt not installed")
        expected = {"Tokyo Standard Time": "Asia/Tokyo", "Eastern Standard Time": "America/New_York",
                    "Nepal Standard Time": ("Asia/Katmandu", "Asia/Kathmandu"),
                    "India Standard Time": ("Asia/Calcutta", "Asia/Kolkata"),
                    "Lord Howe Standard Time": "Australia/Lord_Howe", "UTC": ("UTC", "Etc/UTC", "Etc/GMT")}
        from PySide6.QtCore import QLocale
        # System territory varies with LANG (C/unset -> AnyTerritory), so pin each case.
        territories = (None, QLocale.Country.AnyTerritory, QLocale.Country.World,
                       QLocale.Country.UnitedStates)
        for territory in territories:
            for windows_id, iana in expected.items():
                found = Z._iana_from_windows_id(windows_id, territory)
                self.assertIsNotNone(found, (windows_id, territory))
                self.assertIn(found.key, iana if isinstance(iana, tuple) else (iana,), (windows_id, territory))
                self.assertIsNotNone(found.local(0).utcoffset())
        self.assertEqual(Z._iana_from_windows_id("Eastern Standard Time", QLocale.Country.Canada).key,
                         "America/Toronto")   # a real territory still refines the default
        self.assertIsNone(Z._iana_from_windows_id("Not A Real Zone"))
        self.assertIsNone(Z._iana_from_windows_id(""))

    def test_windows_without_automatic_dst_uses_its_fixed_standard_offset(self):
        zone = Z.fixed_zone(-300)
        self.assertEqual(zone.key, "UTC-05:00")
        self.assertEqual(zone.date_id(instant("2026-07-01T04:30:00+00:00")), "2026-06-30")
        self.assertEqual(Z.fixed_zone(345).key, "UTC+05:45")

    def test_discovery_always_returns_a_rule_based_zone(self):
        zone = Z.discover()
        self.assertTrue(Z.valid_key(zone.key))
        self.assertIsNotNone(zone.local(1.8e9).utcoffset())
        system = Z._SystemLocal()
        for stamp in (1.77e9, 1.79e9, 1.8e9):   # winter and summer instants
            self.assertEqual(datetime.fromtimestamp(stamp, system).utcoffset(),
                             datetime.fromtimestamp(stamp).astimezone().utcoffset())


def trained(time_zone=None):
    record = L.fresh(A, 1.8e9, time_zone)
    record["movement"] = {"version": L.MOVEMENT_VERSION, "stats": list(STATS)}
    record["hourEligible"][14] = 7200.0
    record["hourEligible"][9] = 7200.0            # comparison hour without alerts
    record["hourAlerts"][14] = 9.0
    for name, value in (("trustedSeconds", 5000.0), ("qualifiedSessions", 6.0), ("qualifiedDays", 4.0),
                        ("alerts", 9.0), ("lastTrustedWall", 1.8e9)):
        record[name] = value
    record["lastQualifiedDay"] = "2027-01-01"
    record["logA"] = [10.0, .1, .01]
    record["observed"][0] = 7200.0
    return record


def without_hours(record):
    return {k: v for k, v in record.items()
            if k not in ("hourEligible", "hourAlerts", "hourTimeZone", "lastQualifiedDay")}


def sample(mono, zone, hour=9, day="2027-01-01"):
    return L.Sample(mono, 1.8e9+mono, hour, day, "eligible", 0, True, (.40, .50, .62), .05, zone)


class LearningZoneTests(unittest.TestCase):
    def learner(self, zone, record=None, store=None):
        lr = L.Learner(store, zone=FixedZoneClock(zone))
        if record is not None:
            lr.file["active"] = record
        return lr

    def test_missing_zone_is_legacy_new_york_and_hidden_elsewhere(self):
        record = trained()
        self.assertNotIn("hourTimeZone", record)
        self.assertEqual(L.hour_zone(record), "America/New_York")
        self.assertTrue(L.valid_record(record))
        self.assertEqual(self.learner("America/New_York", trained()).insight()[-1], 14)
        tokyo = self.learner("Asia/Tokyo", trained())
        self.assertEqual(tokyo.insight()[0], "insufficient")   # no New York hours as Tokyo hours
        self.assertIsNone(tokyo.progress_pattern())
        self.assertEqual(tokyo.active["hourEligible"][14], 7200.0)   # reads never mutate

    def test_observation_in_new_zone_resets_only_hour_aggregates(self):
        lr = self.learner("Asia/Tokyo")
        lr.file["active"] = trained()
        lr.calibration = CAL
        before = json.loads(json.dumps(lr.active))
        lr.observe(sample(0.0, "Asia/Tokyo"))               # first sample: no elapsed-time decay
        after = lr.active
        self.assertEqual(after["hourTimeZone"], "Asia/Tokyo")
        self.assertEqual(after["hourEligible"], [0.0]*24)
        self.assertEqual(after["hourAlerts"], [0.0]*24)
        self.assertEqual(after["lastQualifiedDay"], "")              # a New York date, not a Tokyo one
        for name in ("qualifiedDays", "qualifiedSessions", "trustedSeconds", "alerts", "logA", "observed"):
            self.assertEqual(after[name], before[name], name)
        self.assertEqual(without_hours(after), without_hours(before))   # movement, geometry, sessions kept
        self.assertEqual(after["movement"]["stats"], STATS)
        lr._refresh_movement(None)
        self.assertIsNotNone(lr.movement)
        for i in range(1, 40):
            lr.observe(sample(i/3, "Asia/Tokyo", hour=9))
        self.assertGreater(lr.active["hourEligible"][9], 0)
        self.assertEqual(lr.active["hourEligible"][14], 0)

    def test_restart_attach_and_undo_in_new_zone(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"learning.json"
            store = L.LearningStore(path)
            store.save({"schema": L.SCHEMA, "active": trained(), "previous": None}, synchronously=True)
            lr = self.learner("Asia/Kolkata", store=L.LearningStore(path))
            self.assertEqual(lr.active["hourEligible"][14], 7200.0)    # legacy file loads intact
            lr.attach(A, CAL, .45, 1.8e9+60, time_zone="Asia/Kolkata")
            self.assertEqual(lr.active["hourTimeZone"], "Asia/Kolkata")
            self.assertEqual(sum(lr.active["hourEligible"]), 0)
            self.assertEqual(lr.active["movement"]["stats"][4], STATS[4]*L.math.pow(.5, 60/L.HALF_LIFE))
            self.assertIsNotNone(lr.movement)
            lr.store.close()
            reloaded = L.LearningStore(path).load()["active"]
            self.assertEqual(reloaded["hourTimeZone"], "Asia/Kolkata")
            self.assertEqual(reloaded["qualifiedSessions"] > 5, True)
            # Height reset in Kolkata, then fly to Tokyo and undo it: restored record has Tokyo hours only.
            lr = self.learner("Asia/Tokyo")
            lr.file["active"] = trained()
            lr.begin_new_epoch(A, CAL, .45, 1.8e9+70, time_zone="Asia/Kolkata")
            self.assertEqual(lr.active["hourTimeZone"], "Asia/Kolkata")
            self.assertTrue(lr.file["previous"]["supersededByReset"])
            lr.undo_reset(A, CAL, .45, 1.8e9+80, time_zone="Asia/Tokyo")
            self.assertEqual(lr.active["hourTimeZone"], "Asia/Tokyo")
            self.assertEqual(sum(lr.active["hourAlerts"]), 0)
            self.assertEqual(lr.active["trustedSeconds"] > 4999, True)
            self.assertIsNotNone(lr.movement)
            # Returning to New York needs no key: legacy shape is kept.
            lr.attach(A, CAL, .45, 1.8e9+90, time_zone="America/New_York")
            self.assertNotIn("hourTimeZone", lr.active)

    def test_invalid_zone_metadata_quarantines_like_other_corruption(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"learning.json"
            for bad in ("", 7, "x"*65):
                record = trained()
                record["hourTimeZone"] = bad
                path.write_text(json.dumps({"schema": L.SCHEMA, "active": record, "previous": None}))
                self.assertIsNone(L.LearningStore(path).load()["active"])
                self.assertTrue((Path(tmp)/"learning.unreadable.json").exists())

    def test_session_feeds_cached_local_hour_and_live_zone_switch(self):
        clock = FixedZoneClock("Asia/Kathmandu")
        wall = [instant("2027-01-01T10:59:58+05:45")]
        lr = L.Learner(None, zone=clock)
        session = Session(Settings(camera="synthetic", calibration=CAL), learner=lr, zone=clock,
                          wall=lambda: wall[0])
        session.start()
        self.assertEqual(lr.active["hourTimeZone"], "Asia/Kathmandu")
        face = [Face(.5, .5, .2, .3, .40, .50, .62)]
        seen = []
        original = lr.observe
        lr.observe = lambda s: (seen.append((s.hour, s.day, s.time_zone)), original(s))
        for i in range(12):
            session.tick(face, 100+i/3)
            wall[0] += 1/3
        self.assertEqual(seen[0], (10, "2027-01-01", "Asia/Kathmandu"))
        self.assertEqual(seen[-1], (11, "2027-01-01", "Asia/Kathmandu"))   # local hour boundary crossed
        clock.set("Asia/Tokyo")                       # system zone changed while tracking
        session.tick(face, 105)
        self.assertEqual(seen[-1], (14, "2027-01-01", "Asia/Tokyo"))
        self.assertEqual(lr.active["hourTimeZone"], "Asia/Tokyo")

    def test_session_frames_never_run_os_discovery(self):
        calls = []
        clock = ZoneClock(discover=lambda: calls.append(1) or named_zone("Asia/Tokyo"), monotonic=lambda: 0)
        session = Session(Settings(camera="synthetic", calibration=CAL), learner=L.Learner(None, zone=clock),
                          zone=clock)
        session.start()
        face = [Face(.5, .5, .2, .3, .40, .50, .62)]
        for i in range(300):
            session.tick(face, 100+i/3)
        self.assertEqual(len(calls), 1)


class LifecycleZoneTests(unittest.TestCase):
    def test_wake_unlock_and_time_change_refresh_zone_only(self):
        from zone.lifecycle import (WindowsSessionEvents, _Message, interruption_reason, refreshes_time_zone,
                                    WM_POWERBROADCAST, WM_WTSSESSION_CHANGE, WM_TIMECHANGE, WM_SETTINGCHANGE)
        from PySide6.QtWidgets import QApplication
        for message, value in [(WM_POWERBROADCAST, 7), (WM_POWERBROADCAST, 18), (WM_WTSSESSION_CHANGE, 8),
                               (WM_TIMECHANGE, 0), (WM_SETTINGCHANGE, 0)]:
            self.assertTrue(refreshes_time_zone(message, value))
            self.assertIsNone(interruption_reason(message, value))
        self.assertFalse(refreshes_time_zone(WM_POWERBROADCAST, 4))
        app = QApplication.instance() or QApplication([])
        calls, resumed = [], []
        with patch("zone.lifecycle.platform.system", return_value="test"):
            events = WindowsSessionEvents(app, 123, calls.append, lambda: resumed.append(1))
        for message, value in [(WM_TIMECHANGE, 0), (WM_POWERBROADCAST, 18), (WM_POWERBROADCAST, 4)]:
            native = _Message(123, message, value, 0)
            self.assertEqual(events.nativeEventFilter(b"windows_generic_MSG", ctypes.addressof(native)), (False, 0))
        self.assertEqual((calls, len(resumed)), (["Sleep"], 2))
        events.close()

    def test_window_switch_shows_new_local_today(self):
        from PySide6.QtWidgets import QApplication
        from zone.core import Store
        from zone.ui import MainWindow
        app = QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as tmp:
            window = MainWindow(Store(Path(tmp)/"settings.json"), "unused.task", preview=True)
            try:
                clock = FixedZoneClock("America/New_York")
                now = instant("2026-11-12T20:00:00-05:00")         # Nov 13 10:00 in Tokyo
                window.local_zone = window.progress_store.zone = clock
                window.zone_key = clock().key
                window.progress_store.now = lambda: now
                window.navigate(1)
                self.assertEqual(window.progress_page.store.today(), "2026-11-12")
                window.progress_page.move_week(-1)
                clock.set("Asia/Tokyo")
                window.refresh_time_zone(force=True)
                self.assertEqual((window.zone_key, window.progress_page.offset, window.progress_page.selected),
                                 ("Asia/Tokyo", 0, None))
                self.assertEqual(window.progress_page.store.today(), "2026-11-13")
                self.assertEqual(window.progress_page.date_label.text(), "Today")
            finally:
                for timer in (window.save_timer, window.timer, window.zone_timer):
                    timer.stop()
                window.session.close()
                window.deleteLater()
                app.processEvents()


class ProfileIsolationTests(unittest.TestCase):
    """Each Windows user has an own, initially empty history; downloads carry none."""

    def make_window(self, profile):
        from zone.core import Store
        from zone.ui import MainWindow
        window = MainWindow(Store(profile/"settings.json"), "unused.task", preview=True)
        clock = FixedZoneClock("Asia/Tokyo")
        window.local_zone = window.progress_store.zone = clock
        window.session.zone = window.session.learner.zone = clock
        return window

    def close(self, window, app):
        for timer in (window.save_timer, window.timer, window.zone_timer):
            timer.stop()
        window.progress_store.flush()
        window.session.close()
        window.deleteLater()
        app.processEvents()

    def test_user_b_starts_empty_after_user_a_records(self):
        from PySide6.QtWidgets import QApplication
        from zone.__main__ import profile_dir
        app = QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as tmp:
            # Two Windows accounts: distinct %LOCALAPPDATA% -> distinct profiles.
            user_a = profile_dir({"LOCALAPPDATA": str(Path(tmp)/"UserA"/"AppData"/"Local")})
            user_b = profile_dir({"LOCALAPPDATA": str(Path(tmp)/"UserB"/"AppData"/"Local")})
            self.assertNotEqual(user_a, user_b)
            now = instant("2026-11-12T12:00:00+09:00")
            a = self.make_window(user_a)
            try:
                a.progress_store.now = lambda: now
                track(a.progress_store, now-60, 60)
                a.session.settings.calibration = CAL
                a.session.settings.camera = "cam-a"
                a.session._attach_learning()
                self.assertTrue(a.commit_settings())
            finally:
                self.close(a, app)
            self.assertEqual(ProgressStore(user_a/"daily-progress.json", zone=FixedZoneClock("Asia/Tokyo"))
                             .day("2026-11-12").tracked_seconds, 60)
            self.assertTrue((user_a/"learning.json").exists() and (user_a/"settings.json").exists())
            b = self.make_window(user_b)
            try:
                b.progress_store.now = lambda: now
                self.assertEqual(b.progress_store.days, [])
                self.assertEqual(b.progress_store.day().tracked_seconds, 0)
                self.assertIsNone(b.session.learner.active)
                self.assertIsNone(b.session.settings.calibration)
                self.assertIsNone(b.progress_store.error_message)
            finally:
                self.close(b, app)
            # User A's data is untouched by user B's first launch.
            self.assertEqual(ProgressStore(user_a/"daily-progress.json", zone=FixedZoneClock("Asia/Tokyo"))
                             .day("2026-11-12").tracked_seconds, 60)
            self.assertFalse((user_b/"daily-progress.json").exists())

    def test_no_seed_profile_or_history_is_bundled(self):
        root = Path(__file__).resolve().parents[1]
        names = {"settings.json", "learning.json", "daily-progress.json", "update-handoff.json"}
        shipped = [p for folder in ("zone", "assets", "packaging") if (root/folder).exists()
                   for p in (root/folder).rglob("*") if p.name in names or p.name.startswith("daily-progress")]
        self.assertEqual(shipped, [])
        build = (root/"build.ps1").read_text(encoding="utf-8")
        self.assertNotIn("Gramercy Systems", build)
        self.assertFalse(any(name in build for name in names))
        installer = (root/"packaging"/"Zone.iss").read_text(encoding="utf-8")
        self.assertIn('Source: "..\\dist\\Zone\\*"; DestDir: "{app}"', installer)
        self.assertNotIn("{localappdata}\\Gramercy Systems", installer)


if __name__ == "__main__":
    unittest.main()

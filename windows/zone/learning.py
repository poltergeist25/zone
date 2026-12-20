"""Silent, local learning sidecar; mirrors native/Sources/PassiveLearning.swift.

Fixed-size decayed aggregates only: no images, landmark sequences, event logs or
identity data. It never changes calibration, levels or delay.

Hour-of-day aggregates (hourEligible, hourAlerts) are local hours in the
record's optional `hourTimeZone`; a missing value means the legacy
America/New_York hours. When the system zone differs, only those hour arrays
and lastQualifiedDay (a date in the old zone) restart, on attach, undo or the
next observation, and they are hidden from reads meanwhile. qualifiedDays,
qualifiedSessions, trustedSeconds, movement, geometry and episode evidence are
kept (same rule as Zone for Mac).
"""

from __future__ import annotations

import hashlib
import json
import math
import os
from pathlib import Path
import tempfile
import threading
import uuid
from collections import namedtuple
from dataclasses import dataclass
from queue import Queue

from . import local_zone
from .local_zone import LEGACY_ZONE, valid_key
from .core import (MovementCorrection, MOVEMENT_MAX_U, MOVEMENT_MAX_V, MOVEMENT_REFRESH, MOVEMENT_STATS,
                   MOVEMENT_TRAIN_YELLOW, MOVEMENT_VERSION, movement_features, valid_movement_stats)

SCHEMA = 1
CATEGORIES = ("eligible", "noFace", "bottom", "side", "ambiguous", "stale", "unknown")
HALF_LIFE = 14*86400.0
EXPIRY = 60*86400.0
MAX_OBSERVED_STEP = .75
MIN_TRUSTED_STEP, MAX_TRUSTED_STEP = .2, .75
MAX_UNKNOWN_STEP = 3600.0
SETTLE = 2.0
FACE_FRESHNESS = 3.0
QUALIFIED_SESSION = 600.0
CHECKPOINT_INTERVAL = 30.0
EDGES = (5.0, 10, 30, 60, 120, 300, 900)
CANDIDATE_MIN_TRUSTED, CANDIDATE_MIN_SESSIONS = 4*3600.0, 3.0
CANDIDATE_PRIOR, CANDIDATE_MAX_INFLUENCE, CANDIDATE_STALE = 4*3600.0, .25, 1800.0
INSIGHT_SESSIONS, INSIGHT_DAYS, INSIGHT_ELIGIBLE, INSIGHT_HOUR = 5.0, 3.0, 2*3600.0, 3600.0
MAX_BYTES = 16*1024
PATTERN_MIN_RATIO, PATTERN_MIN_GAP = 1.5, 0.5   # alerts per eligible hour, Progress summary only
# Controlled-fixture evidence did not qualify the candidate (PASSIVE-LEARNING-IMPLEMENTATION.md).
CANDIDATE_QUALIFIED = False

LIST_FIELDS = {"observed": 7, "noiseEyes": 2, "noiseNose": 2, "noiseChin": 2, "logA": 3, "logB": 3,
               "redDurationHist": 8, "greenReturnHist": 8, "hourEligible": 24, "hourAlerts": 24}
SCALARS = ("createdWall", "lastTrustedWall", "decayWall", "trustedSeconds", "yellowStarts", "redStarts",
           "alerts", "endedByLoss", "alertOutcomes", "greenWithin30s", "qualifiedSessions", "qualifiedDays")


def bin_index(value):
    for i, edge in enumerate(EDGES):
        if value < edge:
            return i
    return 7


def compat(camera, calibration):
    parts = [camera] + ["%.17g" % v for v in (calibration.eyes, calibration.nose, calibration.chin)]
    return hashlib.sha256("|".join(parts).encode()).hexdigest()


def fresh(compat_value, wall, time_zone=None):
    record = {"schema": SCHEMA, "epochID": str(uuid.uuid4()).upper(), "compat": compat_value,
              "supersededByReset": False, "lastQualifiedDay": ""}
    for name in SCALARS:
        record[name] = 0.0
    record["createdWall"] = record["decayWall"] = float(wall)
    for name, size in LIST_FIELDS.items():
        record[name] = [0.0]*size
    if time_zone is not None:
        set_hour_zone(record, time_zone)
    return record


HOUR_FIELDS = ("hourEligible", "hourAlerts")


def hour_zone(r):
    """Zone of a record's hour-of-day aggregates; missing means legacy New York."""
    return r.get("hourTimeZone", LEGACY_ZONE)


def set_hour_zone(r, time_zone):
    # Legacy New York stays implicit so unchanged New York files keep their exact shape.
    if time_zone == LEGACY_ZONE:
        r.pop("hourTimeZone", None)
    else:
        r["hourTimeZone"] = time_zone


def align_hour_zone(r, time_zone):
    """Restart only hour-of-day aggregates and the old-zone qualified day when the
    local zone differs. True if changed."""
    if r is None or not valid_key(time_zone) or hour_zone(r) == time_zone:
        return False
    for name in HOUR_FIELDS:
        r[name] = [0.0]*LIST_FIELDS[name]
    r["lastQualifiedDay"] = ""
    set_hour_zone(r, time_zone)
    return True


def valid_record(r):
    try:
        if (r["schema"] != SCHEMA or len(r["compat"]) != 64 or not isinstance(r["supersededByReset"], bool)
                or len(r["lastQualifiedDay"]) > 10):
            return False
        uuid.UUID(r["epochID"])
        if "hourTimeZone" in r and not valid_key(r["hourTimeZone"]):
            return False
        if set(r) - {"movement", "hourTimeZone"} != {"schema", "epochID", "compat", "supersededByReset", "lastQualifiedDay",
                                     *SCALARS, *LIST_FIELDS}:
            return False
        if "movement" in r and not valid_movement(r["movement"]):
            return False
        values = [r[n] for n in SCALARS]
        for name, size in LIST_FIELDS.items():
            if len(r[name]) != size:
                return False
            values += [v for i, v in enumerate(r[name]) if not (name in ("logA", "logB") and i == 1)]
        signed = [r["logA"][1], r["logB"][1]]
        return (all(isinstance(v, (int, float)) and math.isfinite(v) and v >= 0 for v in values)
                and all(math.isfinite(v) for v in signed))
    except (KeyError, TypeError, ValueError, AttributeError):
        return False


_Rows = namedtuple("_Rows", "eyes nose chin")   # transient eye/nose/chin rows; never stored


def valid_movement(m):
    return (isinstance(m, dict) and set(m) == {"version", "stats"} and m["version"] == MOVEMENT_VERSION
            and valid_movement_stats(m["stats"]))


def decay(r, seconds):
    if seconds <= 0:
        return
    f = math.pow(.5, seconds/HALF_LIFE)
    for name in ("observed", "logA", "logB", "redDurationHist", "greenReturnHist", "hourEligible", "hourAlerts"):
        r[name] = [v*f for v in r[name]]
    for name in ("noiseEyes", "noiseNose", "noiseChin"):
        r[name][0] *= f
    if "movement" in r:
        r["movement"]["stats"] = [v*f for v in r["movement"]["stats"]]
    for name in ("trustedSeconds", "yellowStarts", "redStarts", "alerts", "endedByLoss", "alertOutcomes",
                 "greenWithin30s", "qualifiedSessions", "qualifiedDays"):
        r[name] *= f
    r["decayWall"] += seconds


@dataclass
class Sample:
    mono: float
    wall: float
    hour: int
    day: str
    category: str
    band: int                     # 0 green, 1 yellow, 2 outside/red, 3 alert
    single_face_fresh: bool = False
    landmarks: tuple | None = None  # (eyes, nose, chin)
    deviation: float | None = None
    time_zone: str = LEGACY_ZONE    # zone of `hour`/`day` (cached by Session, never per-frame discovery)


class LearningStore:
    """Atomic, coalesced snapshots on one worker thread; stale sequences are dropped."""

    def __init__(self, path):
        self.path = Path(path)
        self._lock = threading.Lock()
        self._next = 0
        self._written = -1
        self.writes = 0
        self._queue = Queue()
        self._thread = None
        self._closed = False

    def load(self):
        try:
            data = self.path.read_bytes()
        except OSError:
            return {"schema": SCHEMA, "active": None, "previous": None}
        try:
            if len(data) > MAX_BYTES:
                raise ValueError
            file = json.loads(data)
            # Unusable movement sums fall back to untrained without discarding timing evidence.
            for key in ("active", "previous"):
                record = file.get(key) if isinstance(file, dict) else None
                if isinstance(record, dict) and "movement" in record and not valid_movement(record["movement"]):
                    del record["movement"]
            if (not isinstance(file, dict) or file.get("schema") != SCHEMA
                    or set(file) - {"schema", "active", "previous"}
                    or any(file.get(k) is not None and not valid_record(file[k]) for k in ("active", "previous"))):
                raise ValueError
            return {"schema": SCHEMA, "active": file.get("active"), "previous": file.get("previous")}
        except ValueError:
            quarantine = self.path.with_name(self.path.stem+".unreadable.json")  # one bounded slot
            try:
                os.replace(self.path, quarantine)
            except OSError:
                pass
            return {"schema": SCHEMA, "active": None, "previous": None}

    @staticmethod
    def encode(file):
        data = json.dumps(file, sort_keys=True, allow_nan=False, separators=(",", ":")).encode()
        return data if len(data) <= MAX_BYTES else None

    def _write(self, sequence, data):
        with self._lock:
            if sequence <= self._written:
                return
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            fd, name = tempfile.mkstemp(prefix=".learning-", dir=self.path.parent)
            try:
                with os.fdopen(fd, "wb") as f:
                    f.write(data)
                    f.flush()
                    os.fsync(f.fileno())
                os.replace(name, self.path)
            finally:
                if os.path.exists(name):
                    os.unlink(name)
            with self._lock:
                self._written = sequence
                self.writes += 1
        except OSError:
            pass

    def _worker(self):
        while True:
            item = self._queue.get()
            if item is None:
                self._queue.task_done()
                return
            self._write(*item)
            self._queue.task_done()

    def save(self, file, synchronously=False):
        try:
            data = self.encode(file)
        except (TypeError, ValueError):
            return
        if data is None:
            return
        with self._lock:
            sequence = self._next
            self._next += 1
        if synchronously or self._closed:
            self.drain()
            self._write(sequence, data)
            return
        if self._thread is None:
            self._thread = threading.Thread(target=self._worker, name="zone-learning", daemon=True)
            self._thread.start()
        self._queue.put((sequence, data))

    def drain(self):
        if self._thread is not None:
            self._queue.join()

    def close(self):
        """Lifetime boundary: wait for queued and in-flight writes, then stop the worker.
        Later saves (if any) are written synchronously; no write outlives close()."""
        self._closed = True
        thread, self._thread = self._thread, None
        if thread is not None:
            self._queue.join()
            self._queue.put(None)
            thread.join()


class Learner:
    def __init__(self, store=None, zone=None):
        self.store = store
        # Current local zone for read paths (callable -> LocalZone); injected in tests.
        self.zone = zone if zone is not None else local_zone.SYSTEM
        self.file = store.load() if store else {"schema": SCHEMA, "active": None, "previous": None}
        self.calibration = None
        self.yellow = .45
        self._reset_scratch()
        self.last_checkpoint = None
        self.dirty = False
        self.samples_observed = 0
        # Current coefficient snapshot for the active epoch's calibration (None: untrained).
        self.movement = None
        self._movement_refreshed = None

    def _reset_scratch(self):
        self.last = None
        self.settled_since = None
        self.last_trusted = None
        self.red_since = self.alert_since = None
        self.previous_band = 0
        self.session_eligible = 0.0
        self.session_qualified = False

    @property
    def active(self):
        return self.file["active"]

    def _expired(self, r, wall):
        return wall - max(r["lastTrustedWall"], r["createdWall"]) > EXPIRY

    def _end_state(self):
        if self.red_since is not None and self.active is not None:
            self.active["endedByLoss"] += 1
            self.dirty = True
        self._reset_scratch()

    def attach(self, compat_value, calibration, yellow, wall, time_zone=None):
        self._end_state()
        self.calibration, self.yellow = calibration, yellow
        active, previous = self.file["active"], self.file["previous"]
        if active is not None and active["compat"] == compat_value:
            pass
        elif previous is not None and previous["compat"] == compat_value and not previous["supersededByReset"]:
            self.file["previous"], self.file["active"] = active, previous
        else:
            if active is not None:
                self.file["previous"] = active
            self.file["active"] = fresh(compat_value, wall, time_zone)
        if self._expired(self.file["active"], wall):
            self.file["active"] = fresh(compat_value, wall, time_zone)
        if time_zone is not None:
            align_hour_zone(self.file["active"], time_zone)
        self._cross_launch_decay(wall)
        self.dirty = True
        self._checkpoint(force=True)
        self._refresh_movement(None)

    def begin_new_epoch(self, compat_value, calibration, yellow, wall, time_zone=None):
        self._end_state()
        self.calibration, self.yellow = calibration, yellow
        if self.file["active"] is not None:
            old = dict(self.file["active"], supersededByReset=True)
            self.file["previous"] = old
        self.file["active"] = fresh(compat_value, wall, time_zone)
        self.dirty = True
        self._checkpoint(force=True)
        self._refresh_movement(None)

    def undo_reset(self, compat_value, calibration, yellow, wall, time_zone=None):
        self._end_state()
        self.calibration, self.yellow = calibration, yellow
        previous = self.file["previous"]
        if (previous is not None and previous["compat"] == compat_value and previous["supersededByReset"]
                and not self._expired(previous, wall)):
            self.file["active"] = dict(previous, supersededByReset=False)
        else:
            self.file["active"] = fresh(compat_value, wall, time_zone)
        if time_zone is not None:
            align_hour_zone(self.file["active"], time_zone)
        self.file["previous"] = None
        self._cross_launch_decay(wall)
        self.dirty = True
        self._checkpoint(force=True)
        self._refresh_movement(None)

    def update_levels(self, yellow):
        self.yellow = yellow
        self.interrupt()

    def interrupt(self):
        self.last = None
        self.settled_since = None
        self.last_trusted = None

    def end_session(self):
        self._end_state()
        self._checkpoint(force=True, synchronously=True)
        if self.store is not None:
            self.store.drain()   # also quiesce an earlier async write when nothing new was dirty

    def close(self):
        """App quit / profile release: final flush and worker shutdown."""
        self.end_session()
        if self.store is not None:
            self.store.close()

    def _cross_launch_decay(self, wall):
        r = self.file["active"]
        if r is None:
            return
        delta = wall - r["decayWall"]
        if delta > 0 and math.isfinite(delta):
            decay(r, min(delta, EXPIRY))
        r["decayWall"] = max(r["decayWall"], wall if math.isfinite(wall) else r["decayWall"])

    def observe(self, s):
        r = self.file["active"]
        if r is None or not math.isfinite(s.mono) or not math.isfinite(s.wall) or not 0 <= s.hour < 24:
            return
        self.samples_observed += 1
        if s.time_zone != r.get("hourTimeZone", LEGACY_ZONE) and align_hour_zone(r, s.time_zone):
            self.dirty = True
        previous = self.last
        if previous is None:
            self.last = s
            if s.category == "eligible":
                self.settled_since = s.mono
            self.previous_band = s.band
            return
        dt = s.mono - previous.mono
        if dt < 0:
            self.interrupt()
            self.last = s
            return
        decay(r, min(dt, MAX_UNKNOWN_STEP))
        both = previous.category == "eligible" and s.category == "eligible"
        if dt > MAX_OBSERVED_STEP:
            r["observed"][6] += min(dt, MAX_UNKNOWN_STEP)
        else:
            category = "eligible" if both else (previous.category if s.category == "eligible" else s.category)
            r["observed"][CATEGORIES.index(category)] += dt
        if s.category != "eligible" or dt > MAX_OBSERVED_STEP:
            self.settled_since = None
            self.last_trusted = None
        elif self.settled_since is None:
            self.settled_since = s.mono
        if both and MIN_TRUSTED_STEP <= dt <= MAX_TRUSTED_STEP:
            r["hourEligible"][s.hour] += dt
            self.session_eligible += dt
            if not self.session_qualified and self.session_eligible >= QUALIFIED_SESSION:
                self.session_qualified = True
                r["qualifiedSessions"] += 1
                if r["lastQualifiedDay"] != s.day:
                    r["qualifiedDays"] += 1
                    r["lastQualifiedDay"] = s.day
            self._learn_geometry(r, s, dt)
            self._learn_movement(r, s, dt)
        self._episodes(r, previous, s)
        self.last = s
        self.dirty = True
        self._checkpoint(now=s.mono)
        t = self._movement_refreshed
        if t is None or s.mono - t >= MOVEMENT_REFRESH or s.mono < t:
            self._refresh_movement(s.mono)

    def _refresh_movement(self, mono):
        self._movement_refreshed = mono
        r = self.file["active"]
        stats = r.get("movement", {}).get("stats") if r is not None else None
        self.movement = MovementCorrection.solve(stats, self.calibration)

    def _learn_movement(self, r, s, dt):
        # Settled, single-face, uncorrected-green frames only; the target is the
        # baseline measurement, so the model never widens its own training region.
        c = self.calibration
        limit = self.yellow*MOVEMENT_TRAIN_YELLOW
        if (not s.single_face_fresh or self.settled_since is None or s.mono - self.settled_since < SETTLE
                or s.band != 0 or c is None or not c.valid or s.landmarks is None
                or s.deviation is None or not math.isfinite(s.deviation) or s.deviation >= limit):
            return
        eyes, nose, chin = s.landmarks
        if not (0 <= eyes < nose < chin <= 1 and nose - eyes > .003):
            return
        f = movement_features(c, eyes, nose, chin)
        if f is None or abs(f[0]) > MOVEMENT_MAX_U or abs(f[1]) > MOVEMENT_MAX_V:
            return
        u, v = f
        target = c.signed_deviation(_Rows(eyes, nose, chin))
        if not (math.isfinite(target) and -self.yellow < target < limit):
            return
        m = r.get("movement")
        if m is None:
            m = r["movement"] = {"version": MOVEMENT_VERSION, "stats": [0.0]*MOVEMENT_STATS}
        st = m["stats"]
        for i, x in enumerate((1, u, v, target, u*u, u*v, v*v, u*target, v*target)):
            st[i] += dt*x

    def _learn_geometry(self, r, s, dt):
        c = self.calibration
        if (not s.single_face_fresh or self.settled_since is None or s.mono - self.settled_since < SETTLE
                or s.band != 0 or c is None or not c.valid or s.landmarks is None
                or s.deviation is None or not math.isfinite(s.deviation) or s.deviation >= self.yellow):
            self.last_trusted = None
            return
        eyes, nose, chin = s.landmarks
        if not (0 <= eyes < nose < chin <= 1 and nose - eyes > .003):
            self.last_trusted = None
            return
        a = (c.nose - c.eyes) / (nose - eyes)
        b = (c.chin - c.eyes) / (chin - eyes)
        if not (math.isfinite(a) and math.isfinite(b) and a > 0 and b > 0):
            self.last_trusted = None
            return
        rigid = min(1, max(0, (.15 - abs(math.log(a / b))) / .10))
        k = a if abs(math.log(a)) <= abs(math.log(b)) else b
        if rigid < .9 or not .87 <= k <= 1.15:
            self.last_trusted = None
            return
        r["trustedSeconds"] += dt
        r["lastTrustedWall"] = s.wall
        for name, x in (("logA", math.log(a)), ("logB", math.log(b))):
            v = r[name]
            v[0] += dt
            v[1] += dt*x
            v[2] += dt*x*x
        if self.last_trusted is not None and s.mono - self.last_trusted[0] <= MAX_TRUSTED_STEP:
            span = c.chin - c.eyes
            p = self.last_trusted[1]
            steps = ((eyes - p[0])/span, (nose - p[1])/span, (chin - p[2])/span)
            if all(abs(x) < .05 for x in steps):
                for name, x in zip(("noiseEyes", "noiseNose", "noiseChin"), steps):
                    v = r[name]
                    w = v[0] + dt
                    v[1] = (v[1]*v[0] + dt*x*x)/w
                    v[0] = w
        self.last_trusted = (s.mono, s.landmarks)

    def _episodes(self, r, p, s):
        if s.category == "eligible":
            if self.previous_band == 0 and s.band >= 1:
                r["yellowStarts"] += 1
            if self.previous_band < 2 and s.band >= 2 and self.red_since is None:
                r["redStarts"] += 1
                self.red_since = s.mono
            if s.band == 3 and self.alert_since is None:
                r["alerts"] += 1
                r["hourAlerts"][s.hour] += 1
                self.alert_since = s.mono
            if s.band == 0 and self.red_since is not None:
                r["redDurationHist"][bin_index(s.mono - self.red_since)] += 1
                if self.alert_since is not None:
                    back = s.mono - self.alert_since
                    r["alertOutcomes"] += 1
                    r["greenReturnHist"][bin_index(back)] += 1
                    if back <= 30:
                        r["greenWithin30s"] += 1
                self.red_since = self.alert_since = None
            self.previous_band = s.band
        elif s.category == "bottom":
            if s.band == 3 and self.alert_since is None and self.red_since is not None:
                r["alerts"] += 1
                r["hourAlerts"][s.hour] += 1
                self.alert_since = s.mono
        elif self.red_since is not None:
            r["endedByLoss"] += 1
            self.red_since = self.alert_since = None
            self.previous_band = 0
        else:
            self.previous_band = 0

    def _checkpoint(self, now=None, force=False, synchronously=False):
        if not self.dirty or self.store is None:
            return
        if not force and now is not None:
            if self.last_checkpoint is None:
                self.last_checkpoint = now
                return
            if 0 <= now - self.last_checkpoint < CHECKPOINT_INTERVAL:
                return
        if now is not None:
            self.last_checkpoint = now
        self.dirty = False
        self.store.save(json.loads(json.dumps(self.file)), synchronously=synchronously)

    def candidate_reliability(self, wall):
        r = self.file["active"]
        if (r is None or r["trustedSeconds"] < CANDIDATE_MIN_TRUSTED or r["qualifiedSessions"] < CANDIDATE_MIN_SESSIONS
                or wall - r["lastTrustedWall"] > CANDIDATE_STALE or r["logA"][0] <= 0 or r["logB"][0] <= 0):
            return None

        def variance(v):
            m = v[1]/v[0]
            return max(1e-8, v[2]/v[0] - m*m)
        va, vb = variance(r["logA"]), variance(r["logB"])
        influence = CANDIDATE_MAX_INFLUENCE*r["trustedSeconds"]/(r["trustedSeconds"] + CANDIDATE_PRIOR)
        return (va/(va + vb), influence)

    def _hours(self, r):
        """(hourEligible, hourAlerts) valid for the current local zone; zeros when another
        zone's hours are still stored, so old hours are never shown as current local hours."""
        try:
            current = self.zone().key
        except Exception:
            current = None
        if current is not None and hour_zone(r) != current:
            return [0.0]*24, [0.0]*24
        return r["hourEligible"], r["hourAlerts"]

    def insight(self):
        r = self.file["active"]
        if r is None:
            return ("insufficient", 0.0, 0.0, 0.0)
        hour_eligible, hour_alerts = self._hours(r)
        eligible = sum(hour_eligible)
        if r["qualifiedSessions"] < INSIGHT_SESSIONS or r["qualifiedDays"] < INSIGHT_DAYS or eligible < INSIGHT_ELIGIBLE:
            return ("insufficient", r["qualifiedSessions"], r["qualifiedDays"], eligible/3600)
        rate = sum(hour_alerts)/(eligible/3600)
        observed = sum(r["observed"])
        untracked = (observed - r["observed"][0])/observed if observed > 0 else 0
        peak, best = None, 0.0
        for h in range(24):
            if hour_eligible[h] >= INSIGHT_HOUR:
                hour_rate = hour_alerts[h]/(hour_eligible[h]/3600)
                if hour_rate >= 1.5*rate and hour_rate > best:
                    best, peak = hour_rate, h
        within = r["greenWithin30s"]/r["alertOutcomes"] if r["alertOutcomes"] >= 3 else None
        return ("summary", rate, eligible/3600, r["alertOutcomes"], within, untracked, peak)

    def progress_pattern(self):
        """One automatic Progress summary; mirrors Swift PassivePattern.make. Returns
        (hour, tracked_seconds, untracked_fraction) only when one hour clearly exceeds
        the rest of eligible tracking, otherwise None (hidden)."""
        r = self.file["active"]
        if r is None:
            return None
        hour_eligible, hour_alerts = self._hours(r)
        eligible, alerts, observed = sum(hour_eligible), sum(hour_alerts), sum(r["observed"])
        if r["qualifiedSessions"] < INSIGHT_SESSIONS or r["qualifiedDays"] < INSIGHT_DAYS or eligible < INSIGHT_ELIGIBLE \
                or alerts <= 0 or observed <= 0:
            return None
        best = None
        for h in range(24):
            rest_seconds = eligible - hour_eligible[h]
            if hour_eligible[h] < INSIGHT_HOUR or rest_seconds < INSIGHT_HOUR:
                continue
            rate = hour_alerts[h]/(hour_eligible[h]/3600)
            rest = (alerts - hour_alerts[h])/(rest_seconds/3600)
            if rate >= PATTERN_MIN_RATIO*rest and rate - rest >= PATTERN_MIN_GAP and (best is None or rate > best[1]):
                best = (h, rate)
        if best is None:
            return None
        return (best[0], eligible, min(1.0, max(0.0, (observed - r["observed"][0])/observed)))


def candidate_depth_scale(calibration, face, reliability):
    """Same shape as native depthScale(_:reliability:); baseline when reliability is None."""
    a = (calibration.nose - calibration.eyes) / (face.nose - face.eyes)
    b = (calibration.chin - calibration.eyes) / (face.chin - face.eyes)
    if (a - 1) * (b - 1) <= 0:
        return 1
    rigid = min(1, max(0, (.15 - abs(math.log(a / b))) / .10))
    k = a if abs(math.log(a)) <= abs(math.log(b)) else b
    if reliability is None:
        return min(1.5, max(1/1.5, k ** rigid))
    chin_weight, influence = reliability
    weighted = (1 - chin_weight)*math.log(a) + chin_weight*math.log(b)
    log_k = (1 - influence)*math.log(k) + influence*weighted
    return min(1.5, max(1/1.5, math.exp(log_k*rigid)))

"""Local, time-weighted posture history. No face or image data is retained.

Only intervals between two eligible observations count. Calendar buckets are
local at capture: each interval uses the computer's time zone (full DST rules)
in effect when it was recorded; repeated fall-back hours share a bucket. A date
recorded across zones (travel) is one date-as-experienced aggregate whose
`time_zones` lists every zone that contributed. Version-1 files were always
America/New_York; their saved date/hour totals are kept exactly as recorded
(never rebinned) with that zone as provenance.
"""

from .i18n import t
from copy import deepcopy
from dataclasses import asdict, dataclass, field
from datetime import date, timedelta
import json
import math
import os
from pathlib import Path
import tempfile
import time
from uuid import uuid4

from . import local_zone
from .local_zone import LEGACY_ZONE, valid_key


VERSION = 2
POLICY = "local-at-capture"
TIME_ZONE = LEGACY_ZONE      # version-1 provenance only; never a binning rule
BANDS = {"Green": "green_seconds", "Yellow": "yellow_seconds", "Red": "red_seconds"}
# Finite sanity bounds, shared with Zone for Mac. A travel date can be lived
# through for 24h plus the widest real UTC-offset span (UTC-12 to UTC+14 = 26h)
# and repeated zone changes can extend it further, so one date or one wall hour
# may hold up to 72h. Totals must still be finite, non-negative and equal the
# sum of their hours.
MAX_DAY_SECONDS = 72*3600
MAX_HOUR_SECONDS = 72*3600
MAX_ZONES_PER_DAY = 32


def _zone(zone):
    return local_zone.SYSTEM.current() if zone is None else zone() if callable(zone) else zone


def date_id(timestamp, zone=None):
    return _zone(zone).date_id(timestamp)


def week_dates(timestamp, offset=0, zone=None):
    today = _zone(zone).local(timestamp).date()
    monday = today - timedelta(days=today.weekday()) + timedelta(weeks=offset)
    return [(monday + timedelta(days=i)).isoformat() for i in range(7)]


def _valid_date(value):
    try:
        return isinstance(value, str) and date.fromisoformat(value).isoformat() == value
    except (ValueError, TypeError):
        return False


def _number(value):
    return not isinstance(value, bool) and isinstance(value, (int, float)) and math.isfinite(value)


@dataclass
class HourProgress:
    green_seconds: float = 0
    yellow_seconds: float = 0
    red_seconds: float = 0

    @property
    def tracked_seconds(self):
        return self.green_seconds + self.yellow_seconds + self.red_seconds

    @property
    def score(self):
        return 100 * (self.green_seconds + .5*self.yellow_seconds) / self.tracked_seconds if self.tracked_seconds else None

    @property
    def valid(self):
        return (all(_number(v) and 0 <= v <= MAX_HOUR_SECONDS for v in asdict(self).values())
                and self.tracked_seconds <= MAX_HOUR_SECONDS)


@dataclass
class DayProgress(HourProgress):
    date_id: str = ""
    hours: list[HourProgress] = field(default_factory=lambda: [HourProgress() for _ in range(24)])
    # Every zone whose local date this was, first-seen order. More than one = mixed.
    time_zones: list[str] = field(default_factory=list)

    @property
    def mixed_time_zones(self):
        return len(self.time_zones) > 1

    @property
    def green_fraction(self):
        return self.green_seconds/self.tracked_seconds if self.tracked_seconds else None

    @property
    def yellow_fraction(self):
        return self.yellow_seconds/self.tracked_seconds if self.tracked_seconds else None

    @property
    def red_fraction(self):
        return self.red_seconds/self.tracked_seconds if self.tracked_seconds else None

    @property
    def valid(self):
        values = [self.green_seconds, self.yellow_seconds, self.red_seconds]
        return (_valid_date(self.date_id) and len(self.hours) == 24
                and all(isinstance(h, HourProgress) and h.valid for h in self.hours)
                and all(_number(v) and v >= 0 for v in values)
                and self.tracked_seconds <= MAX_DAY_SECONDS
                and isinstance(self.time_zones, list) and len(self.time_zones) <= MAX_ZONES_PER_DAY
                and all(valid_key(z) for z in self.time_zones)
                and len(set(self.time_zones)) == len(self.time_zones)
                and all(abs(sum(getattr(h, key) for h in self.hours)-getattr(self, key)) < .01
                        for key in BANDS.values()))

    def add(self, seconds, band, hour):
        key = BANDS[band]
        setattr(self, key, getattr(self, key)+seconds)
        bucket = self.hours[hour]
        setattr(bucket, key, getattr(bucket, key)+seconds)


class ProgressStore:
    def __init__(self, path, now=time.time, max_sample_gap=1.5, save_interval=30, zone=None):
        self.path = Path(path)
        self.now = now
        # Callable returning a LocalZone; cached system zone unless injected.
        self.zone = zone if zone is not None else local_zone.SYSTEM
        self.max_sample_gap = max_sample_gap
        self.save_interval = save_interval
        self.error_message = None
        self.rejected_samples = 0
        self._days = {}
        self._anchor = None
        self._dirty = False
        self._last_save = None
        self._write_blocked = False
        self._load()

    @property
    def days(self):
        return [deepcopy(self._days[key]) for key in sorted(self._days)]

    def local_zone(self):
        return _zone(self.zone)

    def today(self):
        return self.local_zone().date_id(self.now())

    def week(self, offset=0):
        return week_dates(self.now(), offset, self.local_zone())

    def day(self, date_id=None):
        key = date_id if date_id is not None else self.today()
        if not _valid_date(key):
            raise ValueError(t("Invalid history date"))
        return deepcopy(self._days.get(key, DayProgress(date_id=key)))

    def record(self, state, at, eligible=True):
        if not _number(at):
            self.rejected_samples += 1
            self._anchor = None
            return
        band = state if eligible and state in BANDS else None
        zone = self.local_zone()   # cached read
        if self._anchor is not None and self._anchor[2] != zone.key:
            # Live system-zone change: never bin the straddling interval in
            # either zone; continuity restarts from this sample.
            self._anchor = None
        if self._anchor is not None:
            previous, prior_band, _ = self._anchor
            if at < previous:
                self.rejected_samples += 1
                self._anchor = None
                return
            if at == previous:
                if band is None:
                    self._anchor = None
                return
            if band is not None and at-previous <= self.max_sample_gap:
                self._integrate(previous, at, prior_band, zone)
        self._anchor = (at, band, zone.key) if band is not None else None
        if self._dirty:
            if self._last_save is None:
                self._last_save = at
            elif at-self._last_save >= self.save_interval:
                self._save()
                self._last_save = at

    def _integrate(self, start, end, band, zone=None):
        zone = zone or self.local_zone()   # cached read, never OS discovery
        cursor = start
        while cursor < end:
            # Segments end at the next wall hour or any UTC-offset transition,
            # so skipped/repeated hours (including 30-minute shifts) never
            # integrate a non-existent or duplicated wall period.
            local, boundary = zone.next_boundary(cursor)
            stop = min(end, boundary)
            key = local.date().isoformat()
            day = self._days.get(key)
            if day is None:
                day = DayProgress(date_id=key)
                self._days[key] = day
            if zone.key not in day.time_zones and len(day.time_zones) < MAX_ZONES_PER_DAY:
                day.time_zones.append(zone.key)
            day.add(stop-cursor, band, local.hour)
            cursor = stop
        self._dirty = True

    def flush(self):
        if self._dirty:
            return self._save()
        return not self._write_blocked

    def _save(self):
        if self._write_blocked:
            return False
        temporary = None
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            fd, temporary = tempfile.mkstemp(prefix=".zone-progress-", dir=self.path.parent)
            with os.fdopen(fd, "w", encoding="utf-8") as output:
                json.dump({"version": VERSION, "time_zone_policy": POLICY,
                           "days": [asdict(self._days[key]) for key in sorted(self._days)]},
                          output, allow_nan=False, sort_keys=True)
                output.flush()
                os.fsync(output.fileno())
            os.replace(temporary, self.path)
            self._dirty = False
            self.error_message = None
            return True
        except (OSError, ValueError, TypeError) as error:
            self.set_error("Could not save daily progress: {error}", error=str(error))
            return False
        finally:
            if temporary is not None and os.path.exists(temporary):
                os.unlink(temporary)

    def _load(self):
        if not self.path.exists():
            return
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            version = data.get("version") if isinstance(data, dict) else None
            legacy = type(version) is int and version == 1 and data.get("time_zone") == TIME_ZONE
            current = (type(version) is int and version == VERSION and data.get("time_zone_policy") == POLICY
                       and set(data) == {"version", "time_zone_policy", "days"})
            if not (legacy or current) or not isinstance(data.get("days"), list):
                raise ValueError(t("Unsupported or unreadable history"))
            loaded = {}
            for item in data["days"]:
                item = dict(item)
                if legacy:
                    if "time_zones" in item:
                        raise ValueError(t("Invalid daily totals"))
                    # Version 1 dates/hours were recorded in New York; keep
                    # them exactly and record that as their provenance.
                    item["time_zones"] = [TIME_ZONE]
                item["hours"] = [HourProgress(**h) for h in item["hours"]]
                day = DayProgress(**item)
                if not day.valid or day.date_id in loaded:
                    raise ValueError(t("Invalid daily totals"))
                loaded[day.date_id] = day
            self._days = loaded
            # Migrated totals are written as version 2 on the next ordinary save.
            self._dirty = self._dirty or legacy
        except (OSError, ValueError, TypeError, KeyError, OverflowError) as error:
            # Never replace an unreadable/newer-format file in place. Preserve
            # exact bytes under a unique name before allowing a fresh history.
            aside = self.path.with_name(f"{self.path.stem}.unreadable-{uuid4().hex}.json")
            try:
                self.path.rename(aside)
                self.set_error("Unreadable daily progress was preserved as {file}. Starting a new history.", file=aside.name)
            except OSError:
                self._write_blocked = True
                self.set_error("Daily progress could not be read and will not be overwritten: {error}", error=str(error))

    def set_error(self, key, **values):
        self._error_translation = (key, values)
        self.error_message = t(key, **values)

    def retranslate_error(self):
        if self.error_message and getattr(self, "_error_translation", None):
            key, values = self._error_translation
            self.error_message = t(key, **values)

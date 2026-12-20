"""The computer's actual local time zone, with full DST rules, cached off the frame path.

Progress dates/hours/weeks and learning hours are "local at capture": each
interval is binned by the system zone in effect when it was recorded.

Discovery order (no added dependency; tzdata is already bundled):
1. Windows: GetDynamicTimeZoneInformation (read fresh on every discovery, so a
   changed Windows zone is seen), mapped to IANA with Qt's CLDR table
   (QTimeZone.windowsIdToDefaultIanaId, territory first). If the user turned
   off "Adjust for daylight saving time automatically", Windows itself applies
   no DST, so the fixed standard offset is the actual local rule.
2. Qt's reported system IANA ID.
3. TZ / /etc/localtime (Unix development hosts).
4. The C library's local time (OS DST rules, never a frozen current offset).

`ZoneClock.current()` is a cached read for per-frame callers. Only
`refresh()` (at most once per minute) or `refresh(force=True)` (resume, wake,
unlock, time change, camera start) re-runs discovery. Tests inject a zone
with `named_zone()` / `FixedZoneClock` and never depend on the host zone.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone, tzinfo
import os
from pathlib import Path
import platform
import time
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

LEGACY_ZONE = "America/New_York"   # v1 progress and pre-zone learning records
REFRESH_SECONDS = 60.0
MAX_KEY = 64


@dataclass(frozen=True)
class LocalZone:
    key: str        # provenance: IANA ID, "UTC+05:45" (fixed, no DST) or "system-local"
    tz: tzinfo

    def local(self, timestamp):
        return datetime.fromtimestamp(timestamp, self.tz)

    def date_id(self, timestamp):
        return self.local(timestamp).date().isoformat()

    def next_boundary(self, timestamp):
        """(local wall time at `timestamp`, next instant whose local hour/date can differ).

        Correct for half-hour and 45-minute zones, skipped and repeated hours,
        and 30-minute DST shifts (Lord Howe): any UTC-offset change inside the
        coming wall hour ends the segment at that transition.
        """
        local = self.local(timestamp)
        into = local.minute*60 + local.second + local.microsecond/1e6
        candidate = timestamp + 3600 - into
        offset = local.utcoffset()
        if self.local(candidate).utcoffset() == offset:
            return local, candidate
        low, high = timestamp, candidate   # offset(low) == offset; offset(high) differs
        while high - low > 1e-3:
            middle = (low + high)/2
            if self.local(middle).utcoffset() == offset:
                low = middle
            else:
                high = middle
        # Transitions are whole seconds; snap to avoid sub-millisecond slivers.
        snapped = float(round(high))
        if timestamp < snapped <= candidate and self.local(snapped).utcoffset() != offset \
                and self.local(snapped - .001).utcoffset() == offset:
            high = snapped
        return local, high


def named_zone(key):
    """Deterministic injected zone for tests and v1 provenance."""
    return LocalZone(key, ZoneInfo(key))


def fixed_zone(minutes_east):
    sign = "+" if minutes_east >= 0 else "-"
    hours, minutes = divmod(abs(int(minutes_east)), 60)
    return LocalZone(f"UTC{sign}{hours:02}:{minutes:02}", timezone(timedelta(minutes=minutes_east)))


def valid_key(value):
    return isinstance(value, str) and 0 < len(value) <= MAX_KEY and value.isprintable()


class _SystemLocal(tzinfo):
    """C-library local time: the OS's DST rules, never a fixed current offset."""

    def _offset(self, seconds):
        return timedelta(seconds=time.localtime(seconds).tm_gmtoff)

    def fromutc(self, dt):
        seconds = (dt.replace(tzinfo=None) - datetime(1970, 1, 1)).total_seconds()
        return (dt + self._offset(seconds)).replace(tzinfo=self)

    def utcoffset(self, dt):
        if dt is None:
            return None
        naive = dt.replace(tzinfo=None)
        guess = (naive - datetime(1970, 1, 1)).total_seconds()
        first = self._offset(guess)
        second = self._offset(guess - first.total_seconds())
        return second

    def dst(self, dt):
        return None

    def tzname(self, dt):
        return "system-local"


def _iana_zone(key):
    try:
        if not valid_key(key):
            return None
        return LocalZone(key, ZoneInfo(key))
    except (ZoneInfoNotFoundError, ValueError, OSError):
        return None


def _windows_zone():
    """Fresh Windows zone (no process-lifetime cache) mapped through Qt's CLDR table."""
    if platform.system() != "Windows":
        return None
    import ctypes
    from ctypes import wintypes

    class SYSTEMTIME(ctypes.Structure):
        _fields_ = [(name, wintypes.WORD) for name in
                    ("wYear", "wMonth", "wDayOfWeek", "wDay", "wHour", "wMinute", "wSecond", "wMilliseconds")]

    class DYNAMIC_TIME_ZONE_INFORMATION(ctypes.Structure):
        _fields_ = [("Bias", wintypes.LONG), ("StandardName", wintypes.WCHAR*32),
                    ("StandardDate", SYSTEMTIME), ("StandardBias", wintypes.LONG),
                    ("DaylightName", wintypes.WCHAR*32), ("DaylightDate", SYSTEMTIME),
                    ("DaylightBias", wintypes.LONG), ("TimeZoneKeyName", wintypes.WCHAR*128),
                    ("DynamicDaylightTimeDisabled", wintypes.BOOLEAN)]

    info = DYNAMIC_TIME_ZONE_INFORMATION()
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.GetDynamicTimeZoneInformation.argtypes = [ctypes.POINTER(DYNAMIC_TIME_ZONE_INFORMATION)]
    kernel.GetDynamicTimeZoneInformation.restype = wintypes.DWORD
    if kernel.GetDynamicTimeZoneInformation(ctypes.byref(info)) == 0xFFFFFFFF:
        return None
    if info.DynamicDaylightTimeDisabled:
        # Windows applies standard time all year; that is the real local rule.
        return fixed_zone(-(info.Bias + info.StandardBias))
    return _iana_from_windows_id(info.TimeZoneKeyName)


def _iana_from_windows_id(windows_id, territory=None):
    if not windows_id:
        return None
    try:
        from PySide6.QtCore import QByteArray, QLocale, QTimeZone
    except ImportError:
        return None
    key = QByteArray(windows_id.encode("ascii", "ignore"))
    if territory is None:
        territory = QLocale.system().territory()
    iana = ""
    # A C/unset locale reports AnyTerritory, whose CLDR row is "ZZ" (Etc/GMT-9,
    # EST5EDT: fixed or POSIX-only rules). Only a real territory refines the
    # world default; otherwise use the CLDR "001" zone with full rules.
    names = getattr(QLocale, "Territory", None) or QLocale.Country   # PySide6 names it Country
    if territory not in (names.AnyTerritory, names.World):
        iana = bytes(QTimeZone.windowsIdToDefaultIanaId(key, territory)).decode("ascii", "ignore")
    if not iana:
        iana = bytes(QTimeZone.windowsIdToDefaultIanaId(key)).decode("ascii", "ignore")
    # Qt answers "UTC" when its table cannot convert an ID; only trust that for UTC IDs.
    if iana == "UTC" and "UTC" not in windows_id.upper():
        return None
    return _iana_zone(iana)


def _qt_zone():
    try:
        from PySide6.QtCore import QTimeZone
    except ImportError:
        return None
    try:
        return _iana_zone(bytes(QTimeZone.systemTimeZoneId()).decode("ascii", "ignore"))
    except (TypeError, ValueError):
        return None


def _posix_zone():
    name = os.environ.get("TZ", "").lstrip(":")
    if name:
        found = _iana_zone(name)
        if found:
            return found
    try:
        target = os.path.realpath("/etc/localtime")
    except OSError:
        return None
    marker = "zoneinfo" + os.sep
    if marker in target:
        return _iana_zone(target.split(marker, 1)[1])
    return None


def discover():
    for source in (_windows_zone, _qt_zone, _posix_zone):
        try:
            found = source()
        except (OSError, AttributeError, ValueError, TypeError):
            found = None
        if found is not None:
            return found
    return LocalZone("system-local", _SystemLocal())


class ZoneClock:
    """Cached system zone. `current()` never performs OS discovery after the first call."""

    def __init__(self, discover=discover, monotonic=time.monotonic, interval=REFRESH_SECONDS):
        self._discover = discover
        self._monotonic = monotonic
        self.interval = interval
        self._zone = None
        self._checked = None
        self.discoveries = 0

    def current(self):
        if self._zone is None:
            self.refresh(force=True)
        return self._zone

    __call__ = current

    def refresh(self, force=False):
        """Rediscover at most once per interval, or immediately when forced (resume/time change)."""
        now = self._monotonic()
        if (not force and self._zone is not None and self._checked is not None
                and 0 <= now - self._checked < self.interval):
            return self._zone
        self._checked = now
        self.discoveries += 1
        try:
            zone = self._discover()
        except Exception:   # never let discovery break tracking; keep the last good zone
            zone = None
        if zone is not None:
            self._zone = zone
        elif self._zone is None:
            self._zone = LocalZone("system-local", _SystemLocal())
        return self._zone


class FixedZoneClock:
    """Deterministic injected clock; `set()` simulates a live system-zone change."""

    def __init__(self, zone):
        self.set(zone)

    def set(self, zone):
        self._zone = named_zone(zone) if isinstance(zone, str) else zone

    def current(self):
        return self._zone

    __call__ = current

    def refresh(self, force=False):
        return self._zone


SYSTEM = ZoneClock()

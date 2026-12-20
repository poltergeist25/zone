"""Camera-independent behavior. Image positions are normalized, top down.

This ports Zone's nose/eye crossing rule, not its Apple Vision implementation.
Face geometry is ephemeral association evidence, never biometric identity proof.
"""

from __future__ import annotations

from .i18n import t, language_preference
from dataclasses import dataclass, asdict, field, replace
import json
import math
import os
from pathlib import Path
import statistics
import tempfile


@dataclass(frozen=True)
class Face:
    x: float
    y: float
    width: float
    height: float
    eyes: float
    nose: float
    chin: float

    @property
    def valid(self):
        return (all(math.isfinite(v) for v in asdict(self).values())
                and .04 < self.width < 1 and .07 < self.height < 1
                and 0 <= self.x <= 1 and 0 <= self.y <= 1
                and 0 <= self.eyes < self.nose < self.chin <= 1
                and self.nose - self.eyes > .003)

    @property
    def signature(self):
        return (self.chin - self.eyes) / self.height


@dataclass(frozen=True)
class Calibration:
    eyes: float
    nose: float
    chin: float

    @property
    def valid(self):
        return (all(math.isfinite(v) for v in asdict(self).values())
                and 0 <= self.eyes < self.nose < self.chin <= 1
                and self.nose - self.eyes > .003)

    @property
    def line(self):
        return self.nose + (self.chin - self.nose) / 3

    def depth_scale(self, face):
        # Leaning back/forward rescales the whole face about the image centre.
        # Only eye-nose and eye-chin spans changing together count as depth;
        # the smaller estimate wins and fades out as their proportions differ,
        # so a nod or jaw change is not. Bounded camera projection, not spine
        # or posture ground truth.
        a = (self.nose - self.eyes) / (face.nose - face.eyes)
        b = (self.chin - self.eyes) / (face.chin - face.eyes)
        if (a - 1) * (b - 1) <= 0:
            return 1
        rigid = min(1, max(0, (.15 - abs(math.log(a / b))) / .10))
        k = min(a, b, key=lambda v: abs(math.log(v)))
        return min(1.5, max(1/1.5, k ** rigid))

    def deviation(self, face):
        return max(0, self.signed_deviation(face))

    def signed_deviation(self, face):
        # Compare at the calibrated distance; height changes still cross the
        # fixed line exactly as before, and an unchanged scale is a no-op.
        # Negative above the captured height; movement learning fits this.
        k = self.depth_scale(face)
        nose, eyes = .5 + (face.nose - .5) * k, .5 + (face.eyes - .5) * k
        position = (nose - self.line) / (nose - eyes)
        neutral = (self.nose - self.line) / (self.nose - self.eyes)
        return (.45 * (position - neutral) / -neutral if position < 0
                else .45 + position * .40)


# Movement-aware learning; mirrors native/Sources/Engine.swift MovementLearning.
# A personal, per-camera/calibration coupling between head pose (u: eye-nose vs
# eye-chin span change, a nod) or distance (v: shared span change) and apparent
# height, fitted only from settled green frames. Covariance slopes only: the
# intercept is discarded, so a steady slouch never becomes normal, and a pure
# vertical drop (u = v = 0) is never corrected.
MOVEMENT_VERSION = 1
MOVEMENT_STATS = 9          # [w, Σu, Σv, Σs, Σuu, Σuv, Σvv, Σus, Σvs], dt-weighted
MOVEMENT_MIN_SECONDS, MOVEMENT_PRIOR_SECONDS, MOVEMENT_REFRESH = 900.0, 600.0, 30.0
MOVEMENT_MAX_U, MOVEMENT_MAX_V, MOVEMENT_RIDGE, MOVEMENT_MIN_VARIANCE = .25, .30, .0004, .0001
MOVEMENT_MAX_BETA_U, MOVEMENT_MAX_BETA_V, MOVEMENT_CAP = 1.5, 1.0, .12
MOVEMENT_OOD_SIGMA, MOVEMENT_OOD_MARGIN, MOVEMENT_TRAIN_YELLOW = 3.5, .01, .9
# Bounds relative to the chosen yellow (absolute cap still applies): ordinary
# pose jitter is never corrected and the widest effect scales with strict levels.
MOVEMENT_CAP_FRACTION, MOVEMENT_DEADZONE_FRACTION = .2, .08
# A correction applies only to a fast excursion: within this many seconds of
# the last uncorrected frame in the quiet band (below this fraction of yellow).
# A gradual slouch, however its head tilts, leaves the quiet band long before
# it reaches yellow and is never corrected; a held excursion reverts to raw.
MOVEMENT_QUIET_FRACTION, MOVEMENT_EXCURSION_SECONDS = .5, 1.5


def movement_features(c, eyes, nose, chin):
    try:
        la = math.log((c.nose - c.eyes) / (nose - eyes))
        lb = math.log((c.chin - c.eyes) / (chin - eyes))
    except (ValueError, ZeroDivisionError):
        return None
    if not (math.isfinite(la) and math.isfinite(lb)):
        return None
    return la - lb, (la + lb) / 2


def valid_movement_stats(s):
    return (isinstance(s, list) and len(s) == MOVEMENT_STATS
            and all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) for v in s)
            and s[0] >= 0 and s[4] >= 0 and s[6] >= 0)


@dataclass(frozen=True)
class MovementCorrection:
    """Immutable coefficients. Lowers a score below red by at most the
    level-scaled cap, never raises it, and tapers to zero at red; out-of-range
    pose falls back. Session applies it after the filter and only inside a
    fast excursion, so red, its timer and reacquisition read the raw score."""
    calibration: Calibration
    beta_u: float
    beta_v: float
    mean_u: float
    mean_v: float
    sd_u: float
    sd_v: float

    @staticmethod
    def solve(s, calibration):
        if (s is None or not valid_movement_stats(s) or calibration is None or not calibration.valid
                or s[0] < MOVEMENT_MIN_SECONDS):
            return None
        w = s[0]
        mu, mv, ms = s[1]/w, s[2]/w, s[3]/w
        cuu, cuv, cvv = max(0, s[4]/w - mu*mu), s[5]/w - mu*mv, max(0, s[6]/w - mv*mv)
        cus, cvs = s[7]/w - mu*ms, s[8]/w - mv*ms
        use_u, use_v = cuu >= MOVEMENT_MIN_VARIANCE, cvv >= MOVEMENT_MIN_VARIANCE
        bu = bv = 0.0
        if use_u and use_v:
            a, d = cuu + MOVEMENT_RIDGE, cvv + MOVEMENT_RIDGE
            det = a*d - cuv*cuv
            if det <= 0:
                return None
            bu, bv = (d*cus - cuv*cvs)/det, (a*cvs - cuv*cus)/det
        elif use_u:
            bu = cus/(cuu + MOVEMENT_RIDGE)
        elif use_v:
            bv = cvs/(cvv + MOVEMENT_RIDGE)
        else:
            return None
        shrink = w/(w + MOVEMENT_PRIOR_SECONDS)
        bu = min(MOVEMENT_MAX_BETA_U, max(-MOVEMENT_MAX_BETA_U, bu*shrink))
        bv = min(MOVEMENT_MAX_BETA_V, max(-MOVEMENT_MAX_BETA_V, bv*shrink))
        if not (math.isfinite(bu) and math.isfinite(bv)) or bu == bv == 0:
            return None
        return MovementCorrection(calibration, bu, bv, mu, mv, math.sqrt(cuu), math.sqrt(cvv))

    def adjust(self, raw, face, yellow, red):
        return raw - self.correction(raw, face, yellow, red)

    def correction(self, raw, face, yellow, red):
        """Non-negative amount to subtract from `raw`; 0 when not applicable."""
        if not 0 < raw < red or red <= yellow:
            return 0.0
        f = movement_features(self.calibration, face.eyes, face.nose, face.chin)
        if f is None:
            return 0.0
        u, v = f
        if (abs(u) > MOVEMENT_MAX_U or abs(v) > MOVEMENT_MAX_V
                or self.beta_u and abs(u - self.mean_u) > MOVEMENT_OOD_SIGMA*self.sd_u + MOVEMENT_OOD_MARGIN
                or self.beta_v and abs(v - self.mean_v) > MOVEMENT_OOD_SIGMA*self.sd_v + MOVEMENT_OOD_MARGIN):
            return 0.0
        predicted = self.beta_u*u + self.beta_v*v
        correction = min(min(MOVEMENT_CAP, MOVEMENT_CAP_FRACTION*yellow),
                         max(0, predicted - MOVEMENT_DEADZONE_FRACTION*yellow))
        return min(raw, correction*min(1, (red - raw)/(red - yellow)))


@dataclass
class Settings:
    camera: str = ""
    calibration: Calibration | None = None
    forgiveness: float = 1
    delay: float = 2
    strength: float = 8
    red_alert: bool = True
    yellow: float | None = None
    red: float | None = None
    calibrations: dict = field(default_factory=dict)
    language: str = "system"

    @property
    def yellow_threshold(self):
        return self.yellow if self.yellow is not None else .45*self.forgiveness

    @property
    def red_threshold(self):
        return self.red if self.red is not None else .85*self.forgiveness

    def set_forgiveness(self, value):
        self.forgiveness = min(2, max(.5, value))
        self.yellow = self.red = None

    def set_boundary(self, value, is_red):
        if not math.isfinite(value):
            return
        yellow, red = self.yellow_threshold, self.red_threshold
        if is_red:
            red = max(yellow*1.25, yellow+.15, min(3, value))
        else:
            yellow = max(.15, min(value, red/1.25, red-.15))
        self.yellow, self.red = yellow, red

    def remember_camera(self):
        if self.camera:
            self.calibrations = {**self.calibrations, self.camera: {
                "calibration": asdict(self.calibration) if self.calibration else None,
                "forgiveness": self.forgiveness, "yellow": self.yellow, "red": self.red}}

    def for_camera(self, camera):
        candidate = replace(self, calibrations=dict(self.calibrations))
        candidate.remember_camera()
        saved = candidate.calibrations.get(camera, {})
        candidate.camera = camera
        candidate.calibration = Calibration(**saved["calibration"]) if saved.get("calibration") else None
        candidate.forgiveness = saved.get("forgiveness", 1)
        candidate.yellow, candidate.red = saved.get("yellow"), saved.get("red")
        candidate.validate()
        return candidate

    def validate(self):
        # A corrupt/obsolete language preference must not discard camera heights.
        self.language = language_preference(self.language)
        if not isinstance(self.camera, str) or not isinstance(self.red_alert, bool):
            raise ValueError(t("Invalid camera or alert preference"))
        for v, low, high in [(self.forgiveness, .5, 2), (self.delay, 1, 5),
                             (self.strength, 0, 10)]:
            if isinstance(v, bool) or not isinstance(v, (float, int)) or not math.isfinite(v) or not low <= v <= high:
                raise ValueError(t("Invalid preference range"))
        if self.calibration is not None and not self.calibration.valid:
            raise ValueError(t("Invalid saved height"))
        y, r = self.yellow_threshold, self.red_threshold
        if not all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) for v in (y, r)) or not (.15 <= y and r >= max(y*1.25, y+.15) and r <= 3):
            raise ValueError(t("Invalid yellow or red boundary"))
        if not isinstance(self.calibrations, dict):
            raise ValueError(t("Invalid camera heights"))
        for key, record in self.calibrations.items():
            if not isinstance(key, str) or not key or not isinstance(record, dict):
                raise ValueError(t("Invalid camera height"))
            baseline = record.get("calibration")
            Settings(camera=key, calibration=Calibration(**baseline) if baseline else None,
                     forgiveness=record.get("forgiveness", 1), yellow=record.get("yellow"),
                     red=record.get("red")).validate()


class Store:
    def __init__(self, path):
        self.path = Path(path)
        self.write_blocked = False

    def preserve_unreadable(self):
        from uuid import uuid4
        if self.path.exists():
            try:
                self.path.rename(self.path.with_name(self.path.name+".unreadable-"+str(uuid4())))
            except OSError:
                self.write_blocked = True

    def load(self):
        if not self.path.exists():
            return Settings()
        data = json.loads(self.path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError(t("Saved settings must contain an object"))
        if data.pop("schema", None) not in (1, 2):
            raise ValueError(t("Unsupported settings version"))
        if data.get("calibration") is not None:
            data["calibration"] = Calibration(**data["calibration"])
        result = Settings(**data)
        result.validate()
        return result

    def save(self, settings):
        if self.write_blocked:
            raise OSError(t("Unreadable settings were preserved and cannot be overwritten"))
        settings.validate()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, name = tempfile.mkstemp(prefix=".zone-", dir=self.path.parent)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump({"schema": 2, **asdict(settings)}, f, allow_nan=False)
                f.flush()
                os.fsync(f.fileno())
            os.replace(name, self.path)
        finally:
            if os.path.exists(name):
                os.unlink(name)


class Association:
    def __init__(self):
        self.anchor = None
        self.last = None
        self.missing = False
        self.loss = "unknown"
        self.recent = []

    def select(self, faces, now):
        faces = [f for f in faces if f.valid]
        if self.anchor is None:
            # Explicit calibration can reset this session association. An
            # ambiguous first frame must never choose whichever face is larger.
            eligible = [f for f in faces if abs(f.x - .5) <= .3 and .1 <= f.y <= .9]
            if len(eligible) != 1:
                return None, "ambiguous" if eligible else "unknown"
            selected = eligible[0]
            self.anchor = selected
        else:
            candidates = []
            for f in faces:
                signature = abs(f.signature - self.anchor.signature)
                if signature > .22:
                    continue
                references = [self.last] + ([self.anchor] if self.missing else [])
                costs = []
                for r in references:
                    if r is None:
                        continue
                    dx, dy = abs(f.x-r.x), abs(f.y-r.y)
                    if (.55 <= f.width/r.width <= 1.8 and .55 <= f.height/r.height <= 1.8
                            and dx <= min(.16, max(.065, r.width*.65))
                            and dy <= max(.12, r.height*.85)):
                        costs.append(dx + dy*.5 + signature)
                if costs:
                    candidates.append((min(costs), f))
            candidates.sort(key=lambda item: item[0])
            if len(candidates) > 1 and candidates[1][0] - candidates[0][0] < .12:
                self.missing = True
                self.loss = "ambiguous"
                return None, self.loss
            if not candidates:
                self.missing = True
                # Only a recently observed directional trajectory may initiate
                # a bottom hold. A timeout alone is not bottom-exit evidence.
                if self.loss == "unknown" and self.last is not None and self.recent:
                    old_time, old = self.recent[0]
                    fresh = 0 <= now-self.recent[-1][0] <= .65
                    side = self.last.x-self.last.width/2 < .06 or self.last.x+self.last.width/2 > .94
                    if fresh and side:
                        self.loss = "side"
                    elif (fresh and self.last.chin > .96 and self.last.y-old.y > .025
                          and now-old_time <= 1.5):
                        self.loss = "bottom"
                return None, self.loss
            selected = candidates[0][1]
        self.last = selected
        self.missing = False
        self.loss = "unknown"
        self.recent.append((now, selected))
        self.recent = [(t, f) for t, f in self.recent if now-t <= 1][-8:]
        return selected, "unknown"


@dataclass(frozen=True)
class Result:
    state: str
    score: float | None = None
    deviation: float | None = None
    alert: bool = False
    severity: float = 0
    progress: float = 0


class Session:
    def __init__(self, settings, save=lambda settings: None, learner=None, zone=None, wall=None):
        self.settings = settings
        self.save = save
        # Silent passive-learning sidecar; never changes calibration, levels or delay.
        self.learner = learner
        # Cached local zone (callable -> LocalZone); OS discovery never runs per frame.
        if zone is None:
            from .local_zone import SYSTEM as zone
        self.zone = zone
        self._wall = wall   # injectable wall clock; default reads time.time() at call time
        self._observation = None
        # (next boundary wall, local hour, local date, zone key, zone object)
        self._hour = (-1.0, 0, "", "", None)
        self.enabled = False
        self.paused = False
        self.calibrating = False
        self.samples = []
        self.subject = Association()
        self.last_time = None
        self.out_since = None
        self.filtered = None
        self.quiet_at = None  # last raw frame in the movement quiet band
        self.result = Result("Camera off")
        self.recovery_since = None
        self.was_lost = False
        self.capture_error = False

    def clear(self, state):
        self.out_since = None
        self.filtered = None
        self.quiet_at = None
        self.result = Result(state)
        return self.result

    def start(self):
        self.enabled = True
        self.paused = False
        self.subject = Association()
        self.last_time = None
        self.was_lost = False
        self.capture_error = False
        self._attach_learning()
        return self.clear("Finding you")

    def _attach_learning(self, new_epoch=False):
        if self.learner is None or self.settings.calibration is None:
            return
        from .learning import compat
        args = (compat(self.settings.camera, self.settings.calibration), self.settings.calibration,
                self.settings.yellow_threshold, self.wall())
        (self.learner.begin_new_epoch if new_epoch else self.learner.attach)(*args, time_zone=self.zone().key)

    def _observe_learning(self, now):
        observation, self._observation = self._observation, None
        if self.learner is None or self.learner.active is None:
            return
        if (not self.enabled or self.paused or self.calibrating or self.settings.calibration is None
                or observation is None):
            self.learner.interrupt()
            return
        from .learning import Sample
        wall = self.wall()
        zone = self.zone()   # cached read; refreshed at most once a minute and on resume
        if wall >= self._hour[0] or wall < self._hour[0] - 3600 or zone is not self._hour[4]:
            local, boundary = zone.next_boundary(wall)
            self._hour = (boundary, local.hour, local.strftime("%Y-%m-%d"), zone.key, zone)
        face, loss, count, raw = observation
        result = self.result
        eligible = face is not None and result.score is not None and raw is not None
        if eligible:
            category = "eligible"
        else:
            category = {"bottom": "bottom", "side": "side", "ambiguous": "ambiguous"}.get(loss, "noFace")
        band = 3 if result.alert else {"Green": 0, "Yellow": 1, "Red": 2}.get(result.state, 0)
        self.learner.observe(Sample(now, wall, self._hour[1], self._hour[2], category, band, count == 1,
                                    (face.eyes, face.nose, face.chin) if eligible else None,
                                    raw if eligible else None, self._hour[3]))

    def wall(self):
        import time
        return self._wall() if self._wall is not None else time.time()

    def close(self):
        """End of this Session's profile lifetime (quit or teardown); flushes and stops learning I/O."""
        if self.learner is not None:
            self.learner.close()

    def stop(self, paused=False):
        if self.learner is not None:
            self.learner.end_session()
        self.enabled = False
        self.paused = paused
        self.calibrating = False
        self.samples = []
        self.capture_error = False
        self.last_time = None
        self.subject = Association()
        return self.clear("Paused" if paused else "Camera off")

    def calibrate(self):
        if self.enabled:
            self.capture_error = False
            self.calibrating = True
            self.samples = []
            self.subject = Association()
            self.clear("Hold your comfortable height")

    def cancel_calibration(self):
        self.calibrating = False
        self.samples = []
        self.capture_error = False
        return self.clear("Finding you" if self.enabled else "Camera off")

    def levels_changed(self):
        if self.learner is not None:
            self.learner.update_levels(self.settings.yellow_threshold)
        self.filtered = None
        self.quiet_at = None
        self.out_since = None
        return self.clear("Finding you" if self.enabled else "Paused" if self.paused else "Camera off")

    def tick(self, faces, now):
        result = self._tick(faces, now)
        self._observe_learning(now)
        return result

    def _tick(self, faces, now):
        if not self.enabled:
            return self.result
        if not math.isfinite(now) or self.last_time is not None and now <= self.last_time:
            self.samples = []
            return self.clear("Finding you")
        dt = now-self.last_time if self.last_time is not None else 0
        if dt > .75:
            self.samples = []
            self.clear("Finding you")
            self.was_lost = True
            self.recovery_since = None
        self.last_time = now
        if self.capture_error:
            return self.result
        face, loss = self.subject.select(faces, now)
        self._observation = (face, loss, sum(1 for f in faces if f.valid), None)
        if face is None:
            self.samples = []
            self.was_lost = True
            self.recovery_since = None
            if loss == "bottom" and self.out_since is not None and dt <= .75:
                self.result = Result("Red", alert=self.settings.red_alert and now-self.out_since >= self.settings.delay,
                                     severity=2)
                return self.result  # no measured score or progress for unseen time
            return self.clear("One person at a time" if loss == "ambiguous" else "Finding you")
        if self.calibrating:
            self.samples.append((now, face))
            if len(self.samples) > 1:
                if any(statistics.pstdev(getattr(f, key) for _, f in self.samples) > .008
                       for key in ["eyes", "nose", "chin"]):
                    self.samples = [(now, face)]
            elapsed = now-self.samples[0][0]
            if elapsed >= 3 and len(self.samples) >= 15:
                baseline = Calibration(*(statistics.mean(getattr(f, key) for _, f in self.samples)
                                         for key in ["eyes", "nose", "chin"]))
                candidate = replace(self.settings, calibration=baseline, forgiveness=1,
                                    yellow=None, red=None, calibrations=dict(self.settings.calibrations))
                candidate.remember_camera()
                try:
                    self.save(candidate)
                except (OSError, ValueError):
                    self.calibrating = False
                    self.samples = []
                    self.capture_error = True
                    return self.clear("Couldn’t save height. Try again.")
                self.settings = candidate
                self.calibrating = False
                self.samples = []
                self.was_lost = False
                # A completed ordinary height setup always starts a fresh learning epoch.
                self._attach_learning(new_epoch=True)
                return self.clear("Height saved")
            self.result = Result("Hold your comfortable height", progress=min(1, elapsed/3))
            return self.result
        if self.settings.calibration is None:
            return self.clear("Set your height")
        raw = self.settings.calibration.deviation(face)
        self._observation = (face, loss, self._observation[2], raw)
        yellow, red = self.settings.yellow_threshold, self.settings.red_threshold
        # Bottom-return green clears on its first valid frame. Other uncertain
        # reacquisition needs two observations separated by at least .16s.
        if self.was_lost and raw >= yellow:
            if self.recovery_since is None:
                self.recovery_since = now
            if now-self.recovery_since < .16:
                return self.clear("Finding you")
        self.was_lost = False
        self.recovery_since = None
        alpha = 1 if dt <= 0 or dt > .75 else 1-math.exp(-dt/.2)
        self.filtered = raw if self.filtered is None or raw < self.filtered else self.filtered+alpha*(raw-self.filtered)
        if raw < red:
            self.out_since = None
        elif self.filtered >= red and self.out_since is None:
            self.out_since = now
        # Zone, red timer, alert and reacquisition are always the uncorrected
        # path. Learned movement coupling (exactly this calibration, only inside
        # a fast excursion from the quiet band) refines the live estimate, and
        # only within the zone the raw path chose; the learner sees raw input.
        d = self.filtered
        zone = "Green" if d < yellow else "Yellow" if d < red else "Red"
        if raw < MOVEMENT_QUIET_FRACTION*yellow:
            self.quiet_at = now
        movement = getattr(self.learner, "movement", None)
        if (movement is not None and movement.calibration == self.settings.calibration
                and self.quiet_at is not None and 0 <= now-self.quiet_at <= MOVEMENT_EXCURSION_SECONDS):
            d = max(0 if zone == "Green" else yellow, d - movement.correction(d, face, yellow, red))
        alert = self.settings.red_alert and self.out_since is not None and now-self.out_since >= self.settings.delay
        severity = 0 if zone == "Green" else min(3, 1+(d-yellow)/(red-yellow))
        # Same displayed scale as the native Mac LiveScoreStore: 100 at
        # baseline, 85 at yellow, 50 at red, then down toward zero.
        score = (100-15*d/yellow if d < yellow else 85-35*(d-yellow)/(red-yellow) if d < red
                 else max(0, 50-50*(d-red)/red))
        self.result = Result(zone, score, d, alert, severity)
        return self.result

    def watchdog(self, now):
        if self.enabled and self.last_time is not None and now-self.last_time > .75:
            self.samples = []
            self.was_lost = True
            self.recovery_since = None
            return self.clear("Camera interrupted")
        return self.result

"""Movement-aware learning through the real Session + Learner consumers.

Synthetic traces only (../../benchmarks/movement-traces.json, version 1).
"""
import json
import math
import os
from dataclasses import replace
from pathlib import Path
import tempfile
import unittest

from zone.core import Calibration, Face, MovementCorrection, Session, Settings, MOVEMENT_CAP
from zone.learning import Learner, LearningStore

TRACES = Path(__file__).resolve().parents[2]/"benchmarks"/"movement-traces.json"
DATA = json.loads(TRACES.read_text())
CAL = Calibration(*DATA["calibration"])
DT = 1/DATA["rate"]


def to_face(row):
    eyes, nose, chin = row
    s = (chin-eyes)/(CAL.chin-CAL.eyes)
    return Face(.5, (eyes+chin)/2, .2*s, .25*s, eyes, nose, chin)


def band(result):
    return 3 if result.alert else {"Green": 0, "Yellow": 1, "Red": 2}.get(result.state, -1)


class Run:
    def __init__(self, learner=None, settings=None):
        self.session = Session(settings or Settings(camera="synthetic-cam", calibration=CAL), learner=learner)
        self.session.start()
        self.t = 1000.0

    def feed(self, rows, lost_every=None):
        out = []
        for i, row in enumerate(rows):
            self.t += DT
            faces = [] if lost_every and i % lost_every == 0 else [to_face(row)]
            out.append(band(self.session.tick(faces, self.t)))
        return out

    def scores(self, rows):
        out = []
        for row in rows:
            self.t += DT
            r = self.session.tick([to_face(row)], self.t)
            out.append(r.deviation)
        return out


def trained_learner(store=None):
    learner = Learner(store)
    Run(learner).feed(DATA["train"])
    return learner


class MovementLearningTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.learner = trained_learner()
        cls.learner._refresh_movement(None)   # final snapshot (live refresh is every 30 s)
        cls.model = cls.learner.movement

    def trained_run(self):
        learner = Learner()
        learner.file = json.loads(json.dumps(self.learner.file))
        run = Run(learner)
        learner._refresh_movement(None)
        self.assertEqual(learner.movement, self.model)
        return run

    def test_untrained_is_exactly_existing_behavior(self):
        fresh = Learner()
        a, b = Run(fresh), Run(None)
        self.assertIsNone(fresh.movement)
        rows = DATA["heldout"][:900]
        self.assertEqual(a.scores(rows), b.scores(rows))

    def test_learns_bounded_personal_coupling(self):
        m = self.model
        self.assertIsNotNone(m)
        self.assertGreater(m.beta_u, .05)          # nods lower apparent height for this synthetic user
        self.assertLessEqual(abs(m.beta_u), 1.5)
        self.assertLessEqual(abs(m.beta_v), 1.0)
        self.assertEqual(m.calibration, CAL)

    def test_heldout_warning_states_are_the_uncorrected_path(self):
        # Superseded oracle: v1 required trained warnings < 60% of baseline on this
        # fixture. Its warnings come from slow, held excursions, which covariance
        # cannot tell apart from a slouch with head tilt (review M1), so warning
        # state is now never corrected: 71 warning frames before and after.
        rows = DATA["heldout"]
        base = Run(None).feed(rows)
        trained = self.trained_run().feed(rows)
        self.assertGreater(sum(b > 0 for b in base), 20)
        self.assertEqual(trained, base)

    def test_true_drops_warn_on_the_same_frame_and_stay_warning(self):
        for name, rows in DATA["slouch"].items():
            base = Run(None).feed(rows)
            trained = self.trained_run().feed(rows)
            for level in (1, 2, 3):
                first = lambda seq: next((i for i, b in enumerate(seq) if b >= level), None)
                if first(base) is not None:
                    # Never later; red and alert onsets are frame-identical.
                    self.assertIsNotNone(first(trained), (name, level))
                    self.assertLessEqual(first(trained), first(base), (name, level))
                    if level >= 2:
                        self.assertEqual(first(trained), first(base), (name, level))
            # Every red/alert frame stays red/alert; sustained yellow stays non-green.
            for i, (b, t) in enumerate(zip(base, trained)):
                if b >= 2:
                    self.assertEqual(t, b, (name, i))
            hold = [t for b, t in zip(base, trained) if b == 1]
            if name == "yellow":
                self.assertGreater(sum(t >= 1 for t in hold), .9*len(hold), name)

    def test_correction_is_bounded_and_never_touches_red(self):
        run = self.trained_run()
        m = self.model
        for row in DATA["heldout"][:600] + DATA["slouch"]["red_nod"]:
            face = to_face(row)
            raw = CAL.deviation(face)
            adjusted = m.adjust(raw, face, .45, .85)
            self.assertLessEqual(abs(raw-adjusted), MOVEMENT_CAP+1e-12)
            self.assertEqual(adjusted >= .85, raw >= .85)
            if raw >= .85:
                self.assertEqual(adjusted, raw)
        self.assertIs(run.session.learner.movement, run.session.learner.movement)

    def test_out_of_distribution_falls_back(self):
        for row in DATA["extreme"]:
            face = to_face(row)
            raw = CAL.deviation(face)
            self.assertEqual(self.model.adjust(raw, face, .45, .85), raw)

    def test_persistent_low_sitting_teaches_nothing_and_nothing_drifts(self):
        learner = Learner()
        run = Run(learner)
        settings_before = (run.session.settings.calibration, run.session.settings.yellow_threshold,
                           run.session.settings.red_threshold, run.session.settings.delay)
        run.feed(DATA["persistent"])
        self.assertIsNone(learner.movement)
        s = run.session.settings
        self.assertEqual((s.calibration, s.yellow_threshold, s.red_threshold, s.delay), settings_before)
        # A long real slouch afterwards with a trained model never changes levels either.
        run2 = self.trained_run()
        run2.feed(DATA["slouch"]["deep"]*4)
        s2 = run2.session.settings
        self.assertEqual((s2.calibration, s2.yellow_threshold, s2.red_threshold), (CAL, .45, .85))

    def test_loss_and_reacquisition_freeze_learning(self):
        learner = Learner()
        run = Run(learner)
        run.feed(DATA["train"][:600])
        before = learner.active["movement"]["stats"][0]
        # Every frame lost/reacquired alternately: never settled, nothing learned.
        run.feed(DATA["train"][600:900], lost_every=2)
        self.assertLessEqual(learner.active["movement"]["stats"][0], before)   # decays, never grows
        # Ambiguous: two faces.
        for row in DATA["train"][900:1000]:
            run.t += DT
            run.session.tick([to_face(row), replace(to_face(row), x=.52)], run.t)
        self.assertLessEqual(learner.active["movement"]["stats"][0], before)

    def test_calibration_or_camera_change_isolates_the_model(self):
        learner = Learner()
        learner.file = json.loads(json.dumps(self.learner.file))
        wall = learner.active["decayWall"]
        learner.attach(learner.active["compat"], CAL, .45, wall)
        self.assertEqual(learner.movement, self.model)
        other = Calibration(.38, .49, .61)
        from zone.learning import compat
        learner.attach(compat("synthetic-cam", other), other, .45, wall)
        self.assertIsNone(learner.movement)
        learner.begin_new_epoch(compat("synthetic-cam", CAL), CAL, .45, wall)
        self.assertIsNone(learner.movement)
        # A snapshot for another calibration is never applied by the Session.
        stale = Learner()
        stale.movement = replace(self.model, calibration=other)
        rows = DATA["heldout"][:600]
        self.assertEqual(Run(stale).scores(rows), Run(None).scores(rows))

    def test_persistence_versioned_corrupt_and_coalesced(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"learning.json"
            store = LearningStore(path)
            learner = Learner(store)
            run = Run(learner)
            writes_before = store.writes
            run.feed(DATA["train"])
            run.session.close()
            frames = len(DATA["train"])
            self.assertLessEqual(store.writes-writes_before, frames*DT/30+3)   # ≤ one write per 30 s
            saved = json.loads(path.read_text())
            self.assertEqual(saved["active"]["movement"]["version"], 1)
            self.assertLess(len(path.read_bytes()), 16*1024)
            reloaded = Learner(LearningStore(path))
            reloaded.attach(saved["active"]["compat"], CAL, .45, saved["active"]["decayWall"])
            self.assertIsNotNone(reloaded.movement)
            learner._refresh_movement(None)
            self.assertAlmostEqual(reloaded.movement.beta_u, learner.movement.beta_u, places=6)
            reloaded.close()
            for bad in ({"version": 2, "stats": saved["active"]["movement"]["stats"]},
                        {"version": 1, "stats": [1.0]*4}, {"version": 1, "stats": [-1.0]*9}, "x"):
                broken = json.loads(json.dumps(saved))
                broken["active"]["movement"] = bad
                path.write_text(json.dumps(broken))
                again = Learner(LearningStore(path))
                self.assertNotIn("movement", again.active)
                self.assertEqual(again.active["epochID"], saved["active"]["epochID"])
                again.attach(saved["active"]["compat"], CAL, .45, saved["active"]["decayWall"])
                self.assertIsNone(again.movement)
                again.close()

    def test_emit_parity_vector(self):
        out = os.environ.get("ZONE_MOVEMENT_PARITY_OUT")
        if not out:
            self.skipTest("parity output not requested")
        m = self.model
        result = {"beta_u": m.beta_u, "beta_v": m.beta_v, "mean_u": m.mean_u, "mean_v": m.mean_v,
                  "heldout": self.trained_run().feed(DATA["heldout"]),
                  "slouch": {k: self.trained_run().feed(v) for k, v in sorted(DATA["slouch"].items())}}
        Path(out).write_text(json.dumps(result))


class IndependentCounterexampleTests(unittest.TestCase):
    """Exact inputs/oracles of inputs/review/repro_movement.py (M1, N1, N2).
    Before this repair: M1 yellow 62 -> 91, N1 red 31 -> 32."""
    BE, SN, SC = .42, .07, .16

    @classmethod
    def lm(cls, d=0.0, p=0.0, z=0.0, noise=0.0):
        eyes = cls.BE + d + .25*p + noise
        nose, chin = eyes + cls.SN*(1-p), eyes + cls.SC*(1-.6*p)
        return tuple(.5 + (y-.5)*(1+z) for y in (eyes, nose, chin))

    @staticmethod
    def lcg(seed):
        s = seed
        while True:
            s = (s*1103515245 + 12345) % 2**31
            yield (s/2**31 - .5)*2

    @classmethod
    def train(cls, frames, cal):
        from zone.learning import Sample, compat
        lr = Learner(store=None)
        lr.attach(compat("cam", cal), cal, .45, 1.8e9)
        for i, (e, n, c) in enumerate(frames):
            dev = cal.deviation(Face(.5, .5, .2, .2, e, n, c))
            lr.observe(Sample(100 + i/3, 1.8e9 + i/3, 10, "2026-11-05", "eligible", 0 if dev < .45 else 1, True,
                              (e, n, c), dev))
        lr._refresh_movement(1e9)
        return lr

    @staticmethod
    def states(cal, frames, learner=None, yellow=None, red=None):
        s = Session(Settings(camera="cam", calibration=cal, yellow=yellow, red=red), learner=learner)
        s.start()
        return [s.tick([Face(.5, .5, .2, .2, *f)], 50 + i/3).state for i, f in enumerate(frames)]

    @classmethod
    def setUpClass(cls):
        cls.cal = Calibration(*cls.lm())
        rng = cls.lcg(5)
        blocks = []
        for i in range(20*60*3):
            relaxed = (i//180) % 2 == 1
            d, p = (.010, .05) if relaxed else (0.0, 0.0)
            blocks.append(cls.lm(d=d, p=p, noise=.0003*next(rng)))
        cls.slouch = cls.train(blocks, cls.cal)
        rng = cls.lcg(11)
        cls.nod = cls.train([cls.lm(p=.12*max(0, math.sin(2*math.pi*i/120))**2, z=.01*math.sin(i/90),
                                    noise=.0003*next(rng)) for i in range(3600)], cls.cal)

    def first(self, seq, state):
        return next((i for i, s in enumerate(seq) if s == state), None)

    def test_m1_habitual_green_slouch_does_not_delay_yellow(self):
        self.assertIsNotNone(self.slouch.movement)   # the contaminating fit still happens
        ramp = [self.lm(d=.03*min(1, i/120), p=.15*min(1, i/120)) for i in range(150)]
        base, cand = self.states(self.cal, ramp), self.states(self.cal, ramp, self.slouch)
        self.assertEqual(self.first(base, "Yellow"), 62)            # independent oracle
        self.assertEqual(self.first(cand, "Yellow"), 62)
        self.assertEqual(self.first(cand, "Red"), self.first(base, "Red"))
        # Gradual slouch+tilt at strict and custom levels: never a later warning frame.
        for y, r in ((.225, .425), (.15, .30), (.3, .6)):
            b, c = self.states(self.cal, ramp, None, y, r), self.states(self.cal, ramp, self.slouch, y, r)
            for st in ("Yellow", "Red"):
                self.assertEqual(self.first(c, st), self.first(b, st), (y, r, st))

    def test_n1_red_entry_frame_unchanged(self):
        hold = [self.lm(d=.012, p=.06)]*30
        for jump in [x/100 for x in range(86, 130)]:
            dd = next(x/1e4 for x in range(1, 3000)
                      if self.cal.deviation(Face(.5, .5, .2, .2, *self.lm(d=x/1e4))) >= jump)
            fr = hold + [self.lm(d=dd)]*3
            b, c = self.states(self.cal, fr), self.states(self.cal, fr, self.slouch)
            self.assertEqual(self.first(c, "Red"), self.first(b, "Red"), jump)
            self.assertEqual(c, b, jump)

    def test_red_step_after_correction_and_persistent_off_height(self):
        nod_in = [self.lm()]*6 + [self.lm(p=.16)]*2
        frames = nod_in + [self.lm(d=.06)]*12 + [self.lm(d=.01)]*600
        b, c = self.states(self.cal, frames), self.states(self.cal, frames, self.nod)
        self.assertEqual(self.first(c, "Red"), self.first(b, "Red"))
        self.assertEqual(b[8:], c[8:])     # after the brief window everything is the uncorrected path

    @staticmethod
    def results(cal, frames, learner=None):
        s = Session(Settings(camera="cam", calibration=cal), learner=learner)
        s.start()
        return [s.tick([Face(.5, .5, .2, .2, *f)], 50 + i/3) for i, f in enumerate(frames)]

    def test_heldout_brief_nod_estimate_benefit(self):
        # Held out from the 40 s nod training: 1 s nods at unchanged true height
        # (true deviation 0). Benefit = less apparent deviation in the live
        # estimate; warning state is identical. Mirrored in MovementLearningChecks.swift.
        self.assertIsNotNone(self.nod.movement)
        brief = ([self.lm()]*6 + [self.lm(p=.12)]*3 + [self.lm()]*6)*20
        b, c = self.results(self.cal, brief), self.results(self.cal, brief, self.nod)
        self.assertEqual([r.state for r in c], [r.state for r in b])
        err_b, err_c = sum(r.deviation for r in b), sum(r.deviation for r in c)
        self.assertGreater(err_b, 5)
        self.assertLess(err_c, .75*err_b, (err_b, err_c))
        for rb, rc in zip(b, c):
            self.assertLessEqual(rc.deviation, rb.deviation)
            self.assertGreaterEqual(rc.score, rb.score)
        # A held nod reverts to the uncorrected estimate after ≤ 1.5 s.
        held = [self.lm()]*6 + [self.lm(p=.12)]*30
        hb, hc = self.results(self.cal, held), self.results(self.cal, held, self.nod)
        self.assertEqual([r.deviation for r in hb[6+5:]], [r.deviation for r in hc[6+5:]])
        # The habitual-slouch model lifts a gradual slouch's estimate only in the
        # 1.5 s after it leaves the quiet band (half of yellow), never afterwards.
        ramp = [self.lm(d=.03*min(1, i/120), p=.15*min(1, i/120)) for i in range(150)]
        rb, rc = self.results(self.cal, ramp), self.results(self.cal, ramp, self.slouch)
        quiet = max(i for i, f in enumerate(ramp) if self.cal.deviation(Face(.5, .5, .2, .2, *f)) < .225)
        self.assertEqual([r.deviation for r in rc[quiet+5:]], [r.deviation for r in rb[quiet+5:]])
        self.assertLess(quiet+5, 62)

    def test_n2_bound_scales_with_yellow(self):
        capped = MovementCorrection(self.cal, 1.5, 1.0, 0.0, 0.0, 1.0, 1.0)
        for y, r in ((.45, .85), (.225, .425), (.15, .30)):
            for k in range(1, 4000):
                d = k*1e-5
                f = Face(.5, .5, .2, .2, *self.lm(d=d, p=5*d))
                raw = self.cal.deviation(f)
                self.assertLessEqual(capped.correction(raw, f, y, r), .2*y + 1e-12)
                self.assertGreaterEqual(capped.correction(raw, f, y, r), 0)


if __name__ == "__main__":
    unittest.main()

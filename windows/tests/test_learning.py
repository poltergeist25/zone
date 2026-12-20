"""Synthetic-only passive-learning checks. Temporary directories; no camera or real profile."""

import json
import math
import random
import tempfile
import time
import unittest
from collections import namedtuple
from pathlib import Path

from zone import learning as L
from zone.core import Calibration, Face, Session, Settings

FIXTURE = Path(__file__).resolve().parents[2]/"tests"/"passive-learning-traces.json"
CAL = Calibration(.40, .50, .62)
A, B = "a"*64, "b"*64


def sample(mono, category="eligible", band=0, fresh=True, wall=None):
    return L.Sample(mono, wall if wall is not None else 1.8e9 + mono, 10, "2027-01-01", category, band, fresh,
                    (.40, .50, .62) if category == "eligible" else None, .05 if category == "eligible" else None)


def replay(fixture):
    c = fixture["calibration"]
    learner = L.Learner(None)
    learner.attach(fixture["compat"], Calibration(*c), fixture["yellow"], fixture["attachWall"])
    for op in fixture["ops"]:
        if op["op"] == "interrupt":
            learner.interrupt()
        elif op["op"] == "end":
            learner.end_session()
        else:
            learner.observe(L.Sample(op["mono"], op["wall"], op["hour"], op["day"], op["category"], op["band"],
                                     op["fresh"], tuple(op["landmarks"]) if op["landmarks"] else None,
                                     op["deviation"]))
    return learner


class CoreTests(unittest.TestCase):
    def test_shared_fixture_parity(self):
        fixture = json.loads(FIXTURE.read_text())
        record = replay(fixture).active
        for key, value in fixture["expected"].items():
            if isinstance(value, list):
                self.assertTrue(all(math.isclose(a, b, rel_tol=1e-9, abs_tol=1e-9) for a, b in zip(value, record[key])), key)
            elif isinstance(value, str):
                self.assertEqual(value, record[key])
            else:
                self.assertTrue(math.isclose(value, record[key], rel_tol=1e-9, abs_tol=1e-9), key)
        # Observed accounting keeps loss/unknown distinct from eligible training time.
        observed = dict(zip(L.CATEGORIES, record["observed"]))
        self.assertGreater(observed["unknown"], 14)
        self.assertGreater(observed["ambiguous"], 8)
        self.assertLess(sum(record["hourEligible"]), observed["eligible"] + 1e-6)
        self.assertLessEqual(len(L.LearningStore.encode({"schema": 1, "active": record, "previous": record})), L.MAX_BYTES)

    def test_epochs_reset_undo_camera_and_expiry(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = L.LearningStore(Path(tmp)/"learning.json")
            lr = L.Learner(store)
            lr.attach(A, CAL, .45, 1.8e9)
            for i in range(60):
                lr.observe(sample(i/3))
            first = dict(lr.active)
            self.assertGreater(first["trustedSeconds"], 0)
            lr.begin_new_epoch(A, CAL, .45, 1.8e9 + 30)          # identical values, new UUID, cold
            self.assertNotEqual(lr.active["epochID"], first["epochID"])
            self.assertEqual(lr.active["trustedSeconds"], 0)
            lr.attach(A, CAL, .45, 1.8e9 + 40)
            self.assertEqual(lr.active["trustedSeconds"], 0)   # superseded epoch never revived by restart
            lr.undo_reset(A, CAL, .45, 1.8e9 + 50)
            self.assertEqual(lr.active["epochID"], first["epochID"])
            lr.attach(B, CAL, .45, 1.8e9 + 60)
            self.assertNotEqual(lr.active["epochID"], first["epochID"])
            lr.attach(A, CAL, .45, 1.8e9 + 70)
            self.assertEqual(lr.active["epochID"], first["epochID"])
            lr.attach(A, CAL, .45, 1.8e9 + 61*86400)
            self.assertNotEqual(lr.active["epochID"], first["epochID"])
            lr.end_session()
            store.drain()
            self.assertEqual(L.Learner(L.LearningStore(store.path)).active["epochID"], lr.active["epochID"])

    def test_gaps_clock_multiface_and_recovery(self):
        lr = L.Learner(None)
        lr.attach(A, CAL, .45, 1.8e9)
        for i in range(60):
            lr.observe(sample(i/3, fresh=False))
        for i in range(30):
            lr.observe(sample(20 + i/3, "ambiguous"))
        lr.observe(sample(60))
        lr.observe(sample(70))
        r = lr.active
        self.assertEqual(r["trustedSeconds"], 0)
        self.assertGreaterEqual(r["observed"][6], 10)
        lr.observe(sample(65))                                # monotonic violation rejected
        self.assertTrue(all(v >= 0 for v in lr.active["observed"]))
        for i in range(30):
            lr.observe(sample(80 + i/3))
        self.assertGreater(lr.active["trustedSeconds"], 0)

    def test_checkpoints_do_not_change_aggregates(self):
        with tempfile.TemporaryDirectory() as tmp:
            runs = []
            for store in (None, L.LearningStore(Path(tmp)/"learning.json")):
                lr = L.Learner(store)
                lr.attach(A, CAL, .45, 1.8e9)
                for i in range(900):
                    lr.observe(sample(i/3))
                lr.end_session()
                runs.append(lr.active)
            self.assertTrue(math.isclose(runs[0]["trustedSeconds"], runs[1]["trustedSeconds"], rel_tol=1e-12))
            self.assertEqual(runs[0]["observed"], runs[1]["observed"])
            self.assertLessEqual(runs[1] and store.writes, 900*(1/3)/L.CHECKPOINT_INTERVAL + 3)

    def test_stale_write_and_corruption(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = L.LearningStore(Path(tmp)/"learning.json")
            old = {"schema": 1, "active": L.fresh(A, 1), "previous": None}
            new = {"schema": 1, "active": L.fresh(B, 2), "previous": None}
            store.save(old)
            store.save(new, synchronously=True)
            store.drain()
            store._write(0, L.LearningStore.encode(old))       # late old-sequence write is dropped
            self.assertEqual(store.load()["active"]["compat"], B)
            for junk in (b"{nope", b"[1,2]", b'{"schema":1,"active":{"schema":1}}'):
                store.path.write_bytes(junk)
                self.assertIsNone(store.load()["active"])
            self.assertEqual(len(list(Path(tmp).glob("*unreadable*"))), 1)

    def test_minimum_evidence(self):
        lr = L.Learner(None)
        lr.attach(A, CAL, .45, 1.8e9)
        for i in range(3*3600*5):
            lr.observe(sample(i/3))
        self.assertIsNone(lr.candidate_reliability(1.8e9 + 5*3600))
        self.assertEqual(lr.insight()[0], "insufficient")


Latent = namedtuple("Latent", "eyes nose chin")


def latent_face(h, depth, rng, sigma):
    ys = [CAL.eyes + h, CAL.nose + h, CAL.chin + h]
    ys = [.5 + (y - .5)/depth for y in ys]
    return Latent(*(y + rng.gauss(0, s) for y, s in zip(ys, sigma)))


def deviation(face, reliability):
    k = L.candidate_depth_scale(CAL, face, reliability)
    nose, eyes = .5 + (face.nose - .5)*k, .5 + (face.eyes - .5)*k
    position = (nose - CAL.line)/(nose - eyes)
    neutral = (CAL.nose - CAL.line)/(CAL.nose - CAL.eyes)
    return max(0, .45*(position - neutral)/-neutral if position < 0 else .45 + position*.40)


def engine(trace, reliability, red=.85, delay=2.0):
    """The Mac/Windows red-delay rule: worsening-only filter, instant clear."""
    score = out = None
    alert = False
    alerts, clears = [], []
    for t, face in trace:
        raw = deviation(face, reliability)
        alpha = 1 - math.exp(-(1/3)/.2)
        score = raw if score is None or raw < score else score + alpha*(raw - score)
        if raw < red:
            if alert:
                clears.append(t)
            out, alert = None, False
        elif not alert:
            if score >= red:
                out = t if out is None else out
                if t - out >= delay:
                    alert = True
                    alerts.append(t)
            else:
                out = None
    return alerts, clears


def evaluate(sigma, seeds=3, train_days=6):
    """Known latent motion: lean-only upright, sustained sub-red yellow, and true red slouches."""
    totals = {"base": [0, 0, 0, []], "cand": [0, 0, 0, []]}
    learned = None
    for seed in range(seeds):
        lr = L.Learner(None)
        lr.attach(A, CAL, .45, 1e9)
        rng, t = random.Random(seed + 999), 0.0
        for day in range(train_days):                       # training stream is separate from test scenes
            for i in range(3*3600):
                t += 1/3
                f = latent_face(0, 1 + .02*math.sin(2*math.pi*t/300), rng, sigma)
                lr.observe(L.Sample(t, 1e9 + t, 10, "d%d" % day, "eligible", 0, True, tuple(f), deviation(f, None)))
            lr.end_session()
            t += 3600
        learned = lr.candidate_reliability(1e9 + t - 3600)
        for kind in ("upright", "near", "slouch"):
            rng = random.Random(seed)
            trace = []
            for i in range(3*600):
                s = i/3
                depth = 1 + .08*math.sin(2*math.pi*s/45) + .04*math.sin(2*math.pi*s/13)
                h = .12 if kind == "near" else (.15 if kind == "slouch" and 20 <= s % 60 < 40 else 0)
                trace.append((s, latent_face(h, depth, rng, sigma)))
            for name, reliability in (("base", None), ("cand", learned)):
                alerts, _ = engine(trace, reliability)
                if kind != "slouch":
                    totals[name][0] += len(alerts)
                else:
                    for start in range(20, 600, 60):
                        hits = [a - start for a in alerts if start <= a < start + 20]
                        totals[name][1] += bool(hits)
                        totals[name][2] += 1
                        if hits:
                            totals[name][3].append(hits[0])
    return {name: {"false_alerts": v[0], "slouch_detected": v[1], "slouch_episodes": v[2],
                   "max_latency_s": max(v[3]) if v[3] else None} for name, v in totals.items()}, learned


class CandidateGateTests(unittest.TestCase):
    def test_candidate_does_not_qualify_on_controlled_fixtures(self):
        result, learned = evaluate((.002, .002, .008), seeds=2)
        base, cand = result["base"], result["cand"]
        self.assertIsNotNone(learned)
        self.assertEqual(base["slouch_detected"], base["slouch_episodes"])
        self.assertEqual(cand["slouch_detected"], base["slouch_detected"])
        self.assertLessEqual(cand["max_latency_s"], base["max_latency_s"] + 1e-9)
        improved = cand["false_alerts"] < base["false_alerts"]
        # The gate requires demonstrated improvement; without it the candidate stays off.
        self.assertEqual(L.CANDIDATE_QUALIFIED, improved)

    def test_session_hook_executes_without_changing_decisions(self):
        def faces(t, h):
            return [Face(.5, .5, .2, .3, .40 + h, .50 + h, .62 + h)]
        with tempfile.TemporaryDirectory() as tmp:
            settings = Settings(camera="synthetic", calibration=CAL)
            plain = Session(settings)
            learner = L.Learner(L.LearningStore(Path(tmp)/"learning.json"))
            learning = Session(Settings(camera="synthetic", calibration=CAL), learner=learner)
            plain.start()
            learning.start()
            self.assertIsNotNone(learner.active)
            outputs = [[], []]
            for i in range(3*120):
                t = 100 + i/3
                h = .15 if 40 <= t - 100 < 60 else 0
                frame = [] if 80 <= t - 100 < 82 else faces(t, h)
                if 90 <= t - 100 < 92:
                    frame = frame + [Face(.2, .5, .2, .3, .40, .50, .62)]
                for n, session in enumerate((plain, learning)):
                    r = session.tick(frame, t)
                    outputs[n].append((r.state, r.score, r.alert))
            self.assertEqual(outputs[0], outputs[1])
            self.assertGreater(learner.samples_observed, 300)
            self.assertGreater(learner.active["observed"][0], 60)
            self.assertGreater(learner.active["alerts"], .99)  # decayed counter
            learning.stop()
            learner.store.drain()
            self.assertTrue((Path(tmp)/"learning.json").exists())

    def test_close_quiesces_in_flight_and_latest_async_writes(self):
        """Windows CI race: a profile directory was deleted while the worker was mid-write.
        A gate holds the worker inside _write so the in-flight state is deterministic."""
        import shutil
        import threading
        root = Path(tempfile.mkdtemp())
        store = L.LearningStore(root/"learning.json")
        entered, release = threading.Event(), threading.Event()
        original = store._write
        def gated(sequence, data):
            entered.set()
            release.wait()
            original(sequence, data)
        store._write = gated
        snapshots = [{"schema": L.SCHEMA, "active": None, "previous": None, "n": i} for i in range(3)]
        store.save(snapshots[0])
        self.assertTrue(entered.wait(10))           # worker is now inside an in-flight write
        for snapshot in snapshots[1:]:
            store.save(snapshot)                     # queued behind it; the last one is the latest
        closer = threading.Thread(target=store.close)
        closer.start()
        closer.join(0.2)
        self.assertTrue(closer.is_alive(), "close() must wait for the in-flight write")
        release.set()
        closer.join(10)
        self.assertFalse(closer.is_alive())
        self.assertIsNone(store._thread)
        self.assertEqual(json.loads((root/"learning.json").read_bytes())["n"], 2)
        self.assertEqual(sorted(p.name for p in root.iterdir()), ["learning.json"])   # no temp left
        store.save(snapshots[0])                     # after close: synchronous, no new worker
        self.assertIsNone(store._thread)
        self.assertEqual(json.loads((root/"learning.json").read_bytes())["n"], 0)
        shutil.rmtree(root)                          # the deletion that failed on Windows CI

    def test_session_close_is_the_profile_lifetime_boundary(self):
        import shutil
        import threading
        root = Path(tempfile.mkdtemp())
        store = L.LearningStore(root/"learning.json")
        entered, release = threading.Event(), threading.Event()
        original = store._write
        def gated(sequence, data):
            entered.set()
            release.wait()
            original(sequence, data)
        store._write = gated
        session = Session(Settings(camera="synthetic", calibration=CAL), learner=L.Learner(store))
        session.start()                              # attach -> forced async checkpoint
        self.assertTrue(entered.wait(10))
        closer = threading.Thread(target=session.close)
        closer.start()
        closer.join(0.2)
        self.assertTrue(closer.is_alive(), "Session.close() must wait for the in-flight write")
        release.set()
        closer.join(10)
        self.assertFalse(closer.is_alive())
        self.assertIsNone(store._thread)
        self.assertEqual(sorted(p.name for p in root.iterdir()), ["learning.json"])
        self.assertEqual(L.LearningStore(root/"learning.json").load()["active"]["epochID"], session.learner.active["epochID"])
        shutil.rmtree(root)

    def test_learning_overhead_is_small_arithmetic(self):
        lr = L.Learner(None)
        lr.attach(A, CAL, .45, 1.8e9)
        samples = [sample(i/3) for i in range(30000)]
        start = time.perf_counter()
        for s in samples:
            lr.observe(s)
        per_sample = (time.perf_counter() - start)/len(samples)
        # A synthetic per-call bound, not live CPU proof (3 Hz → 3 calls/s).
        self.assertLess(per_sample, 2e-4)
        print("python observe per sample: %.2f us" % (per_sample*1e6))


if __name__ == "__main__":
    unittest.main()

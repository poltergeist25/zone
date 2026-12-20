"""Automatic Progress reminder-pattern summary: gating, hiding, 51-locale text, live language.
Synthetic aggregates only; renders to ZONE_RENDER_DIR when set (offscreen Qt)."""
import json
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")  # same headless Qt platform as test_ui.py, on every OS
import unittest
from pathlib import Path

from zone import learning as L
from zone.local_zone import FixedZoneClock

LOCALES = Path(__file__).resolve().parents[1]/"zone"/"locales"
KEYS = ("More reminders around {hour}.", "{tracked} tracked · {untracked} of camera time untracked")


def record(sessions=6.0, days=4.0, eligible=None, alerts=None, untracked=600.0):
    eligible = eligible if eligible is not None else [0.0]*9 + [3600.0]*6 + [0.0]*9
    alerts = alerts if alerts is not None else [0.0]*24
    return {"qualifiedSessions": sessions, "qualifiedDays": days, "hourEligible": eligible, "hourAlerts": alerts,
            "observed": [sum(eligible), untracked, 0, 0, 0, 0, 0]}


def pattern(r):
    learner = L.Learner.__new__(L.Learner)
    learner.file = {"active": r}
    learner.zone = FixedZoneClock("America/New_York")   # legacy records are New York hours
    return L.Learner.progress_pattern(learner)


def peaked():
    alerts = [0.0]*24
    alerts[9:15] = [1, 1, 1, 6, 1, 1]
    return record(alerts=alerts)


class PatternGating(unittest.TestCase):
    def test_shows_clear_hour(self):
        hour, tracked, untracked = pattern(peaked())
        self.assertEqual((hour, tracked), (12, 6*3600.0))
        self.assertAlmostEqual(untracked, 600/(6*3600 + 600))

    def test_hidden_without_evidence_or_difference(self):
        self.assertIsNone(pattern(record()))                   # no alerts
        self.assertIsNone(pattern(dict(peaked(), qualifiedSessions=4.9)))                    # < 5 sessions
        self.assertIsNone(pattern(dict(peaked(), qualifiedDays=2.9)))                        # < 3 days
        flat = [0.0]*24; flat[9:15] = [2]*6
        self.assertIsNone(pattern(record(alerts=flat)))                                      # equal rates
        small = [0.0]*24; small[9:15] = [1, 1, 1, 1.4, 1, 1]
        self.assertIsNone(pattern(record(alerts=small)))                                     # gap below 0.5/h
        short = [0.0]*9 + [3600.0]*5 + [1800.0] + [0.0]*9; a = [0.0]*24; a[14] = 5
        self.assertIsNone(pattern(record(eligible=short, alerts=a)))                         # peak hour < 1 eligible hour
        only = [0.0]*24; only[12] = 7200.0; a = [0.0]*24; a[12] = 4
        self.assertIsNone(pattern(record(eligible=only, alerts=a)))                          # no comparison hours

    def test_untracked_counts_against_denominator(self):
        _, tracked, untracked = pattern(dict(peaked(), observed=[6*3600.0, 0, 3600.0, 0, 1800.0, 0, 1800.0]))
        self.assertEqual(tracked, 6*3600.0)
        self.assertAlmostEqual(untracked, 7200/(6*3600 + 7200))

    def test_candidate_still_disabled(self):
        core = (Path(__file__).resolve().parents[1]/"zone"/"core.py").read_text()
        self.assertNotIn("candidate_qualified = True", core)


class PatternCatalogs(unittest.TestCase):
    def test_all_51_locales_translate_with_placeholders(self):
        registry = json.loads((LOCALES/"languages.json").read_text())
        tags = [p.stem for p in LOCALES.glob("*.json") if p.stem != "languages"]
        self.assertEqual(len(tags), 51, registry if not tags else tags)
        self.assertEqual(set(tags), set(registry["approved"]))
        for tag in tags:
            messages = json.loads((LOCALES/f"{tag}.json").read_text(encoding="utf-8"))["messages"]
            for key in KEYS:
                text = messages[key]["text"]
                for token in ("{hour}",) if "hour" in key else ("{tracked}", "{untracked}"):
                    self.assertIn(token, text, (tag, key))
                if tag != "en":
                    self.assertNotEqual(text, key, (tag, key))


try:
    import PySide6  # noqa: F401
    HAS_QT = True
except ImportError:
    HAS_QT = False


@unittest.skipUnless(HAS_QT, "needs PySide6")
class PatternWidget(unittest.TestCase):
    def test_hidden_then_shown_and_live_language(self):
        from PySide6.QtWidgets import QApplication
        from zone import i18n
        from zone.progress import ProgressStore
        from zone.progress_view import ProgressPage
        import tempfile
        app = QApplication.instance() or QApplication([])

        class Fake:
            value = None
            def progress_pattern(self):
                return self.value
        fake = Fake()
        with tempfile.TemporaryDirectory() as d:
            page = ProgressPage(ProgressStore(Path(d)/"daily-progress.json", zone=FixedZoneClock("America/New_York")), fake)
            page.resize(960, 575); page.show(); app.processEvents()
            self.assertFalse(page.pattern.isVisible())
            fake.value = pattern(peaked()); page.refresh(); app.processEvents()
            self.assertTrue(page.pattern.isVisible())
            self.assertEqual(page.pattern.text(), "More reminders around 12 PM.  6h tracked · 3% of camera time untracked")
            out = os.environ.get("ZONE_RENDER_DIR")
            shots = []
            for tag, width in (("en", 960), ("en", 520), ("de", 520), ("ar", 960), ("he", 520), ("ja", 960)):
                i18n.configure_language(tag)
                page.resize(width, 575); page.refresh(); app.processEvents()
                text = page.pattern.text()
                self.assertNotIn("More reminders", text) if tag != "en" else None
                self.assertNotIn("{", text)
                if out:
                    path = Path(out)/f"progress-pattern-{tag}-{width}.png"
                    page.grab().save(str(path)); shots.append(path.name)
            fake.value = None; page.refresh()
            self.assertFalse(page.pattern.isVisible())
            if out:
                (Path(out)/"windows-renders.json").write_text(json.dumps(shots))
            i18n.configure_language("en")


if __name__ == "__main__":
    unittest.main()

"""Behavior tests use real Qt widgets but no camera, tray or desktop overlays."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from pathlib import Path
import tempfile
import unittest
from PySide6.QtWidgets import QApplication
from zone.core import Store, Result, Calibration
from zone.ui import MainWindow


class UIControlsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        from zone import i18n
        from PySide6.QtCore import Qt, QLocale
        self.original_catalog = i18n._startup_catalog
        self.original_locale = QLocale()
        self.original_direction = self.app.layoutDirection()
        i18n.configure_language("en")
        QLocale.setDefault(QLocale("en"))
        self.app.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        self.tmp = tempfile.TemporaryDirectory()
        self.window = MainWindow(Store(Path(self.tmp.name)/"settings.json"), "unused.task", preview=True)

    def tearDown(self):
        from zone import i18n
        from PySide6.QtCore import QLocale
        self.window.save_timer.stop()
        self.window.timer.stop()
        self.window.card.hide()
        self.window.hide()
        # The profile directory's lifetime ends here: quiesce learning writes before deleting it.
        self.window.session.close()
        self.window.deleteLater()
        self.app.processEvents()
        self.tmp.cleanup()
        i18n._startup_catalog = self.original_catalog
        i18n.current_catalog.cache_clear()
        QLocale.setDefault(self.original_locale)
        self.app.setLayoutDirection(self.original_direction)

    def test_real_navigation_and_settings(self):
        w = self.window
        w.nav_buttons[2].click()
        self.assertEqual(w.pages.currentIndex(), 2)
        w.sliders["forgiveness"].setValue(50)
        self.assertEqual(w.session.settings.forgiveness, 1)
        w.sliders["forgiveness"].setValue(100)
        self.assertEqual(w.session.settings.forgiveness, 2)
        w.sliders["strength"].setValue(0)
        self.assertEqual(w.session.settings.strength, 0)
        w.sliders["delay"].setValue(35)
        self.assertEqual(w.session.settings.delay, 3.5)
        w.commit_settings()
        self.assertEqual(w.store.load().delay, 3.5)

    def test_language_picker_keyboard_applies_immediately_without_tracking_changes(self):
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        from zone.i18n import current_catalog
        w = self.window
        catalog = current_catalog()
        w.navigate(2)
        w.show()
        self.app.processEvents()
        original_result = w.session.result
        original_progress = w.progress_store.day()
        self.assertEqual(w.language_choice.currentData(), "system")
        self.assertEqual(w.language_choice.accessibleName(), "Language")
        w.language_choice.setFocus()
        QTest.keyClick(w.language_choice, Qt.Key.Key_Down)
        self.assertEqual(w.store.load().language, "en")
        self.assertFalse(hasattr(w, "language_notice"))
        self.assertEqual(current_catalog().language, "en")
        self.assertIs(w.session.result, original_result)
        self.assertEqual(w.progress_store.day(), original_progress)
        self.assertIsNone(w.worker)
        w.language_choice.setCurrentIndex(0)
        self.assertEqual(w.store.load().language, "system")

    def test_language_save_failure_reverts_picker_and_preserves_notice(self):
        from unittest.mock import patch
        from zone.i18n import current_catalog
        w = self.window
        original_catalog = current_catalog()
        with patch.object(w.store, "save", side_effect=OSError("synthetic disk full")):
            w.language_choice.setCurrentIndex(w.language_choice.findData("ar"))
        self.assertEqual(w.session.settings.language, "system")
        self.assertEqual(w.language_choice.currentData(), "system")
        self.assertIn("synthetic disk full", w.notice.text())
        self.assertIs(current_catalog(), original_catalog)
        self.assertFalse(hasattr(w, "language_notice"))

    def test_rtl_native_layout_long_settings_and_ltr_time_graph(self):
        import json
        from unittest.mock import patch
        from PySide6.QtCore import Qt
        from PySide6.QtWidgets import QScrollArea
        from zone.i18n import Catalog
        from test_language_settings import fixture_catalog
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "en.json").write_text(json.dumps(fixture_catalog("en")))
            (root / "languages.json").write_text(json.dumps({"approved": ["en", "ar", "he", "ur", "fa"]}))
            for tag in ("ar", "he", "ur", "fa"):
                fixture = fixture_catalog(tag)
                for key in ("Language", "System default", "Forgiveness", "Restart Zone to apply the language."):
                    fixture["messages"][key]["text"] = key * 5
                (root / (tag + ".json")).write_text(json.dumps(fixture))
                catalog = Catalog(tag, root)
                with patch("zone.i18n.current_catalog", return_value=catalog), patch("zone.ui.current_catalog", return_value=catalog):
                    other = MainWindow(Store(root / "settings.json"), "unused", preview=True)
                    try:
                        other.navigate(2)
                        other.show()
                        self.app.processEvents()
                        self.assertEqual(other.layoutDirection(), Qt.LayoutDirection.RightToLeft)
                        self.assertEqual(other.card.layoutDirection(), Qt.LayoutDirection.RightToLeft)
                        self.assertEqual(other.chart.layoutDirection(), Qt.LayoutDirection.LeftToRight)
                        self.assertIsInstance(other.pages.widget(2), QScrollArea)
                        self.assertFalse(hasattr(other, "language_notice"))
                        expected_choices = ["system", "en", "es", "fr", "de", "pt-BR", "ja", "ko", "zh-Hans", "ar", "he",
                                            "it", "zh-Hant", "pl", "id", "tr", "ru", "nl", "vi", "hi", "sv", "uk", "cs", "th", "ro", "fi", "da", "nb", "hu", "el", "pt-PT", "bg", "sk", "hr", "lt", "sr-Latn", "sr-Cyrl", "sl", "et", "ms", "lv", "fil",
                                            "bn", "ur", "ta", "te", "fa", "mr", "gu", "kn", "ml", "pa-Guru"]
                        self.assertEqual(other.language_choice.count(), 52)
                        self.assertEqual([other.language_choice.itemData(i) for i in range(52)], expected_choices)
                        self.assertFalse(other.grab().isNull())
                    finally:
                        other.timer.stop()
                        other.visible_timer.stop()
                        other.save_timer.stop()
                        other.card.hide()
                        other.card.deleteLater()
                        other.hide()
                        other.deleteLater()
                        self.app.processEvents()

    def test_all_languages_update_existing_active_ui_without_restarting_or_mutating_session(self):
        from copy import deepcopy
        from unittest.mock import Mock, patch
        from PySide6.QtCore import Qt
        from PySide6.QtWidgets import QLabel
        from zone.i18n import current_catalog, t, number, LANGUAGE_CHOICES
        w = self.window
        w.session.settings.camera = "fixture-camera"
        w.session.settings.calibration = Calibration(.3, .4, .6)
        w.session.settings.remember_camera()
        w.session.enabled = True
        w.session.result = Result("Yellow", score=82, deviation=.54, severity=1.3)
        w.chart.add(w.session.result, 10)
        worker = w.worker = Mock()
        w.navigate(2)
        w.progress_page.move_week(-1)
        original = (w.session, w.session.result, w.session.settings.calibration, w.chart,
                    tuple(w.chart.points), w.progress_page, w.progress_page.offset, w.progress_page.selected)
        original_settings = deepcopy(w.session.settings)
        w.set_notice("Choose a camera.")
        w.show()
        self.app.processEvents()
        for language, _ in LANGUAGE_CHOICES:
            with self.subTest(language=language), patch.object(w, "start_camera") as start, patch.object(w, "stop_camera") as stop:
                w.language_choice.setCurrentIndex(w.language_choice.findData(language))
                self.app.processEvents()
                self.assertEqual(current_catalog().language, language)
                self.assertEqual(w.nav_buttons[0].text(), t("Posture"))
                self.assertEqual(w.red_enabled.text(), t("On"))
                self.assertEqual(w.language_choice.itemText(0), t("System default"))
                self.assertEqual(w.status.text(), t("Yellow"))
                self.assertEqual(w.score.text(), number(82))
                self.assertEqual(w.notice.text(), t("Choose a camera."))
                self.assertEqual(w.meter.boundaries[0].text(), t("Yellow starts here"))
                self.assertEqual(w.chart.accessibleName(), t("Live score over the last five minutes"))
                self.assertIn(t("Come back to your zone."), [label.text() for label in w.card.findChildren(QLabel)])
                self.assertIn(t("Daily score"), [label.text() for label in w.progress_page.findChildren(QLabel)])
                self.assertEqual(w.layoutDirection(), Qt.LayoutDirection.RightToLeft if language in ("ar", "he", "ur", "fa") else Qt.LayoutDirection.LeftToRight)
                self.assertEqual(w.card.layoutDirection(), w.layoutDirection())
                self.assertEqual(w.chart.layoutDirection(), Qt.LayoutDirection.LeftToRight)
                self.assertEqual(w.progress_page.days_host.layoutDirection(), Qt.LayoutDirection.LeftToRight)
                self.assertEqual(w.pages.currentIndex(), 2)
                self.assertEqual(original, (w.session, w.session.result, w.session.settings.calibration, w.chart,
                    tuple(w.chart.points), w.progress_page, w.progress_page.offset, w.progress_page.selected))
                original_settings.language = language
                self.assertEqual(w.session.settings, original_settings)
                self.assertTrue(w.session.enabled)
                self.assertIs(w.worker, worker)
                start.assert_not_called()
                stop.assert_not_called()
        worker.requestInterruption.assert_not_called()
        w.worker = None

    def test_language_switch_preserves_calibration_capture_and_pending_control_values(self):
        from zone.i18n import current_catalog
        w = self.window
        w.session.start()
        w.session.calibrate()
        w.sliders["delay"].setValue(35)
        self.assertTrue(w.save_timer.isActive())
        session = w.session
        thresholds = (session.settings.yellow_threshold, session.settings.red_threshold)
        for language in ["fr", "uk", "cs", "th", "ro", "fi", "da", "nb", "hu", "el", "pt-PT", "bg", "sk", "hr", "lt", "sr-Latn", "sr-Cyrl", "sl", "et", "ms", "lv", "fil",
                         "bn", "ur", "ta", "te", "fa", "mr", "gu", "kn", "ml", "pa-Guru"]:
            with self.subTest(language=language):
                w.language_choice.setCurrentIndex(w.language_choice.findData(language))
                self.assertEqual(current_catalog().language, language)
                self.assertIs(w.session, session)
                self.assertTrue(w.session.calibrating)
                self.assertEqual((session.settings.yellow_threshold, session.settings.red_threshold), thresholds)
                self.assertEqual(w.sliders["delay"].value(), 35)
                self.assertEqual(w.session.settings.delay, 3.5)
                self.assertEqual(w.store.load().delay, 3.5)

    def test_return_to_system_default_updates_direction_dates_and_future_messages(self):
        from unittest.mock import patch
        from PySide6.QtCore import Qt
        from PySide6.QtWidgets import QLabel
        from zone.i18n import current_catalog, t
        w = self.window
        w.progress_store.set_error("Could not save daily progress: {error}", error="synthetic detail")
        w.language_choice.setCurrentIndex(w.language_choice.findData("ar"))
        self.assertEqual(current_catalog().language, "ar")
        self.assertEqual(w.layoutDirection(), Qt.LayoutDirection.RightToLeft)
        with patch("zone.i18n._system_language", return_value="de-DE"):
            w.language_choice.setCurrentIndex(0)
        self.assertEqual(current_catalog().language, "de")
        self.assertEqual(w.layoutDirection(), Qt.LayoutDirection.LeftToRight)
        self.assertIn(t("Progress"), [label.text() for label in w.progress_page.findChildren(QLabel)])
        self.assertEqual(w.progress_page.date_label.text(), t("Today"))
        self.assertEqual(w.progress_page.error.text(), t("Could not save daily progress: {error}", error="synthetic detail"))
        w.system_interrupted("Sleep")
        self.assertEqual(w.notice.text(), t("{reason}. Camera off; turn Camera on when you’re ready.", reason=t("Sleep")))

    def test_progress_navigation_daily_score_and_week_selection(self):
        w = self.window
        now = w.progress_store.now()
        for i in range(10):
            w.progress_store.record("Green", now-10+i)
        w.nav_buttons[1].click()
        self.assertEqual(w.pages.currentIndex(), 1)
        self.assertEqual(w.progress_page.score.text(), "100 / 100")
        w.progress_page.move_week(-1)
        self.assertEqual(w.progress_page.score.text(), "— / 100")
        w.progress_page.today.click()
        self.assertEqual(w.progress_page.score.text(), "100 / 100")

    def test_dragged_levels_persist_and_forgiveness_middle_restores_defaults(self):
        w = self.window
        w.session.settings.camera = "device-one"
        w.session.settings.calibration = Calibration(.3, .4, .6)
        w.boundary_changed(1.2, True)
        w.boundary_changed(.6, False)
        w.commit_settings()
        restored = w.store.load()
        self.assertAlmostEqual(restored.yellow_threshold, .6)
        self.assertAlmostEqual(restored.red_threshold, 1.2)
        w.sliders["forgiveness"].setValue(50)
        self.assertAlmostEqual(w.session.settings.yellow_threshold, .45)
        self.assertAlmostEqual(w.session.settings.red_threshold, .85)

    def test_sleep_clears_alert_and_no_unlock_auto_restart(self):
        w = self.window
        w.session.start()
        w.session.result = Result("Red", score=20, alert=True, severity=2)
        w.update_result()
        w.system_interrupted("Sleep")
        self.assertFalse(w.session.enabled)
        self.assertFalse(w.card.isVisible())
        self.assertIn("Camera off", w.notice.text())

    def test_update_does_not_acknowledge_unsaved_progress(self):
        from unittest.mock import patch
        w = self.window
        acknowledged = []
        with patch.object(w.progress_store, "flush", return_value=False):
            w.prepare_update("a"*64, acknowledged.append)
        self.assertEqual(acknowledged, [False])
        self.assertFalse(w.quitting)
        self.assertFalse((w.store.path.parent/"update-handoff.json").exists())

    def test_failed_camera_breaks_history_and_chart(self):
        w = self.window
        now = w.progress_store.now()
        w.progress_store.record("Green", now-1)
        w.worker = object()
        w.session.start()
        w.camera_failed(w.worker, "Disconnected")
        w.progress_store.record("Green", now+.1)
        self.assertEqual(w.progress_store.day().tracked_seconds, 0)
        self.assertIsNone(w.chart.points[-1][1])

    def test_scalar_preferences_are_preserved_and_camera_stays_off(self):
        for scalar in ["null", '"text"', "42"]:
            self.window.store.path.write_text(scalar)
            other = MainWindow(Store(self.window.store.path), "unused", preview=True)
            self.assertFalse(other.session.enabled)
            self.assertTrue(list(self.window.store.path.parent.glob("settings.json.unreadable-*")))
            other.deleteLater()

    def test_camera_off_and_height_button_states(self):
        w = self.window
        self.assertEqual(w.status.text(), "Camera off")
        self.assertFalse(w.height.isEnabled())
        self.assertFalse(w.pause.isEnabled())
        w.session.start()
        w.update_result()
        w.height.click()
        self.assertTrue(w.session.calibrating)
        self.assertEqual(w.height.text(), "Go back")
        w.height.click()
        self.assertFalse(w.session.calibrating)

    def test_capture_resyncs_forgiveness_slider_to_default(self):
        from zone.core import Face
        w = self.window
        w.sliders["forgiveness"].setValue(100)
        w.session.start()
        w.session.calibrate()
        for i in range(20):
            w.session.tick([Face(.5, .43, .3, .4, .3, .4, .6)], 1+i/6)
        w.refresh_setting_labels()
        self.assertEqual(w.session.settings.forgiveness, 1)
        self.assertEqual(w.sliders["forgiveness"].value(), 50)
        self.assertEqual(w.slider_labels["forgiveness"].text(), "Default")

    def test_save_failure_is_visible_and_requires_explicit_retry(self):
        from zone.core import Face
        w = self.window
        calls = []
        def fail(settings):
            calls.append(1)
            raise OSError("disk full")
        w.session.save = fail
        w.session.start()
        w.session.calibrate()
        for i in range(30):
            w.session.tick([Face(.5, .43, .3, .4, .3, .4, .6)], 1+i/6)
            w.update_result()
        self.assertEqual(len(calls), 1)
        self.assertIn("save", w.status.text())
        self.assertEqual(w.height.text(), "Try again")
        w.height.click()
        self.assertTrue(w.session.calibrating)

    def test_card_off_clears_existing_card_immediately(self):
        w = self.window
        w.session.result = Result("Red", alert=True, severity=2)
        w.update_result()
        self.assertTrue(w.card.isVisible())
        w.red_enabled.setChecked(False)
        self.assertFalse(w.card.isVisible())
        self.assertFalse(w.store.load().red_alert)

    def test_green_clears_card_on_same_update(self):
        w = self.window
        w.session.result = Result("Red", alert=True, severity=2)
        w.update_result()
        w.session.result = Result("Green", score=100)
        w.update_result()
        self.assertFalse(w.card.isVisible())


if __name__ == "__main__":
    unittest.main()

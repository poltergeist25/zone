"""Synthetic pinhole faces only: no camera, video or personal measurements."""

import unittest

from zone.core import Face, Calibration, Settings, Session, Association


def landmarks(back=0., down=0., eyes_above=.10, depth=.6):
    # Eyes, nose tip (2 cm nearer) and chin of a rigid head; focal/image height 1.21.
    def y(h, z):
        return .5 - 1.21*(eyes_above-down+h)/(depth+back-z)
    return y(0, 0), y(-.05, .02), y(-.12, 0)


def face(x=.5, scale=1., **kw):
    eyes, nose, chin = landmarks(**kw)
    height = (chin-eyes)/.6
    return Face(x, (eyes+chin)/2, .3*scale, height, eyes, nose, chin)


def scale_of(back):
    return .6/(.6+back)


def uncorrected(base, f):
    position = (f.nose-base.line)/(f.nose-f.eyes)
    neutral = (base.nose-base.line)/(base.nose-base.eyes)
    return max(0, .45*(position-neutral)/-neutral if position < 0 else .45+position*.40)


FACE = face()
BASE = Calibration(FACE.eyes, FACE.nose, FACE.chin)


class DepthProjectionTests(unittest.TestCase):
    def test_calibrated_pose_is_unchanged(self):
        self.assertAlmostEqual(BASE.deviation(FACE), 0)
        self.assertEqual(BASE.depth_scale(FACE), 1)

    def test_depth_only_recline_and_lean_in_stay_near_height(self):
        for back in [.15, .25, .30]:
            reclined = face(back=back)
            self.assertGreater(uncorrected(BASE, reclined), .12, back)  # reproduced old drift
            self.assertLess(BASE.deviation(reclined), .06, back)
        self.assertLess(BASE.deviation(face(back=-.15)), .06)

    def test_high_camera_recline_no_longer_masks_real_drop(self):
        base = Calibration(*landmarks(eyes_above=-.06))
        drop = face(back=.25, down=.045, eyes_above=-.06)
        self.assertLess(uncorrected(base, drop), .45)
        self.assertGreaterEqual(base.deviation(drop), .45)

    def test_vertical_slouch_is_unchanged(self):
        for down in [.02, .04, .07]:
            slouch = face(down=down)
            self.assertAlmostEqual(BASE.deviation(slouch), uncorrected(BASE, slouch), delta=.02)
        self.assertGreaterEqual(BASE.deviation(face(down=.07)), .83)

    def test_combined_slouch_and_depth_measures_the_drop(self):
        for back, down in [(.15, .04), (.25, .07), (-.08, .05)]:
            combined, still = BASE.deviation(face(back=back, down=down)), BASE.deviation(face(down=down))
            self.assertAlmostEqual(combined, still, delta=.07)
            self.assertGreaterEqual(combined, .45)

    def test_non_rigid_changes_get_no_rescale(self):
        nod = Face(.5, .43, .3, .4, FACE.eyes, FACE.nose+.012, FACE.chin-.012)
        jaw = Face(.5, .43, .3, .4, FACE.eyes, FACE.nose, FACE.chin+.03)
        line = BASE.line
        crush = Face(.5, .43, .3, .4, line, line+.03, line+.04)
        for f in [nod, jaw, crush]:
            self.assertEqual(BASE.depth_scale(f), 1)
        self.assertAlmostEqual(BASE.depth_scale(face(back=.6)), 1.5)


class ReclineSessionTests(unittest.TestCase):
    def session(self):
        session = Session(Settings(calibration=BASE))
        session.start()
        return session

    def test_recline_alone_stays_green_then_slouch_alerts_and_clears(self):
        s = self.session()
        states = [s.tick([face(back=.25*min(1, i/20), scale=scale_of(.25*min(1, i/20)))], i/10).state
                  for i in range(51)]
        self.assertEqual(set(states), {"Green"})
        slouched = face(back=.25, down=.09, scale=scale_of(.25))
        for i in range(26):
            result = s.tick([slouched], 5.1+i/10)
        self.assertEqual(result.state, "Red")
        self.assertTrue(result.alert)
        self.assertEqual(s.tick([face(back=.25, scale=scale_of(.25))], 7.7).state, "Green")

    def test_reclined_subject_keeps_identity_with_visitor(self):
        s = self.session()
        for i in range(21):
            s.tick([face(back=.25*i/20, scale=scale_of(.25*i/20))], i/10)
        visitor = face(x=.85, back=-.1)
        result = s.tick([visitor, face(back=.25, scale=scale_of(.25))], 2.2)
        self.assertEqual(result.state, "Green")
        self.assertEqual(s.subject.last.x, .5)

    def test_reclined_side_exit_and_reentry(self):
        s = self.session()
        reclined = face(back=.25, scale=scale_of(.25))
        t = 0
        for x in [.5, .6, .7, .8, .9]:
            s.tick([Face(x, reclined.y, reclined.width, reclined.height, reclined.eyes, reclined.nose, reclined.chin)], t)
            t += .1
        self.assertEqual(s.tick([], t).state, "Finding you")
        self.assertEqual(s.subject.loss, "side")
        t += 1
        s.tick([reclined], t)
        self.assertEqual(s.tick([reclined], t+.2).state, "Green")

    def test_bottom_exit_after_reclined_slouch_stays_red(self):
        s = self.session()
        t = 0
        for i in range(30):
            s.tick([face(back=.2, down=.12, scale=scale_of(.2))], t)
            t += 1/6
        for down in [.16, .20, .24, .27, .29]:
            last = face(back=.2, down=down, scale=scale_of(.2))
            s.tick([last], t)
            t += 1/6
        self.assertGreater(last.chin, .96)
        held = s.tick([], t)
        self.assertEqual(s.subject.loss, "bottom")
        self.assertEqual(held.state, "Red")
        self.assertTrue(held.alert)


if __name__ == "__main__":
    unittest.main()

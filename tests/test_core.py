import os, sys, unittest, random
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import cv2, numpy as np
from config import DEFAULT_SETTINGS, ROADS, CATEGORIES
from traffic_management.density_calculator import DensityCalculator
from traffic_management.timing_algorithm import TimingAlgorithm
from traffic_management.signal_controller import SignalController
from traffic_management.intersection_simulator import IntersectionSimulator
from ai_engine.vehicle_tracker import VehicleTracker
from ai_engine.vehicle_counter import VehicleCounter
from ai_engine.vehicle_detector import VehicleDetector

S = lambda **k: {**DEFAULT_SETTINGS, **k}
car = lambda n: {"car": n}


class TestDensity(unittest.TestCase):
    def test_levels_follow_spec_example(self):
        d = DensityCalculator(S())
        lv = {r: d.update(r, car(n))["level"] for r, n in zip(ROADS, (30, 15, 5, 20))}
        self.assertEqual(lv, {"North": "VERY HIGH", "South": "MEDIUM", "East": "LOW", "West": "HIGH"})

    def test_heavy_vehicles_weigh_more(self):
        d = DensityCalculator(S())
        self.assertGreater(d.update("a", {"bus": 5})["pcu"], d.update("b", {"car": 5})["pcu"])

    def test_empty_road_is_low(self):
        self.assertEqual(DensityCalculator(S()).update("x", {})["level"], "LOW")


class TestTiming(unittest.TestCase):
    def setUp(self):
        self.t = TimingAlgorithm(S(), ROADS)
        self.scores = {"North": .75, "South": .375, "East": .125, "West": .5}
        self.pcus = {"North": 30, "South": 15, "East": 5, "West": 20}

    def test_priority_and_green_time(self):
        self.assertEqual(self.t.rank(self.scores, {r: 0 for r in ROADS}), ["North", "West", "South", "East"])
        g = {r: self.t.green_time(r, self.scores, self.pcus) for r in ROADS}
        self.assertTrue(g["North"] > g["West"] > g["South"] > g["East"])
        self.assertTrue(all(10 <= v <= 60 for v in g.values()))

    def test_green_time_limits(self):
        self.assertEqual(self.t.green_time("North", {"North": 5}, {"North": 99}), 60)
        self.assertEqual(self.t.green_time("North", {"North": 0}, {"North": 0}), 10)

    def test_starvation_prevention(self):
        waits = {"North": 0, "South": 0, "East": 125, "West": 0}
        self.assertEqual(self.t.select_next(self.scores, waits), "East")

    def test_excludes_current(self):
        self.assertNotEqual(self.t.select_next(self.scores, {r: 0 for r in ROADS}, exclude="North"), "North")


def run(c, seconds, scores, pcus, step=0.5):
    seen = []
    for _ in range(int(seconds / step)):
        c.tick(step, scores, pcus)
        seen.append((c.phase, c.active, tuple(c.signal_of(r) for r in ROADS)))
    return seen


class TestSignalController(unittest.TestCase):
    def setUp(self):
        self.c = SignalController(S(), ROADS)
        self.scores = {"North": .75, "South": .375, "East": .125, "West": .5}
        self.pcus = {"North": 30, "South": 15, "East": 5, "West": 20}

    def test_never_two_greens_and_yellow_before_red(self):
        seen = run(self.c, 400, self.scores, self.pcus)
        self.assertTrue(all(sum(x == "GREEN" for x in s[2]) <= 1 for s in seen))
        phases = [p for i, (p, _, _) in enumerate(seen) if i == 0 or p != seen[i - 1][0]]
        for a, b in zip(phases, phases[1:]):
            self.assertIn((a, b), [("GREEN", "YELLOW"), ("YELLOW", "ALL_RED"), ("ALL_RED", "GREEN")])

    def test_all_red_has_no_green(self):
        seen = run(self.c, 200, self.scores, self.pcus)
        self.assertTrue(all("GREEN" not in s[2] and "YELLOW" not in s[2] for s in seen if s[0] == "ALL_RED"))

    def test_every_road_gets_green(self):
        seen = run(self.c, 600, self.scores, self.pcus)
        self.assertEqual({a for p, a, _ in seen if p == "GREEN"}, set(ROADS))

    def test_gap_out_when_road_empty(self):
        pcus = {"North": 0, "South": 10, "East": 10, "West": 10}
        run(self.c, 14, self.scores, pcus)
        self.assertNotEqual((self.c.phase, self.c.active), ("GREEN", "North"))

    def test_manual_switch_is_safe(self):
        run(self.c, 2, self.scores, self.pcus)
        self.c.request_road("East")
        self.assertEqual(self.c.phase, "YELLOW")
        seen = run(self.c, 10, self.scores, self.pcus)
        self.assertEqual((self.c.phase, self.c.active), ("GREEN", "East"))
        run(self.c, 200, self.scores, self.pcus)       # manual mode holds green
        self.assertEqual((self.c.phase, self.c.active, self.c.mode), ("GREEN", "East", "manual"))

    def test_emergency_priority_and_clear(self):
        run(self.c, 3, self.scores, self.pcus)
        self.c.activate_emergency("West")
        run(self.c, 10, self.scores, self.pcus)
        self.assertEqual((self.c.phase, self.c.active), ("GREEN", "West"))
        run(self.c, 40, self.scores, self.pcus)         # held while emergency active
        self.assertEqual(self.c.active, "West")
        self.c.clear_emergency()
        run(self.c, 10, self.scores, self.pcus)
        self.assertNotEqual(self.c.active, "West")
        self.assertFalse(self.c.snapshot()["emergency"]["active"])

    def test_emergency_on_current_green_holds(self):
        self.c.activate_emergency("North")
        self.assertEqual(self.c.phase, "GREEN")


class TestSimulator(unittest.TestCase):
    def test_queue_discharges_only_on_green(self):
        sim = IntersectionSimulator(ROADS, S(demand_factor=0.01), seed=1)
        sim.inject("North", 20)
        sim.step(10, ROADS, None)
        self.assertGreaterEqual(sum(sim.counts("North").values()), 20)
        sim.step(10, ROADS, "North")
        self.assertLess(sum(sim.counts("North").values()), 20)


def synth_frames(n=60, w=640, h=360, lane=300, speed=6):
    for i in range(n):
        img = np.full((h, w, 3), 70, np.uint8)
        y = i * speed - 40
        cv2.rectangle(img, (lane - 15, y), (lane + 15, y + 40), (60, 60, 220), -1)
        yield img


class TestTrackingCounting(unittest.TestCase):
    def test_single_vehicle_counted_once(self):
        det = VehicleDetector(); det.backend = "motion"
        trk, cnt = VehicleTracker(), VehicleCounter()
        for f in synth_frames():
            cnt.update(trk.update(det.detect(f)), 640, 360)
        self.assertEqual(sum(cnt.total.values()), 1)

    def test_tracker_keeps_identity(self):
        t = VehicleTracker()
        ids = set()
        for i in range(10):
            for tr in t.update([{"bbox": (100 + i * 5, 100, 140 + i * 5, 140), "cls": "car", "conf": .9}]):
                ids.add(tr.id)
        self.assertEqual(len(ids), 1)

    def test_no_double_count_when_jittering_over_line(self):
        t, cnt = VehicleTracker(), VehicleCounter(line=0.5)
        for dy in [-6, 6, -6, 6, -6, 6, 6, 6]:
            y = 180 + dy
            tr = t.update([{"bbox": (100, y - 20, 140, y + 20), "cls": "car", "conf": .9}])
            cnt.update(tr, 640, 360)
        self.assertEqual(cnt.total["car"], 1)

    def test_sample_videos_accuracy(self):
        """All four generated videos vs. ground truth recorded by the generator."""
        import json
        vd = os.path.join(os.path.dirname(__file__), "..", "sample_videos")
        gt = os.path.join(vd, "ground_truth.json")
        if not os.path.isfile(gt):
            self.skipTest("run generate_sample_videos.py first")
        truth, matched, total = json.load(open(gt)), 0, 0
        for road, tr in truth.items():
            det = VehicleDetector(); det.backend = "motion"
            trk, cnt, cap = VehicleTracker(), VehicleCounter(), cv2.VideoCapture(os.path.join(vd, road + ".mp4"))
            while True:
                ok, f = cap.read()
                if not ok:
                    break
                cnt.update(trk.update(det.detect(f)), f.shape[1], f.shape[0])
            cap.release()
            counted, expected = sum(cnt.total.values()), sum(tr.values())
            matched += sum(min(tr[k], cnt.total[k]) for k in tr); total += expected
            print(f"\n[{road}.mp4] counted={counted} truth={expected} by class={cnt.total}")
            self.assertLessEqual(abs(counted - expected) / max(expected, 1), 0.20, road)
        print(f"[sample videos] class-matched {matched}/{total} = {matched / total:.0%}")
        self.assertGreaterEqual(matched / total, 0.85)


if __name__ == "__main__":
    unittest.main()

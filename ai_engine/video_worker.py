"""Background worker: reads one road's video source, runs detect->track->count,
keeps the latest annotated JPEG and the latest zone statistics."""
import os
import threading
import time
import cv2
from config import CATEGORIES
from .vehicle_tracker import VehicleTracker
from .vehicle_counter import VehicleCounter

COLORS = {"car": (80, 200, 80), "motorcycle": (0, 200, 255), "bus": (255, 160, 60), "truck": (60, 90, 255)}


class VideoWorker(threading.Thread):
    def __init__(self, road, source_type, path, detector, settings, emergency=None, on_emergency=None, webcam=0):
        super().__init__(daemon=True)
        self.road, self.type, self.path, self.webcam = road, source_type, path, webcam
        self.detector, self.s, self.emergency, self.on_emergency = detector, settings, emergency, on_emergency
        self.tracker, self.counter = VehicleTracker(), VehicleCounter()
        self.stop_evt = threading.Event()
        self.lock = threading.Lock()
        self.jpeg, self.in_zone, self.occupancy = None, {c: 0 for c in CATEGORIES}, 0.0
        self.online, self.error, self.fps = False, "", 0.0

    def run(self):
        if self.type == "webcam":
            cap = cv2.VideoCapture(self.webcam, cv2.CAP_DSHOW) if os.name == "nt" else cv2.VideoCapture(self.webcam)
        else:
            cap = cv2.VideoCapture(self.path)
        if not cap.isOpened():
            self.error = "Cannot open webcam" if self.type == "webcam" else f"Cannot open video: {os.path.basename(self.path)}"
            return
        self.online, n, idx, fails = True, 0, 0, 0
        src_fps = cap.get(cv2.CAP_PROP_FPS) or 15.0
        play_t0 = time.time()
        while not self.stop_evt.is_set():
            t0 = time.time()
            ok, frame = cap.read()
            idx += 1
            if not ok:
                fails += 1
                if self.type == "file" and fails <= 2 and idx > 1:    # end of file: loop
                    cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                    idx, play_t0 = 0, time.time()
                    continue
                self.error = "Video has no readable frames" if idx <= 3 else "Camera stream ended"
                self.online = False
                break
            fails = 0
            frame = cv2.resize(frame, (640, int(frame.shape[0] * 640 / frame.shape[1])))
            h, w = frame.shape[:2]
            dets = [d for d in self.detector.detect(frame) if d["conf"] >= self.s["confidence"]]
            tracks = self.tracker.update(dets)
            in_zone, occ = self.counter.update(tracks, w, h)
            n += 1
            if self.emergency and self.emergency.available and n % 5 == 0 and self.on_emergency:
                conf = self.emergency.analyze(frame)
                if conf:
                    self.on_emergency(self.road, conf)
            self._annotate(frame, tracks)
            ok2, buf = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 70])
            with self.lock:
                self.in_zone, self.occupancy = in_zone, occ
                if ok2:
                    self.jpeg = buf.tobytes()
            period = 1.0 / max(1, int(self.s["process_fps"]))
            dt = time.time() - t0
            self.fps = round(1 / max(dt, 1e-3), 1)
            if dt < period:
                time.sleep(period - dt)
            if self.type == "file":       # stay in real time: skip frames we had no time to process
                target = int((time.time() - play_t0) * src_fps)
                while idx < target and cap.grab():
                    idx += 1
        cap.release()
        self.online = False

    def _annotate(self, frame, tracks):
        h, w = frame.shape[:2]
        x1, y1, x2, y2 = self.counter.zone_px(w, h)
        cv2.rectangle(frame, (x1, y1), (x2 - 1, y2 - 1), (255, 200, 0), 1)
        ly = int(self.counter.line * h)
        cv2.line(frame, (0, ly), (w, ly), (0, 0, 255), 2)
        for t in tracks:
            b = [int(v) for v in t.bbox]
            col = COLORS.get(t.cls, (255, 255, 255))
            cv2.rectangle(frame, (b[0], b[1]), (b[2], b[3]), col, 2)
            cv2.putText(frame, f"{t.cls} #{t.id}", (b[0], max(12, b[1] - 5)), cv2.FONT_HERSHEY_SIMPLEX, 0.45, col, 1)
        tot = sum(self.counter.total.values())
        cv2.putText(frame, f"{self.road}  counted: {tot}  [{self.detector.backend}]", (8, 18),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.55, (255, 255, 255), 2)

    def snapshot(self):
        with self.lock:
            return dict(self.in_zone), self.occupancy

    def stop(self):
        self.stop_evt.set()

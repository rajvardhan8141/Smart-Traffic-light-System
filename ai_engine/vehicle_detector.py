"""Vehicle detection. Uses YOLOv8 (ultralytics) when available; otherwise falls
back to OpenCV background-subtraction so the system still runs offline."""
import logging
import threading
import cv2
import numpy as np
from config import COCO_CLASSES

log = logging.getLogger("detector")
_YOLO = {}                    # model name -> (model | None, error)
_YOLO_LOCK = threading.Lock()  # one shared model, serialised inference


def _load_yolo(name):
    if name not in _YOLO:
        try:
            from ultralytics import YOLO
            _YOLO[name] = (YOLO(name), None)
        except Exception as e:  # missing package, weights, no network...
            _YOLO[name] = (None, f"YOLO unavailable ({type(e).__name__}); using motion fallback")
    return _YOLO[name]


class VehicleDetector:
    def __init__(self, model_name="yolov8n.pt", confidence=0.35, min_blob_area=350):
        self.conf, self.min_area = confidence, min_blob_area
        self.model, self.backend, self.error = None, "motion", None
        self.model, self.error = _load_yolo(model_name)
        if self.model is not None:
            self.backend = "yolo"
        else:
            log.warning(self.error)
        self.bg = cv2.createBackgroundSubtractorMOG2(history=200, varThreshold=30, detectShadows=False)
        self.kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7))

    def detect(self, frame):
        """Returns list of {'bbox': (x1,y1,x2,y2), 'cls': str, 'conf': float}."""
        return self._yolo(frame) if self.backend == "yolo" else self._motion(frame)

    def _yolo(self, frame):
        out = []
        with _YOLO_LOCK:
            res = self.model.predict(frame, conf=self.conf, classes=list(COCO_CLASSES), verbose=False)[0]
        for b in res.boxes:
            cid = int(b.cls[0])
            if cid in COCO_CLASSES:
                x1, y1, x2, y2 = [float(v) for v in b.xyxy[0]]
                out.append({"bbox": (x1, y1, x2, y2), "cls": COCO_CLASSES[cid], "conf": float(b.conf[0])})
        return out

    def _motion(self, frame):
        h, w = frame.shape[:2]
        mask = self.bg.apply(frame, learningRate=0.002)   # slow learning keeps moving vehicles as solid foreground
        mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, self.kernel)
        mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, self.kernel, iterations=3)
        cnts, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        out = []
        for c in cnts:
            area = cv2.contourArea(c)
            if area < self.min_area:
                continue
            x, y, bw, bh = cv2.boundingRect(c)
            out.append({"bbox": (x, y, x + bw, y + bh), "cls": self._classify(bw * bh / (w * h), bw / max(bh, 1)),
                        "conf": 0.5})
        return out

    @staticmethod
    def _classify(area_frac, aspect):
        """Size heuristic (fallback only - NOT a trained classifier)."""
        if area_frac < 0.0045:
            return "motorcycle"
        if area_frac < 0.0105:
            return "car"
        if area_frac < 0.0165:
            return "truck"
        return "bus"

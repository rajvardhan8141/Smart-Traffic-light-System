"""AI emergency-vehicle recognition.

IMPORTANT: generic COCO YOLO models have NO 'ambulance' class. Automatic
recognition is therefore enabled only if a custom model whose class names
contain 'ambulance' is supplied (Settings -> emergency model path). Otherwise
`available` is False and the manual emergency override must be used."""
import logging
import os

log = logging.getLogger("emergency")


class EmergencyDetector:
    def __init__(self, model_path="", confidence=0.5, confirm_frames=5):
        self.model, self.ids, self.available, self.reason = None, [], False, ""
        self.conf, self.confirm_frames, self.streak = confidence, confirm_frames, 0
        if not model_path:
            self.reason = "No emergency model configured - use manual override."
        elif not os.path.isfile(model_path):
            self.reason = f"Model file not found: {model_path}"
        else:
            try:
                from ultralytics import YOLO
                m = YOLO(model_path)
                self.ids = [i for i, n in m.names.items() if "ambulance" in str(n).lower()]
                if self.ids:
                    self.model, self.available = m, True
                else:
                    self.reason = "Model has no 'ambulance' class - use manual override."
            except Exception as e:
                self.reason = f"Cannot load model ({type(e).__name__}) - use manual override."
        if self.reason:
            log.info(self.reason)

    def analyze(self, frame):
        """Returns confidence (float) once an ambulance is confirmed over N
        consecutive analysed frames, else None."""
        if not self.available:
            return None
        res = self.model.predict(frame, conf=self.conf, classes=self.ids, verbose=False)[0]
        best = max((float(b.conf[0]) for b in res.boxes), default=0.0)
        self.streak = self.streak + 1 if best > 0 else 0
        if self.streak >= self.confirm_frames:
            self.streak = 0
            return best
        return None

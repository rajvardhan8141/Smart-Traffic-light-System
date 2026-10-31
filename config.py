"""Central configuration and default runtime settings."""
import os

BASE_DIR = os.path.abspath(os.path.dirname(__file__))
DB_PATH = os.path.join(BASE_DIR, "database", "traffic.db")
DB_URI = os.environ.get("STMS_DB_URI", "sqlite:///" + DB_PATH.replace("\\", "/"))
UPLOAD_DIR = os.path.join(BASE_DIR, "uploads")
SAMPLE_DIR = os.path.join(BASE_DIR, "sample_videos")
SECRET_KEY = os.environ.get("STMS_SECRET", "change-me-in-production")

ROADS = ["North", "South", "East", "West"]
CATEGORIES = ["car", "motorcycle", "bus", "truck"]
# Passenger Car Units: heavier vehicles occupy more road space.
PCU = {"car": 1.0, "motorcycle": 0.5, "bus": 3.0, "truck": 2.5}
COCO_CLASSES = {2: "car", 3: "motorcycle", 5: "bus", 7: "truck"}

DEFAULT_SETTINGS = {
    # signal timing (seconds)
    "min_green": 10, "max_green": 60, "yellow": 3, "all_red": 2,
    "max_wait": 120, "emergency_max_hold": 60,
    # density
    "zone_capacity_pcu": 40, "th_low": 0.20, "th_medium": 0.45, "th_high": 0.70,
    # detection
    "confidence": 0.35, "yolo_model": "yolov8n.pt", "emergency_model_path": "",
    "min_blob_area": 350, "process_fps": 8,
    # simulation
    "demand_factor": 1.0, "sim_speed": 1.0,
    # sources per road: simulation | webcam | file
    "source_North": "simulation", "source_South": "simulation",
    "source_East": "simulation", "source_West": "simulation",
    "path_North": "", "path_South": "", "path_East": "", "path_West": "",
    "webcam_index": 0,
    "control_mode": "auto",
    "system_name": "Smart City Traffic Control",
}

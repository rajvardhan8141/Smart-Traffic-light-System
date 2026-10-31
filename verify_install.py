"""Run this after setup:  python verify_install.py
Checks your environment and runs the whole test-suite, then prints a PASS/FAIL summary."""
import importlib, os, subprocess, sys

ROOT = os.path.dirname(os.path.abspath(__file__))
os.chdir(ROOT)
sys.path.insert(0, ROOT)
rows = []


def check(name, fn):
    try:
        rows.append((name, "PASS", fn() or ""))
    except Exception as e:
        rows.append((name, "FAIL", f"{type(e).__name__}: {e}"))


def need(mod):
    return lambda: getattr(importlib.import_module(mod), "__version__", "ok")


for label, mod in [("Flask", "flask"), ("Flask-SocketIO", "flask_socketio"), ("SQLAlchemy", "sqlalchemy"),
                   ("OpenCV", "cv2"), ("NumPy", "numpy")]:
    check(f"package: {label}", need(mod))


def yolo():
    from ai_engine.vehicle_detector import _load_yolo
    m, err = _load_yolo("yolov8n.pt")
    if m is None:
        raise RuntimeError(err + "  (optional - motion fallback will be used)")
    return "YOLOv8 ready"


def sample_videos():
    missing = [r for r in ("north", "south", "east", "west") if not os.path.isfile(f"sample_videos/{r}.mp4")]
    if missing:
        raise RuntimeError("missing " + ", ".join(missing) + " -> run python generate_sample_videos.py")


def database():
    import tempfile
    from database.init_db import init_db
    init_db(uri="sqlite:///" + os.path.join(tempfile.mkdtemp(), "v.db").replace("\\", "/"))
    from backend.database import repository as r
    assert r.list_users() and r.analytics()["hourly"]
    return "tables, seed data, analytics OK"


def webcam():
    import cv2
    cap = cv2.VideoCapture(0, cv2.CAP_DSHOW) if os.name == "nt" else cv2.VideoCapture(0)
    ok = cap.isOpened(); cap.release()
    if not ok:
        raise RuntimeError("no webcam found (optional - simulation / video files still work)")
    return "camera 0 opens"


check("YOLO model (optional)", yolo)
check("sample videos", sample_videos)
check("database layer", database)
check("webcam (optional)", webcam)

print("\n=== Environment ===")
for n, s, d in rows:
    print(f"[{s}] {n:28s} {d}")
print("\n=== Test suite ===")
res = subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", "tests"], capture_output=True, text=True)
tail = [l for l in res.stderr.splitlines() if l.startswith(("Ran", "OK", "FAILED"))]
print("\n".join(tail))
if res.returncode:
    print(res.stderr[-3000:])
hard_fail = [n for n, s, _ in rows if s == "FAIL" and "optional" not in n]
print("\nRESULT:", "ALL REQUIRED CHECKS PASSED" if not hard_fail and not res.returncode else "SOME CHECKS FAILED - see above")
sys.exit(1 if hard_fail or res.returncode else 0)

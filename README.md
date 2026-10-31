# Smart Traffic Management System (AI + Computer Vision + Software IoT Simulation)

A 100 % software project (no Arduino / ESP32 / RFID / sensors). Runs on a laptop.
Flask + Flask-SocketIO backend, SQLite/SQLAlchemy, OpenCV + YOLOv8 (with automatic motion-detection fallback), Bootstrap 5 + Chart.js dashboard.

## Windows installation
1. Install **Python 3.10 - 3.12** from python.org (tick *Add Python to PATH*).
2. Open this folder, double-click **setup_windows.bat** (creates `venv`, installs packages, generates sample videos, creates the database). Needs internet once.
3. Double-click **run_windows.bat** → browser opens at http://127.0.0.1:5000

Manual commands (PowerShell / cmd):
```
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
python generate_sample_videos.py
python -m database.init_db
python app.py
```
Linux/macOS: `source venv/bin/activate` instead of `venv\Scripts\activate`.

**Internet note:** the dashboard loads Bootstrap/Chart.js/Socket.IO from CDNs, and YOLO downloads `yolov8n.pt` on first use. Without internet the backend still runs; for an offline demo save the CDN files into `frontend/static/` and place `yolov8n.pt` in the project folder.

## Demo modes (all work without a webcam)
| Mode | How |
|---|---|
| **Simulation (default)** | Software traffic generator (rush-hour profile) feeds every road. Drives density, signals and analytics. |
| **Sample videos** | Live Monitoring → *Use generated sample videos* → real detect→track→count pipeline on 4 synthetic videos. |
| **Upload video** | Live Monitoring → *Upload video* per road. |
| **Webcam** | Live Monitoring → select *Webcam* → Apply (falls back to simulation if no camera). |

Default admin user in DB: `admin / admin123` (change it; the UI has no login screen - see Limitations).

## Verify your installation (recommended first step)
```
python verify_install.py
```
Prints PASS/FAIL for every package, the database layer, sample videos, YOLO and webcam (the last two are optional), then runs the whole test suite.

## Run tests only
```
python -m unittest discover -s tests -v
```
Includes database-backed API tests (they auto-skip if SQLAlchemy is missing).

## Project layout
```
app.py  config.py  requirements.txt  generate_sample_videos.py  setup/run_windows.bat
verify_install.py   (self-check)
ai_engine/            vehicle_detector.py (YOLO + fallback) vehicle_tracker.py vehicle_counter.py emergency_detector.py video_worker.py
traffic_management/   density_calculator.py timing_algorithm.py signal_controller.py intersection_simulator.py
backend/routes/api.py       REST API        backend/services/engine.py  orchestration thread
backend/database/repository.py  CRUD+reports   database/models.py init_db.py traffic.db
frontend/templates/ + static/   dashboard, live, signals, emergency, analytics, settings
sample_videos/  tests/  docs/REPORT.md
```

## REST API (prefix `/api`)
`GET state, vehicles, density, signals, signals/history, emergency/status, emergency/history, analytics, history?date=&road=, settings, health, users`
`POST detect (image), signals/auto, signals/manual, emergency/simulate, emergency/clear, emergency/analyze-video, source/<road>, upload/<road>, settings, simulation/inject, users`
`GET video_feed/<road>` (MJPEG). Live push: Socket.IO event `state` every second (HTTP polling fallback).

## Honest limitations (say these in your viva)
* Generic YOLO (COCO) has **no ambulance class**. Automatic ambulance recognition is enabled only if you provide a custom model containing an `ambulance` class (Settings). Otherwise use the manual override (Method A).
* Without `ultralytics`, detection uses background subtraction with a **size heuristic** classifier (works on the sample videos, not a substitute for YOLO on real footage; stopped vehicles fade into the background).
* Simulation-mode numbers are generated, not measured. Seeded history in the analytics page is flagged `is_sample` and labelled "demo" in the UI.
* No authentication on the web UI (Users table + CRUD API exist). Add login before any real deployment.

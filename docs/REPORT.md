# Smart Traffic Management System Using AI, Computer Vision and Software-Based IoT Simulation
*B.Tech (ECE) Final-Year Project Report — fill in your name, roll number, guide and college on the title page.*

## 1. Abstract
Fixed-time traffic signals waste green time on empty roads and cause long queues on busy ones. This project presents a fully software-based adaptive junction controller. Vehicles are detected with YOLOv8 (or an OpenCV motion fallback), tracked, and counted once each on four approaches. A PCU-weighted density score classifies every road as LOW/MEDIUM/HIGH/VERY HIGH, and an adaptive timing algorithm assigns green time within configurable limits while preventing starvation and keeping yellow and all-red intervals. Emergency vehicles receive priority through a safe signal transition, using manual simulation and, where a suitable trained model exists, AI recognition. A Flask/Socket.IO dashboard with SQLite storage provides live monitoring, analytics and settings. No physical hardware is needed.

## 2. Introduction
Urban congestion increases travel time, fuel use and emergency response delay. Computer vision lets existing cameras act as traffic sensors, and software simulation lets the complete control loop be demonstrated on a laptop.

## 3. Problem Statement
Design and implement a software system that senses traffic on four approaches, quantifies congestion, adapts signal timing safely and fairly, and gives priority to emergency vehicles, without dedicated hardware.

## 4. Objectives
Real-time vehicle detection and classification; duplicate-free counting per road; density classification; dynamic green time with min/max limits, fairness and anti-starvation; yellow and all-red safety; manual/automatic modes; emergency priority; live dashboard; historical storage and analytics.

## 5. Literature Review
Real-time detectors: YOLO (Redmon et al., CVPR 2016) and its successors, including Ultralytics YOLOv8 (Jocher et al., 2023). Multi-object tracking: ByteTrack (Zhang et al., ECCV 2022), which associates detections frame to frame; this project uses a lighter IoU+distance tracker. Background modelling: Stauffer & Grimson (CVPR 1999) and Zivkovic's improved Gaussian mixture (ICPR 2004), the basis of OpenCV's MOG2. Signal timing: Webster's delay-minimising cycle design (Road Research Technical Paper 39, 1958); the Highway Capacity Manual defines passenger-car equivalents (PCU). *Students should add 5–10 recent journal papers on adaptive traffic control from IEEE Xplore / Scopus.*

## 6. Existing System
Fixed-time controllers repeat a pre-set cycle regardless of demand; inductive-loop actuated systems need road works and maintenance and give only presence data, not vehicle type.

## 7. Proposed System
Camera/video (or software traffic generator) → detection → tracking → counting → density → adaptive timing → signal state machine → dashboard and database, with an emergency override path.

## 8. System Architecture
```mermaid
flowchart LR
 V[Video / Webcam / Simulator] --> D[Detector YOLO or Motion]
 D --> T[Tracker] --> C[Counter + Zone]
 C --> DN[Density Calculator]
 DN --> TA[Timing Algorithm] --> SC[Signal Controller]
 EM[Emergency: manual or AI] --> SC
 SC --> ENG[Engine thread] --> WS[Flask-SocketIO] --> UI[Dashboard]
 ENG --> DB[(SQLite)]
 UI -->|REST| API[Flask API] --> ENG
```

## 9. Software Requirements
Windows 10/11 (or Linux/macOS), Python 3.10–3.12, Flask, Flask-SocketIO, SQLAlchemy, OpenCV, NumPy, optional Ultralytics (YOLOv8), a modern browser.

## 10. Hardware Requirements (standard laptop only — no project-specific hardware)
Dual-core CPU or better, 8 GB RAM, optional webcam. A GPU is not required; YOLOv8n runs on CPU at a few frames per second per stream.

## 11. Methodology
1. Acquire frames (file, webcam or simulated queue). 2. Detect cars, motorcycles, buses, trucks. 3. Track objects across frames. 4. Count each track once when its centroid crosses the road's count line; measure zone occupancy. 5. Compute density. 6. Rank roads and compute green time. 7. Drive the signal state machine each second. 8. Broadcast state and store records.

## 12. Algorithms
**Density.** `pcu = Σ weight(class)·count` with weights car 1, motorcycle 0.5, truck 2.5, bus 3. `ratio = min(1, pcu / zone_capacity)`; `history = EMA(ratio, α=0.1)`; **`score = 0.5·ratio + 0.3·occupancy + 0.2·history`**. Levels: LOW < 0.20 ≤ MEDIUM < 0.45 ≤ HIGH < 0.70 ≤ VERY HIGH (configurable).

**Road selection.** `priority = 0.7·score + 0.3·min(1, wait/max_wait)`. A road waiting ≥ `max_wait` is forced next (anti-starvation).

**Green time.** `green = min_green + (max_green − min_green)·min(1, 0.6·score + 0.4·pcu_share)`. Early *gap-out*: after min_green, if the active road is empty and others wait, green ends.

**Signal state machine.** GREEN → YELLOW → ALL_RED → GREEN. Manual or emergency requests never skip yellow/all-red. During an emergency the corridor stays green until cleared or `emergency_max_hold`.

**Counting without duplicates.** Each track has a `counted` flag set on first line crossing, so jitter around the line cannot double count.

Worked example (spec): North 30, South 15, East 5, West 20 cars → scores 0.75/0.375/0.125/0.5 → VERY HIGH/MEDIUM/LOW/HIGH → order North, West, South, East; green times strictly decreasing in that order (unit-tested).

## 13. Database Design
Tables: `users`, `vehicle_records(ts, road, category, count, source)`, `traffic_density(ts, road, vehicle_count, pcu, occupancy, score, level)`, `traffic_signals(ts, road, state, duration, mode, message)`, `emergency_events(start_ts, end_ts, road, method, confidence, status)`, `traffic_history(hourly per road/category, level, is_sample)`, `system_settings(key, value JSON)`.
```mermaid
erDiagram
 USERS {int id PK string username string role}
 VEHICLE_RECORDS {int id PK datetime ts string road string category int count}
 TRAFFIC_DENSITY {int id PK datetime ts string road float score string level}
 TRAFFIC_SIGNALS {int id PK datetime ts string road string state int duration}
 EMERGENCY_EVENTS {int id PK string road string method string status}
 TRAFFIC_HISTORY {int id PK datetime ts string road int total bool is_sample}
 SYSTEM_SETTINGS {string key PK string value}
```

## 14. UML Diagrams
```mermaid
classDiagram
 class VehicleDetector{+detect(frame)}
 class VehicleTracker{+update(dets)}
 class VehicleCounter{+update(tracks) +pop_new()}
 class DensityCalculator{+update(road,counts,occ)}
 class TimingAlgorithm{+rank() +select_next() +green_time()}
 class SignalController{+tick(dt) +request_road() +activate_emergency() +clear_emergency()}
 class TrafficEngine{+tick() +state() +trigger_emergency()}
 class VideoWorker
 TrafficEngine o-- VideoWorker
 VideoWorker --> VehicleDetector
 VideoWorker --> VehicleTracker
 VideoWorker --> VehicleCounter
 TrafficEngine --> DensityCalculator
 TrafficEngine --> SignalController
 SignalController --> TimingAlgorithm
```
```mermaid
sequenceDiagram
 Operator->>API: POST /emergency/simulate {road}
 API->>Engine: trigger_emergency
 Engine->>Controller: activate_emergency
 Controller-->>Controller: YELLOW → ALL_RED → GREEN(road)
 Engine->>DB: EmergencyEvent ACTIVE
 Engine-->>Dashboard: state (Socket.IO)
 Operator->>API: POST /emergency/clear
 Controller-->>Controller: resume adaptive cycle
```

## 15. Data Flow Diagrams
Level 0: *Traffic video / operator commands* → **Smart Traffic System** → *signal states, dashboard, reports*.
```mermaid
flowchart TD
 A[Video frames] --> P1((1 Detect & Track)) --> P2((2 Count & Density)) --> P3((3 Signal Decision)) --> P4((4 Publish & Store))
 P4 --> DS1[(SQLite)]
 P4 --> E1[Dashboard]
 E2[Operator] --> P3
 E2 --> P5((5 Emergency Handling)) --> P3
 P5 --> DS1
```

## 16. Implementation
Python modules mirror the architecture: `ai_engine/` (CV), `traffic_management/` (algorithms), `backend/` (API, engine thread, repository), `database/` (models, seeding), `frontend/` (six pages). The engine ticks once per second, serves MJPEG video feeds, and pushes state through Socket.IO (HTTP-polling fallback). Missing camera, model or database degrade gracefully (simulation mode, motion fallback, in-memory mode).

## 17. Testing
`python verify_install.py` or `python -m unittest discover -s tests -v` — 29 tests: density, timing, anti-starvation, signal safety (never two greens, legal phase order, all-red has no green), manual and emergency flows, tracker identity, duplicate-count prevention, sample-video counting accuracy, REST APIs, page rendering, settings validation, video upload/source fallback, MJPEG feed, and database CRUD.

## 18. Results
### 18a. Actual measured results (build environment run)
| Item | Result |
|---|---|
| Automated tests (unit + integration) | 29 collected: 27 passed, 0 failed, 2 database test groups skipped (SQLAlchemy could not be installed offline) |
| Database-backed tests (CRUD, analytics, persistence, users API) | **Not executed in the build environment.** Run `python verify_install.py` on your laptop and record the result here. |
| Sample videos, motion-fallback detector, offline analysis (4 videos x 30 s) | 40 of 43 ground-truth line crossings matched by class (93 %); per-video count error ≤ 1 vehicle |
| Same videos through the live worker in real time (North, West) | 12 of 13 and 13 of 14 vehicles counted |
| Signal safety checks | 0 violations (never two greens, legal phase order, all-red has no green) over 400–600 s simulated runs |
| Browser test (headless Chromium driving the real server) | Dashboard live updates, manual signal control, settings save, emergency banner and clear, sample-video feeds: all passed, 0 JavaScript errors. Chart.js was stubbed and Bootstrap served locally because the build environment had no internet, so chart drawing was not visually verified. |

Not measured in the build environment: YOLO accuracy, webcam behaviour, real-road footage, Socket.IO push, chart rendering. **Measure these on your machine and add the numbers here.**

### 18b. Simulated results (generated, not measured on real roads)
Dashboard traffic in simulation mode comes from a Poisson arrival model with a rush-hour profile. The seeded 7-day history on the Analytics page is synthetic (`is_sample = 1`). These demonstrate system behaviour only and must not be presented as field data.

## 19. Advantages
Adaptive to demand; safe transitions; fair; works offline in simulation; modular; real-time dashboard; no hardware cost; clearly flagged simulated data.

## 20. Limitations
Fallback classification uses size heuristics; generic YOLO cannot recognise ambulances; single-junction scope; no pedestrian phases; no authentication on the UI; accuracy not validated on real footage; CDN assets need internet.

## 21. Future Scope
Train/fine-tune YOLO on an ambulance dataset; ByteTrack/DeepSORT; reinforcement-learning timing; siren audio detection; multi-junction green waves; pedestrian phases; user authentication; deployment on edge devices.

## 22. Conclusion
The system shows that a camera-based, software-only controller can adapt signal timing to measured demand while preserving safety constraints and giving emergency vehicles priority.

## 23. References
1. J. Redmon, S. Divvala, R. Girshick, A. Farhadi, "You Only Look Once: Unified, Real-Time Object Detection," CVPR, 2016.
2. G. Jocher et al., Ultralytics YOLOv8, 2023. https://github.com/ultralytics/ultralytics
3. Y. Zhang et al., "ByteTrack: Multi-Object Tracking by Associating Every Detection Box," ECCV, 2022.
4. C. Stauffer, W. Grimson, "Adaptive background mixture models for real-time tracking," CVPR, 1999.
5. Z. Zivkovic, "Improved adaptive Gaussian mixture model for background subtraction," ICPR, 2004.
6. F. V. Webster, "Traffic Signal Settings," Road Research Technical Paper No. 39, HMSO, 1958.
7. Transportation Research Board, Highway Capacity Manual, 6th ed., 2016.
8. G. Bradski, "The OpenCV Library," Dr. Dobb's Journal, 2000.

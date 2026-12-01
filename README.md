# APEX PIT WALL // OFFICIAL F1 BROADCAST & TELEMETRY OS

<p align="center">
  <a href="https://f1-pitwall-0s6u.onrender.com/">
    <img src="https://img.shields.io/badge/LIVE_SYSTEM-ONLINE-00ff66?style=for-the-badge&logo=render&logoColor=black" alt="Live App">
  </a>
  <img src="https://img.shields.io/badge/MEMORY-512MB_OPTIMIZED-e10600?style=for-the-badge&logo=fastapi&logoColor=white" alt="512MB Optimized">
  <img src="https://img.shields.io/badge/DATA_COVERAGE-1950--2026-ffffff?style=for-the-badge&logo=formula1&logoColor=e10600" alt="Data Coverage">
  <img src="https://img.shields.io/badge/CANVAS_ENGINE-60_FPS-0090ff?style=for-the-badge&logo=html5&logoColor=white" alt="60 FPS">
</p>

<p align="center">
  <b>Live Production Deployment:</b> <a href="https://f1-pitwall-0s6u.onrender.com/"><b>https://f1-pitwall-0s6u.onrender.com/</b></a>
</p>

---

## EXECUTIVE OVERVIEW

**Apex Pit Wall** is a broadcast-grade Formula 1 replay workstation and live telemetry monitor engineered to deliver millisecond-accurate Grand Prix reconstructions alongside real-time trackside session intelligence.

Combining historical FIA archives (1950-2024), scheduled future season fixtures (2025-2026), MultiViewer laser-scanned circuit vectors, and real-time OpenF1 trackside streams, the platform reconstructs race weekends down to staggered starting-grid boxes, dynamic tyre degradation models, pit window deltas, and live 15-LED shift light telemetry.

The entire stack is tuned to execute with zero runtime lag inside a **strict 512 MB RAM footprint**, preventing worker crashes on free cloud infrastructure without degrading physics or geometry.

---

## SYSTEM ARCHITECTURE

    CLIENT DISPLAY ENGINE (60 FPS HTML5 Canvas | Audio | Mobile)
                                |
              REST API Requests (JSON) / 4s Polling
                                |
                    FLASK RUNTIME ROUTER (:10000)
    [CircuitEngine] / [F1Core Replay Engine] / [Live Weekend & Stream Sync]
                                |
      MultiViewer Geo API + Jolpica Ergast API + OpenF1 Real-Time API

**Core Modules:**

1.  **CircuitEngine:** MultiViewer laser cache (<50KB), MultiLineString sector stitcher, 800-point Catmull-Rom spline normalizer.
2.  **F1Core Replay Engine:** Official grid alignment, dynamic progression vectors, pit stop and DNF lifecycle indexer.
3.  **Live Weekend Sync:** Jolpica full timetables, local timezone resolver, OpenF1 live telemetry bus.

---

## CORE CAPABILITIES

### 1. Authentic Lap 1 Starting Grids
- **Verified FIA Grid Lineups:** Extracts official qualification classification (grid). Example: 2024 Las Vegas GP - George Russell P1, Carlos Sainz P2, Pierre Gasly P3.
- **20-Car Staggered Formations:** At T=0, all 20 cars park in alternating 8-meter grid intervals along the start/finish straight.
- **Dynamic Physics Progression:** Calculates launching speeds, cornering physics, pit lane stops (IN PIT), and mid-race retirements (OUT / DNF).

### 2. Laser Track Geometry & Spline Smoothing (1950-2026)
- **MultiViewer Laser Maps:** Modern tracks fetch laser-scanned reference coordinates and corner apexes.
- **Sector Stitching:** Resolves broken historical GeoJSON maps (Monaco, Spa, Silverstone, Las Vegas) by joining discontinuous segments by nearest Euclidean vertex.
- **Catmull-Rom Resampling:** Every circuit normalized to exactly 800 uniform arc-length nodes.

### 3. F1 Broadcast Pit Wall UI
- **Live Timing Tower:** Constructor livery bars, driver acronyms, hollow Pirelli tyre rings (S, M, H, I, W), leader gaps (+2.418s), car-ahead intervals (+0.640s).
- **Interactive Track Canvas:** Hardware-accelerated canvas with motion trails, follow-cam, pan/zoom, click-to-select tags.
- **Telemetry Oscilloscope:** Real-time Speed (0-360 km/h), Throttle (0-100%), Brake pressure (0-100%).
- **15-LED Shift Lights:** Green > Red > Blue sweep synced to gear, RPM, DRS.

### 4. Full Weekend Sessions & Live OpenF1 Integration
- **Complete Session Support:** RACE (R), QUALIFYING (Q), SPRINT (S), SPRINT QUALI (SQ), PRACTICE 1 (FP1), PRACTICE 2 (FP2), PRACTICE 3 (FP3).
- **Local Timezone Conversion:** Future sessions show official FIA timetable with real-time countdown to your device clock.
- **Live Stream Engine:** During active sessions, LIVE PIT WALL connects to api.openf1.org every 4 seconds for live positions, intervals, tyre data, and Race Control flags.

### 5. Mobile & Tablet Split-Dock
- **Adaptive Viewport:** Prevents zoom glitches on iOS and Android.
- **F1 Mobile Dock:** One-tap toggle between TIMING TOWER, TELEMETRY HUD, and FULL CIRCUIT.
- **Multi-Touch:** Single-finger pan, two-finger pinch-to-zoom, tap-to-inspect.

---

## 512 MB LOW-MEMORY ARCHITECTURE

Standard telemetry pipelines consume up to 900 MB RAM, causing Worker exited with code 3 on free tiers. Solution:

1.  **Environment Detection:** Reads cgroup limits and RENDER / PORT=10000 tags.
2.  **Telemetry-Free Classification:** Loads classifications via Ergast/Jolpica (<100 KB) not raw frames.
3.  **Client-Side Synthesizer:** Speed, gear, RPM, DRS synthesized on client using curvature vectors.
4.  **Garbage Collection:** gc.collect() after each route keeps idle memory under ~95 MB.

---

## INTERFACE CONTROLS

| Action | Desktop | Mobile / Tablet |
| :--- | :--- | :--- |
| Pan Track Map | Click + Drag | Single-finger drag |
| Zoom Viewport | Mouse Wheel | Two-finger pinch |
| Inspect Driver | Click car / tower row | Tap car / tower row |
| Replay Scrubbing | Drag timeline slider | Drag scrubber thumb |
| Follow Mode | FOLLOW CAR button | FOLLOW CAR button |
| Reset Viewport | RESET VIEW button | RESET VIEW button |
| Live Stream | LIVE PIT WALL button | LIVE PIT WALL button |

---

## LOCAL DEVELOPMENT SETUP

Prerequisites: Python 3.10, 3.11, or 3.12 + pip + git

```bash
# 1. Clone repository
git clone https://github.com/<your-username>/f1-pitwall.git
cd f1-pitwall

# 2. Virtual environment
python -m venv venv

# Windows
venv\Scripts\activate

# Linux / macOS
source venv/bin/activate

# 3. Install dependencies
pip install -r requirements.txt

# 4. Launch
python app.py
```

Open `http://localhost:5000`

---

## DEPLOYMENT SPECIFICATIONS

### 1. Render.com (Free 512 MB Tier)

1. Create New Web Service from GitHub repo.
2. Select Docker runtime.
3. Settings:
   - PORT = 10000
   - PYTHON_VERSION = 3.11.9
   - Plan: Free (512 MB RAM)
   - Docker Command:

```bash
gunicorn app:app --bind 0.0.0.0:10000 --workers 1 --threads 4 --timeout 180
```

4. Deploy. Live at your Render URL, e.g. https://f1-pitwall-0s6u.onrender.com/

### 2. Hugging Face Spaces (Free CPU Tier)

1. Create new Space with Docker SDK.
2. Copy app.py, Dockerfile, requirements.txt into space.
3. Dockerfile must expose 7860:

```dockerfile
EXPOSE 7860
CMD ["gunicorn", "app:app", "--bind", "0.0.0.0:7860", "--workers", "1", "--threads", "4", "--timeout", "180"]
```

4. Push to trigger build.

---

## API SPECIFICATION

### GET /api/schedule?year={year}
Full calendar with FP1, FP2, FP3, Qualifying, Sprint, Race timestamps.

```json
[
  {
    "round": 22,
    "raceName": "Las Vegas Grand Prix",
    "circuitName": "Las Vegas Strip Street Circuit",
    "circuitId": "vegas",
    "date": "2024-11-24",
    "time": "06:00:00Z",
    "FirstPractice": { "date": "2024-11-22", "time": "02:30:00Z" },
    "Qualifying": { "date": "2024-11-23", "time": "06:00:00Z" }
  }
]
```

### GET /api/circuit?name={name}&year={year}
800-point spline nodes and corner indices.

```json
{
  "x": [0.12451, 0.12892, 0.13401],
  "y": [-0.54122, -0.53811, -0.53109],
  "corners": [
    { "number": "1", "index": 42 },
    { "number": "2", "index": 98 }
  ]
}
```

### GET /api/session?year={year}&round={round}&session={session}
Grid slots, finishing order, pit laps, tyre allocations. Session: R, Q, S, SQ, FP1, FP2, FP3.

```json
{
  "circuitName": "Las Vegas Strip Street Circuit",
  "totalLaps": 50,
  "drivers": [
    {
      "code": "RUS",
      "number": "63",
      "fullName": "George Russell",
      "team": "Mercedes",
      "color": "#27f4d2",
      "grid": 1,
      "finishPos": 1,
      "status": "Finished",
      "laps": 50,
      "pitStops": [{ "lap": 21, "duration": "22.4" }],
      "stints": ["M", "H"]
    }
  ]
}
```

---

## REPOSITORY STRUCTURE

    app.py               # Production server (Flask + Engines + HTML5 UI)
    requirements.txt     # Minimal dependencies
    Dockerfile           # Production container
    Procfile             # Gunicorn entrypoint
    README.md            # Documentation

---

## LEGAL & ATTRIBUTION

Independent, non-commercial open-source research and educational utility.

Formula 1, F1, Grand Prix marks are trademarks of Formula One Licensing B.V. Data via public APIs (MultiViewer API, Jolpica-F1 / Ergast, OpenF1). Not affiliated with Formula 1, FIA, or any team.

---

## LICENSE

Distributed under the MIT License. See LICENSE for terms.

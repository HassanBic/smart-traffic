# AI-Powered Adaptive Traffic Signal System

One platform, two independent modules, one admin dashboard:

1. **Traffic simulation (SUMO)** – a four-way intersection with manual, fixed-time and
   AI-adaptive (PPO) signal control, plus emergency-vehicle priority.
2. **AI road video analysis** – upload recorded footage; get helmet violations, crowds,
   blockages, accidents, fights, obstructions and number plates, each saved with a
   timestamp, image, plate (when readable) and a video clip.

The video module never touches the simulation's signals.

---

## Start it

You need **Python 3.10 or newer**. Nothing else – SUMO comes with the Python packages and the
dashboard is already built.

| System | Do this |
| --- | --- |
| Windows | Double-click `start.bat` |
| macOS / Linux | `./start.sh` |
| Docker (with PostgreSQL) | `docker compose up --build` |

Then open **http://localhost:8000**. The first start installs packages (a few minutes, PyTorch
is large). The first video you analyse downloads the AI models once.

By hand, if you prefer:

```bash
cd backend
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python run.py
```

### Database

With no configuration the app stores everything in a SQLite file (`backend/data/traffic.db`)
so it runs immediately. For **PostgreSQL**, copy `backend/.env.example` to `backend/.env` and set:

```
DATABASE_URL=postgresql+psycopg2://traffic:traffic@localhost:5432/traffic
```

Tables are created automatically. `docker compose` sets this up for you.

---

## Using the dashboard

| Page | What you do there |
| --- | --- |
| Overview | Live junction, key numbers, mode comparison, latest incidents |
| Traffic control | Watch the simulation; switch between Manual / Fixed time / AI adaptive; dispatch emergency vehicles; change traffic volume and speed (1× to 10×) |
| Emergency priority | Turn priority on/off per vehicle type, set detection distance, see the log |
| Counts and queues | Per-road vehicles, queue, longest wait; live charts; control log |
| Heatmaps | Traffic density and congestion on the road, and by road over time |
| Upload and analyse | Upload videos, follow progress, open results |
| Incidents / Helmet violations / Number plates | Search, filter by type, video and date; open evidence; mark reviewed; export CSV |
| Analytics | Modes compared on wait, queue, throughput, CO₂; incident charts |
| Reports and export | Pick a period, print a summary, download every dataset as CSV |

### The three control modes

- **Manual** – pick a road (North/East/South/West), tick Straight / Left / Right, set the green
  time, press *Open this path*. Everything else is red. *Set all red* closes the junction.
- **Fixed time** – set a green time per road; the cycle repeats. A road set to 0 s is left out.
- **AI adaptive (PPO)** – every 5 seconds the agent reads vehicle counts, queue length, longest
  wait and near-stop-line density on all four roads, then extends the current green or switches
  to another road. A logic layer on top guarantees: empty roads are skipped, and no road keeps
  green past the maximum while others wait. The panel shows the reason for each decision.

Signals always change safely: green → 3 s yellow → 1 s all-red → next green.

### Emergency priority

Works in all three modes. When a priority vehicle comes within the detection distance, the
system reads its road and intended turn, turns conflicting roads red (through yellow), opens
its road, and returns to the previous mode once it has crossed. If several arrive together:
ambulance (level 1) first, then elite force / security (level 2), then police and fire (level 3);
ties go to the closest vehicle.

---

## Measured results

`python train_ppo.py --evaluate`, 30 simulated minutes per run, same traffic for each controller:

| Traffic pattern | Controller | Avg wait (s) | Avg queue | Vehicles served | CO₂ (kg) |
| --- | --- | ---: | ---: | ---: | ---: |
| Balanced | Fixed 30 s | 22.7 | 18.6 | 785 | 135.4 |
| | **PPO** | **6.8** | **9.6** | 790 | **111.6** |
| North–south rush | Fixed 30 s | 27.5 | 31.7 | 832 | 188.3 |
| | **PPO** | **6.0** | **17.9** | 847 | **165.2** |
| One busy road | Fixed 30 s | 27.4 | 24.3 | 505 | 128.4 |
| | **PPO** | **4.9** | **2.8** | 613 | **65.1** |
| Light traffic | Fixed 30 s | 22.4 | 6.4 | 282 | 44.1 |
| | **PPO** | **5.3** | **1.6** | 286 | **29.2** |

The trained model is included (`backend/models/ppo_traffic.zip`, 150k decisions). To retrain:
`python train_ppo.py --steps 300000`, then press *Reload model* on the Traffic control page.
If the model file is missing the system falls back to a built-in queue-pressure heuristic and
says so on the page.

---

## Video analysis: what is solid and what needs your attention

| Detection | How it works | Reliability |
| --- | --- | --- |
| Vehicles, motorcycles, people | YOLO11 + ByteTrack | Good out of the box |
| Vehicle image capture | Best frame of every tracked vehicle | Good |
| Crowd | Number of pedestrians in view stays above a threshold | Good; tune `CROWD_MIN_PEOPLE` |
| Crowd blocking road | Crowd standing where vehicles normally drive, or holding up vehicles | Reasonable; depends on camera angle |
| Traffic obstruction | A vehicle that was moving stops for `OBSTRUCTION_SECONDS` while traffic still flows | Reasonable |
| Number plates | Plate located in the vehicle crop, read with EasyOCR | Depends on resolution; plates must be legible to a person |
| Helmet | Custom model if you add one; otherwise zero-shot YOLOE prompted with "helmet" | **Zero-shot is a starting point, not production accuracy** |
| Accident | Vehicles overlap after an abrupt stop and stay stopped | **Flagged as "possible" – needs human review** |
| Fight | People in close contact with sustained violent motion | **Flagged as "possible" – needs human review** |

Be aware of these honestly:

- **Helmet and plate accuracy improve a lot with trained models.** Download a helmet dataset and
  a licence-plate dataset (Roboflow Universe has several; export as "YOLOv11"), then run
  `python train_custom_yolo.py helmet path/to/data.yaml` and
  `python train_custom_yolo.py plate path/to/data.yaml`. The resulting `models/helmet.pt` and
  `models/plate.pt` are picked up automatically. For Pakistani plates, train on local plates.
- **Accident and fight detection are rule-based**, not trained classifiers. They will miss some
  events and raise some false alarms. That is why every incident has a *Mark as reviewed* step.
- The rules were verified end-to-end with a short test clip (detection, tracking, incident
  record, image, H.264 clip, OCR), **not validated on real traffic footage** – no such footage
  was available during the build. Test with your own videos and adjust the thresholds in
  `backend/.env` (see `.env.example`) and at the top of `backend/app/video/pipeline.py`.
- On a CPU, expect roughly real-time to several times slower than real-time. A CUDA GPU is used
  automatically when PyTorch can see one.

---

## Project layout

```
backend/
  run.py                    start the server
  train_ppo.py              train / evaluate the PPO agent
  train_custom_yolo.py      train helmet / plate detectors
  app/
    main.py                 FastAPI app, serves the dashboard too
    config.py               all settings
    db.py                   database tables
    sim/network.py          builds the SUMO intersection, vehicle types, routes
    sim/core.py             runs SUMO via TraCI/libsumo, safe signal changes, measurements, heatmaps
    sim/controllers.py      Manual, Fixed, Adaptive (PPO + logic layer)
    sim/env.py              Gymnasium environment for training
    sim/runner.py           live simulation thread, emergency priority, history
    video/detectors.py      YOLO11, helmet / plate models, OCR
    video/pipeline.py       tracking + incident rules + evidence
    routers/                REST API  (interactive docs at /docs)
  models/                   ppo_traffic.zip (+ your helmet.pt / plate.pt)
  data/                     database, uploads, evidence (created at runtime)
frontend/
  src/                      React + Recharts dashboard
  dist/                     pre-built dashboard served by the backend
```

### Technology

SUMO + TraCI/libsumo, PPO (Stable-Baselines3), YOLO11 + ByteTrack (Ultralytics), OpenCV,
EasyOCR, FastAPI, React, Recharts, PostgreSQL (SQLite fallback).

### Changing the dashboard

```bash
cd frontend
npm install
npm run dev        # http://localhost:5173, talks to the backend on :8000
npm run build      # refreshes frontend/dist
```

### Useful settings (`backend/.env`)

- `LEFT_HAND_TRAFFIC=true` – drive on the left (Pakistan, UK, India). Delete `backend/data/sumo`
  afterwards so the road network is rebuilt.
- `YOLO_WEIGHTS=yolo11s.pt` – a larger, more accurate detector.
- `SIM_AUTOSTART=false` – do not start the simulation with the server.

### Not included

- Login / user accounts: the dashboard is open to anyone who can reach the server. Put it behind
  a login or a private network before exposing it.
- Live camera streams: the video module works on uploaded recordings, as specified.
- One intersection only; a road network of several junctions would need multi-agent control.

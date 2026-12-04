"""Central configuration. Every value can be overridden with an environment
variable or a line in backend/.env (see .env.example)."""
import os
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
PROJECT_DIR = BACKEND_DIR.parent

_env_file = BACKEND_DIR / ".env"
if _env_file.exists():
    for _line in _env_file.read_text().splitlines():
        _line = _line.strip()
        if _line and not _line.startswith("#") and "=" in _line:
            _k, _v = _line.split("=", 1)
            os.environ.setdefault(_k.strip(), _v.strip())


def _bool(name: str, default: bool) -> bool:
    return os.environ.get(name, str(default)).strip().lower() in ("1", "true", "yes", "on")


DATA_DIR = Path(os.environ.get("DATA_DIR", BACKEND_DIR / "data"))
MODELS_DIR = Path(os.environ.get("MODELS_DIR", BACKEND_DIR / "models"))
UPLOAD_DIR = DATA_DIR / "uploads"
EVIDENCE_DIR = DATA_DIR / "evidence"
SUMO_DIR = DATA_DIR / "sumo"
for _d in (DATA_DIR, MODELS_DIR, UPLOAD_DIR, EVIDENCE_DIR, SUMO_DIR):
    _d.mkdir(parents=True, exist_ok=True)

# PostgreSQL in production / docker; falls back to a local SQLite file so the
# project runs with zero setup.
DATABASE_URL = os.environ.get("DATABASE_URL", f"sqlite:///{DATA_DIR / 'traffic.db'}")

# ---------------------------------------------------------------- simulation
SIM_AUTOSTART = _bool("SIM_AUTOSTART", True)
LEFT_HAND_TRAFFIC = _bool("LEFT_HAND_TRAFFIC", False)   # True for PK / UK / IN style roads
STEP_LENGTH = 0.5            # simulated seconds per SUMO step
ROAD_LENGTH = 200.0          # metres from the junction to each road end
YELLOW_TIME = 3.0
ALL_RED_TIME = 1.0
PPO_MODEL_PATH = MODELS_DIR / "ppo_traffic.zip"
SNAPSHOT_EVERY = 10.0        # simulated seconds between rows saved to the DB

# ------------------------------------------------------------ video analysis
YOLO_WEIGHTS = os.environ.get("YOLO_WEIGHTS", "yolo11n.pt")       # yolo11s.pt / yolo11m.pt = more accurate, slower
HELMET_WEIGHTS = MODELS_DIR / "helmet.pt"                         # optional custom model
PLATE_WEIGHTS = MODELS_DIR / "plate.pt"                           # optional custom model
ZERO_SHOT_WEIGHTS = os.environ.get("ZERO_SHOT_WEIGHTS", "yoloe-11s-seg.pt")
ENABLE_ZERO_SHOT = _bool("ENABLE_ZERO_SHOT", True)                # fallback when custom models are missing
ANALYSIS_FPS = float(os.environ.get("ANALYSIS_FPS", 8))           # frames analysed per video second
OCR_LANGS = os.environ.get("OCR_LANGS", "en").split(",")
CROWD_MIN_PEOPLE = int(os.environ.get("CROWD_MIN_PEOPLE", 8))
OBSTRUCTION_SECONDS = float(os.environ.get("OBSTRUCTION_SECONDS", 12))
CLIP_BEFORE = 3.0            # seconds of video kept before an incident
CLIP_AFTER = 4.0             # seconds kept after

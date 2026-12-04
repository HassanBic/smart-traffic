"""Train your own helmet or number-plate detector and plug it into the system.

    python train_custom_yolo.py helmet path/to/data.yaml
    python train_custom_yolo.py plate  path/to/data.yaml --epochs 80

data.yaml is a standard YOLO dataset file (Roboflow exports them directly:
choose the "YOLOv11" format). For the helmet model, name your classes so one
contains "helmet" (wearing) and the other "no helmet" / "without helmet" / "head".
The best weights are copied to models/helmet.pt or models/plate.pt and used
automatically for the next video.
"""
import argparse
import shutil
from pathlib import Path

from ultralytics import YOLO

from app.config import MODELS_DIR

if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("kind", choices=["helmet", "plate"])
    p.add_argument("data", help="path to the dataset's data.yaml")
    p.add_argument("--epochs", type=int, default=60)
    p.add_argument("--base", default="yolo11s.pt")
    p.add_argument("--imgsz", type=int, default=640)
    a = p.parse_args()
    result = YOLO(a.base).train(data=a.data, epochs=a.epochs, imgsz=a.imgsz, name=f"{a.kind}_detector")
    best = Path(result.save_dir) / "weights" / "best.pt"
    shutil.copy(best, MODELS_DIR / f"{a.kind}.pt")
    print(f"\nSaved {MODELS_DIR / (a.kind + '.pt')} - it will be used for the next video you analyse.")

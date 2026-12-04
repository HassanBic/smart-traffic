"""Model loading for the video module.

* Main detector  : YOLO11 (COCO) - people, cars, motorcycles, buses, trucks, bicycles.
* Helmet / plate : uses your custom weights when present (models/helmet.pt,
                   models/plate.pt). Without them it falls back to a zero-shot
                   open-vocabulary YOLOE model prompted with "helmet" / "license plate".
* Priority       : the same zero-shot YOLOE model checks each tracked car, bus and truck
  vehicles         for "ambulance" / "fire truck" ("police car" is only a decoy, see below).
* OCR            : EasyOCR.
"""
import os
import re
import threading

import cv2
import numpy as np

from ..config import (ENABLE_ZERO_SHOT, HELMET_WEIGHTS, MODELS_DIR, OCR_LANGS,
                      PLATE_WEIGHTS, YOLO_WEIGHTS, ZERO_SHOT_WEIGHTS)

# Zero-shot prompts. The index of each name is the class id YOLOE returns.
# "car", "truck" and "bus" are decoys: without them YOLOE labels ordinary vehicles as the
# closest priority class it was given (an ordinary car came back as "police car").
ZERO_NAMES = ["helmet", "license plate", "ambulance", "police car", "fire truck", "car", "truck", "bus"]
HELMET_ID, PLATE_ID = 0, 1
# Only ambulances and fire trucks are flagged. "police car" stays in the prompt list as a
# decoy only: in testing YOLOE called ordinary dark cars "police car" at 60-90% confidence.
PRIORITY_IDS = {2: "ambulance", 4: "fire"}   # same keys as the simulation's emergency types
PRIORITY_MIN_CONF = 0.5
# Zero-shot helmet scores: at or above HELMET_YES the rider wears one; below HELMET_NO
# there is clearly none; anything in between is "can't tell" and is not counted.
HELMET_YES, HELMET_NO = 0.25, 0.04

_lock = threading.Lock()
_aux = None
_ocr = None
_ocr_error = ""


def _in_models_dir(fn):
    """Ultralytics downloads weights into the working directory - keep them in models/."""
    cwd = os.getcwd()
    os.chdir(MODELS_DIR)
    try:
        return fn()
    finally:
        os.chdir(cwd)


def new_detector():
    """A fresh YOLO11 instance per video so ByteTrack IDs start clean."""
    from ultralytics import YOLO
    return _in_models_dir(lambda: YOLO(YOLO_WEIGHTS))


class AuxDetector:
    def __init__(self):
        from ultralytics import YOLO
        self.helmet_model = YOLO(str(HELMET_WEIGHTS)) if HELMET_WEIGHTS.exists() else None
        self.plate_model = YOLO(str(PLATE_WEIGHTS)) if PLATE_WEIGHTS.exists() else None
        self.zero, self.zero_error = None, ""
        if ENABLE_ZERO_SHOT:     # also needed for priority vehicles, which have no custom model
            try:
                def load():
                    from ultralytics import YOLOE
                    m = YOLOE(ZERO_SHOT_WEIGHTS)
                    m.set_classes(ZERO_NAMES, m.get_text_pe(ZERO_NAMES))
                    return m
                self.zero = _in_models_dir(load)
            except Exception as exc:
                self.zero_error = str(exc)[:200]
        self.helmet_method = "custom" if self.helmet_model else "zero-shot" if self.zero else "unavailable"
        self.plate_method = "custom" if self.plate_model else "zero-shot" if self.zero else "ocr-only"
        self.priority_method = "zero-shot" if self.zero else "unavailable"

    def helmet(self, crop):
        """Returns (wearing_helmet, confidence) or (None, 0) when it cannot tell."""
        if crop.size == 0:
            return None, 0.0
        if self.helmet_model is not None:
            r = self.helmet_model.predict(crop, verbose=False, conf=0.3)[0]
            best = (None, 0.0)
            for cls, conf in zip(r.boxes.cls.tolist(), r.boxes.conf.tolist()):
                name = str(r.names[int(cls)]).lower()
                if "helmet" not in name and "head" not in name:
                    continue                      # e.g. "rider", "plate" classes in the same model
                negative = "helmet" not in name or any(k in name for k in ("no", "without", "non"))
                if conf > best[1]:
                    best = (not negative, conf)
            return best
        if self.zero is not None:
            r = self.zero.predict(crop, verbose=False, conf=0.02)[0]
            best = max([c for k, c in zip(r.boxes.cls.tolist(), r.boxes.conf.tolist()) if int(k) == HELMET_ID],
                       default=0.0)
            if best >= HELMET_YES:
                return True, best
            if best < HELMET_NO:
                return False, 0.6
            return None, 0.0                     # unsure: a weak match is not evidence either way
        return None, 0.0

    def priority(self, crop):
        """Is this vehicle crop an ambulance / fire truck?
        Returns (type, confidence) or (None, 0). The match must cover most of the
        crop, so a logo or a small vehicle in the background does not count."""
        if self.zero is None or crop.size == 0:
            return None, 0.0
        h, w = crop.shape[:2]
        r = self.zero.predict(crop, verbose=False, conf=0.3)[0]
        best_k, best_c = None, 0.0     # strongest large vehicle box, decoys included
        for (x1, y1, x2, y2), k, c in zip(r.boxes.xyxy.tolist(), r.boxes.cls.tolist(), r.boxes.conf.tolist()):
            if int(k) >= 2 and (x2 - x1) * (y2 - y1) >= 0.4 * w * h and c > best_c:
                best_k, best_c = int(k), c
        kind = PRIORITY_IDS.get(best_k)   # None when an ordinary car/truck/bus (or "police car") won
        return (kind, best_c) if kind and best_c >= PRIORITY_MIN_CONF else (None, 0.0)

    def plates(self, crop):
        """Returns plate boxes [(x1, y1, x2, y2, conf)] inside a vehicle crop."""
        if crop.size == 0:
            return []
        if self.plate_model is not None:
            r = self.plate_model.predict(crop, verbose=False, conf=0.3)[0]
            return [(*map(int, b), c) for b, c in zip(r.boxes.xyxy.tolist(), r.boxes.conf.tolist())]
        if self.zero is not None:
            r = self.zero.predict(crop, verbose=False, conf=0.15)[0]
            return [(*map(int, b), c) for b, k, c in
                    zip(r.boxes.xyxy.tolist(), r.boxes.cls.tolist(), r.boxes.conf.tolist()) if int(k) == PLATE_ID]
        return []


def get_aux():
    global _aux
    with _lock:
        if _aux is None:
            _aux = AuxDetector()
        return _aux


def get_ocr():
    global _ocr, _ocr_error
    with _lock:
        if _ocr is None and not _ocr_error:
            try:
                import easyocr
                _ocr = easyocr.Reader(OCR_LANGS, gpu=_has_gpu(), verbose=False)
            except Exception as exc:
                _ocr_error = str(exc)[:200]
        return _ocr


def _has_gpu():
    try:
        import torch
        return torch.cuda.is_available()
    except Exception:
        return False


def read_plate(img):
    """OCR a plate crop. Returns (text, confidence) or ("", 0)."""
    reader = get_ocr()
    if reader is None or img.size == 0:
        return "", 0.0
    h, w = img.shape[:2]
    if h < 64:                                   # small plates read better enlarged
        scale = 64 / h
        img = cv2.resize(img, (int(w * scale), 64), interpolation=cv2.INTER_CUBIC)
    try:
        out = reader.readtext(img, allowlist="ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-", detail=1, paragraph=False)
    except Exception:
        return "", 0.0
    out = [o for o in out if o[2] >= 0.2]
    if not out:
        return "", 0.0
    out.sort(key=lambda o: (round(min(p[1] for p in o[0]) / 25), min(p[0] for p in o[0])))
    text = re.sub(r"[^A-Z0-9]", "", "".join(o[1].upper() for o in out))
    conf = float(np.mean([o[2] for o in out]))
    if 4 <= len(text) <= 12 and any(ch.isdigit() for ch in text):   # 12: some plates carry a second line
        return text, conf
    return "", 0.0


def capabilities():
    """What the installed models can do - shown on the Video Analysis page."""
    try:
        import ultralytics  # noqa: F401
    except ImportError:
        return {"ready": False, "message": "Ultralytics is not installed. Run: pip install -r requirements.txt"}
    helmet = "custom model" if HELMET_WEIGHTS.exists() else "zero-shot (lower accuracy)" if ENABLE_ZERO_SHOT else "disabled"
    plate = "custom model" if PLATE_WEIGHTS.exists() else "zero-shot (lower accuracy)" if ENABLE_ZERO_SHOT else "OCR only"
    priority = ("flashing blue lights + zero-shot ambulance / fire truck (needs review)" if ENABLE_ZERO_SHOT
                else "flashing blue lights (needs review)")
    if _aux is not None and _aux.zero is None and _aux.zero_error:
        helmet = helmet if HELMET_WEIGHTS.exists() else f"unavailable ({_aux.zero_error})"
        priority = "flashing blue lights (needs review)"
    return {"ready": True, "detector": YOLO_WEIGHTS, "tracker": "ByteTrack", "helmet": helmet, "plate": plate,
            "priority": priority,
            "ocr": f"unavailable ({_ocr_error})" if _ocr_error else "EasyOCR", "gpu": _has_gpu()}

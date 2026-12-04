"""Analyses an uploaded road video: YOLO11 detection + ByteTrack tracking, then
rule-based reasoning on the tracks to raise incidents with image / clip evidence.

Detected automatically:
  no_helmet       rider on a motorcycle without a helmet
  crowd           many people gathered
  crowd_blockage  a crowd standing on the road / holding up vehicles
  obstruction     a vehicle that stopped and stays put while traffic keeps moving
  accident        vehicles that collide (overlap) and stop abruptly      [possible]
  fight           people in close contact with violent motion            [possible]
  priority_vehicle  an emergency vehicle: flashing blue lights, or an ambulance /
                    fire truck recognised by the zero-shot model        [needs review]
Plus a captured image of every tracked vehicle and its number plate when readable.
"""
import queue
import threading
import time
from collections import Counter, deque
from pathlib import Path

import cv2
import numpy as np

from ..config import (ANALYSIS_FPS, CLIP_AFTER, CLIP_BEFORE, CROWD_MIN_PEOPLE,
                      EVIDENCE_DIR, OBSTRUCTION_SECONDS, UPLOAD_DIR)
from ..db import Incident, SessionLocal, VehicleRecord, Video
from . import detectors

PERSON = 0
VEHICLES = {1: "bicycle", 2: "car", 3: "motorcycle", 5: "bus", 7: "truck"}
COLORS = {"no_helmet": (0, 140, 255), "crowd": (255, 200, 0), "crowd_blockage": (0, 215, 255),
          "obstruction": (0, 255, 255), "accident": (0, 0, 255), "fight": (255, 0, 255),
          "priority_vehicle": (255, 120, 0)}
PRIORITY_KINDS = {"car", "bus", "truck"}
PRIORITY_MAX_CHECKS = 6      # zero-shot looks per vehicle (each costs one YOLOE pass)
PRIORITY_MIN_HITS = 2        # matches of the same type needed before raising an incident
# Flashing-lights check: count bright, saturated blue pixels in the top 70% of each car /
# bus / truck box on every analysed frame. A light counts as "on" at >= 40% of its recent
# peak and "off" at <= 10%, so blue paint (which only brightens and dims slowly as the car
# moves) never qualifies; real beacons drop to almost nothing between flashes.
# When the same pulses show on several vehicles at once (light spilling onto them, often
# at night), one scene alert is raised instead of blaming one car. Tested on 2 clips with
# ambulances (both caught) and 4 normal-traffic clips (no false alerts).
LIGHT_WINDOW = 24            # analysed frames looked at (~3 s at 8 fps)
LIGHT_MIN_PX = 20            # coloured pixels for a light to count as "on" (or 0.1% of the box)
LIGHT_MIN_ON, LIGHT_MIN_OFF, LIGHT_MIN_SWITCHES = 3, 2, 4
LIGHT_COOLDOWN = 10          # seconds; the same vehicle re-tracked is not reported again
ZERO_SHOT_MIN_RIDER_PX = 200 # zero-shot helmet check skips riders shorter than this (head too small to judge)
FIGHT_MOTION = 0.07          # mean frame difference (0-1) that counts as violent motion
MAX_OPEN_CLIPS = 3


def iou(a, b):
    x1, y1, x2, y2 = max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])
    inter = max(0, x2 - x1) * max(0, y2 - y1)
    union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / union if union > 0 else 0.0


class Track:
    def __init__(self, tid, t):
        self.id, self.first, self.last = tid, t, t
        self.votes = Counter()
        self.hist = deque(maxlen=400)       # (t, cx, cy, h)
        self.box = (0, 0, 0, 0)
        self.n = 0
        self.best_crop, self.best_score = None, 0.0
        self.plate, self.plate_conf, self.plate_img = "", 0.0, None
        self.ocr_tries, self.ocr_area = 0, 0.0
        self.helmet_yes = self.helmet_no = 0
        self.helmet_img = None
        self.priority_votes, self.priority_conf = Counter(), {}
        self.priority_checks, self.priority_area = 0, 0.0
        self.lights = deque(maxlen=LIGHT_WINDOW)     # (t, blue pixels, very bright blue pixels, box area)
        self.flags = set()
        self.max_speed = 0.0
        self.incident_ids = []

    @property
    def kind(self):
        return self.votes.most_common(1)[0][0]

    def update(self, t, box, cls):
        self.last, self.box = t, box
        self.n += 1
        self.votes[cls] += 1
        self.hist.append((t, (box[0] + box[2]) / 2, (box[1] + box[3]) / 2, max(box[3] - box[1], 1)))
        self.max_speed = max(self.max_speed, self.speed(t))

    def speed(self, t, window=1.0, at=None):
        """Movement in 'own heights per second' - works at any camera distance."""
        at = t if at is None else at
        pts = [p for p in self.hist if at - window <= p[0] <= at]
        if len(pts) < 2 or pts[-1][0] - pts[0][0] < 0.2:
            return 0.0
        d = np.hypot(pts[-1][1] - pts[0][1], pts[-1][2] - pts[0][2])
        return d / pts[-1][3] / (pts[-1][0] - pts[0][0])

    def still_for(self, t):
        """Seconds the track has stayed within a small radius."""
        _, cx, cy, h = self.hist[-1]
        since = t
        for p in reversed(self.hist):
            if np.hypot(p[1] - cx, p[2] - cy) > 0.2 * h:
                break
            since = p[0]
        return t - since


class Analyzer:
    def __init__(self, video_id):
        self.video_id = video_id
        self.out_dir = EVIDENCE_DIR / str(video_id)
        self.out_dir.mkdir(parents=True, exist_ok=True)
        self.rel = f"evidence/{video_id}"
        self.tracks = {}
        self.incident_n = 0
        self.incident_counts = Counter()
        self.vehicle_counts = Counter()
        self.plates_read = 0
        self.peak_people = 0
        self.buffer = deque()                # (t, small frame) for pre-incident video
        self.clips = []                      # open evidence clip writers
        self.prev_gray = None
        self.last_light = -1e9
        self.crowd_since, self.crowd_last, self.crowd_flag, self.block_flag = None, -99, False, False
        self.crash_candidates, self.crash_done = {}, set()
        self.fight_since, self.fight_cool = {}, -99
        self.road = np.zeros((36, 64), np.float32)   # where vehicles drive (learned from tracks)

    # -------------------------------------------------------------- evidence
    def _save(self, name, img):
        cv2.imwrite(str(self.out_dir / name), img, [cv2.IMWRITE_JPEG_QUALITY, 88])
        return f"{self.rel}/{name}"

    def _small(self, frame):
        h, w = frame.shape[:2]
        s = min(1.0, 854 / w)
        nw, nh = int(w * s) // 2 * 2, int(h * s) // 2 * 2
        return cv2.resize(frame, (nw, nh)) if (nw, nh) != (w, h) else frame

    def _open_clip(self, name, t):
        if len(self.clips) >= MAX_OPEN_CLIPS:
            return ""
        try:
            import imageio
            writer = imageio.get_writer(str(self.out_dir / name), fps=self.out_fps, codec="libx264",
                                        quality=6, macro_block_size=2)
            for _, f in self.buffer:
                writer.append_data(f[:, :, ::-1])
            self.clips.append({"writer": writer, "until": t + CLIP_AFTER})
            return f"{self.rel}/{name}"
        except Exception:
            return ""

    def _feed_clips(self, t, small, force_close=False):
        for clip in list(self.clips):
            if not force_close:
                clip["writer"].append_data(small[:, :, ::-1])
            if force_close or t >= clip["until"]:
                clip["writer"].close()
                self.clips.remove(clip)

    def incident(self, db, kind, t, frame, boxes, conf, track=None, details=None):
        self.incident_n += 1
        self.incident_counts[kind] += 1
        img = frame.copy()
        color = COLORS[kind]
        for b in boxes:
            cv2.rectangle(img, (int(b[0]), int(b[1])), (int(b[2]), int(b[3])), color, 3)
        label = f"{kind.replace('_', ' ').upper()}  {t:.1f}s"
        cv2.rectangle(img, (0, 0), (12 + 13 * len(label), 34), color, -1)
        cv2.putText(img, label, (6, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 0, 0), 2)
        base = f"inc_{self.incident_n:04d}_{kind}"
        row = Incident(video_id=self.video_id, type=kind, timestamp=round(t, 2), confidence=round(float(conf), 2),
                       track_id=track.id if track else None, plate_text=track.plate if track else "",
                       image=self._save(base + ".jpg", img), clip=self._open_clip(base + ".mp4", t),
                       details=details or {})
        db.add(row)
        db.commit()
        if track:
            track.incident_ids.append(row.id)

    # ------------------------------------------------------------------ rules
    def check_helmets(self, db, t, frame, motos, people, aux):
        if aux.helmet_method == "unavailable":
            return
        H, W = frame.shape[:2]
        for m in motos:
            if "helmet" in m.flags or m.helmet_yes + m.helmet_no >= 10:
                continue
            mb = m.box
            riders = [p for p in people if p.box[3] - p.box[1] >= 50 and iou(p.box, mb) > 0.08
                      and mb[0] - 0.1 * (mb[2] - mb[0]) <= (p.box[0] + p.box[2]) / 2 <= mb[2] + 0.1 * (mb[2] - mb[0])
                      and p.box[1] < mb[1] + 0.5 * (mb[3] - mb[1])]
            if not riders:
                continue
            rider = min(riders, key=lambda p: p.box[1])
            rb = rider.box
            if aux.helmet_method != "custom" and rb[3] - rb[1] < ZERO_SHOT_MIN_RIDER_PX:
                continue                            # too far away for zero-shot to judge
            if aux.helmet_method == "custom":       # custom models are trained on the whole rider
                x1, y1, x2, y2 = min(rb[0], mb[0]), min(rb[1], mb[1]), max(rb[2], mb[2]), max(rb[3], mb[3])
            else:                                   # zero-shot: look at the head and shoulders
                hh = rb[3] - rb[1]
                x1, x2 = rb[0] - 0.1 * (rb[2] - rb[0]), rb[2] + 0.1 * (rb[2] - rb[0])
                y1, y2 = rb[1] - 0.08 * hh, rb[1] + 0.45 * hh
            x1, y1, x2, y2 = int(max(0, x1)), int(max(0, y1)), int(min(W, x2)), int(min(H, y2))
            wearing, conf = aux.helmet(frame[y1:y2, x1:x2])
            if wearing is None:
                continue
            if wearing:
                m.helmet_yes += 1
            else:
                m.helmet_no += 1
                m.helmet_img = (frame.copy(), (min(rb[0], mb[0]), min(rb[1], mb[1]), max(rb[2], mb[2]), max(rb[3], mb[3])))
            total = m.helmet_yes + m.helmet_no
            if total >= 4 and m.helmet_no / total >= 0.75 and m.helmet_img is not None:
                m.flags.add("helmet")
                img, box = m.helmet_img
                self.incident(db, "no_helmet", t, img, [box], m.helmet_no / total, m,
                              {"method": aux.helmet_method, "checks": total, "without_helmet": m.helmet_no})
                m.helmet_img = None

    def check_plate(self, t, frame, v, aux):
        x1, y1, x2, y2 = (int(max(0, c)) for c in v.box)
        area = (x2 - x1) * (y2 - y1)
        if v.ocr_tries >= 4 or area < 5000 or area < v.ocr_area * 1.3 or v.plate_conf >= 0.85:
            return
        v.ocr_tries, v.ocr_area = v.ocr_tries + 1, area
        crop = frame[y1:y2, x1:x2]
        candidates = sorted(aux.plates(crop), key=lambda b: -b[4])[:1]
        if candidates:
            px1, py1, px2, py2, _ = candidates[0]
            pad = 4
            regions = [crop[max(0, py1 - pad):py2 + pad, max(0, px1 - pad):px2 + pad]]
        elif aux.plate_method == "ocr-only":
            regions = [crop[int(crop.shape[0] * 0.4):]]
        else:
            regions = []
        for region in regions:
            text, conf = detectors.read_plate(region)
            if text and conf > v.plate_conf:
                v.plate, v.plate_conf, v.plate_img = text, conf, region.copy()

    def check_lights(self, db, t, frame, vehicles):
        """Flag emergency vehicles by their flashing blue lights (see LIGHT_* above)."""
        H, W = frame.shape[:2]
        watched = []
        for v in vehicles:
            if v.kind not in PRIORITY_KINDS:
                continue
            x1, y1, x2, y2 = (int(max(0, c)) for c in v.box)
            x2, y2 = min(W, x2), min(H, y2)
            area = (x2 - x1) * (y2 - y1)
            if area < 1500:
                continue
            h = cv2.cvtColor(frame[y1:y1 + int(0.7 * (y2 - y1)), x1:x2], cv2.COLOR_BGR2HSV)
            blue = (h[..., 0] >= 95) & (h[..., 0] <= 130)
            v.lights.append((t, int(np.count_nonzero(blue & (h[..., 1] >= 120) & (h[..., 2] >= 170))),
                             int(np.count_nonzero(blue & (h[..., 1] >= 100) & (h[..., 2] >= 235))), area))
            watched.append(v)
        if t - self.last_light < LIGHT_COOLDOWN:
            return

        def pattern(v):
            counts = [c for _, c, _, _ in v.lights]
            need, peak = max(LIGHT_MIN_PX, 0.001 * v.lights[-1][3]), max(counts)
            if peak < need:
                return set(), False
            states = [1 if c >= max(need, 0.4 * peak) else 0 if c <= 0.1 * peak else None for c in counts]
            seq = [s for s in states if s is not None]
            switches = sum(a != b for a, b in zip(seq, seq[1:]))
            on = {tt for (tt, *_), s in zip(v.lights, states) if s == 1}
            return on, seq.count(1) >= LIGHT_MIN_ON and seq.count(0) >= LIGHT_MIN_OFF and switches >= LIGHT_MIN_SWITCHES

        info = {v.id: pattern(v) for v in watched}
        cands = [v for v in watched if info[v.id][1] and "priority" not in v.flags]
        if not cands:
            return
        best = max(cands, key=lambda v: max(c for _, _, c, _ in v.lights) / v.lights[-1][3])
        on = info[best.id][0]
        synced = [v for v in watched if v is not best and iou(v.box, best.box) < 0.5 and len(info[v.id][0]) >= 2
                  and len(info[v.id][0] & on) >= 0.5 * min(len(info[v.id][0]), len(on))]
        lit = len(on)
        self.last_light = t
        for v in [best, *synced]:
            v.flags.add("priority")
        if synced:
            self.incident(db, "priority_vehicle", t, frame, [best.box] + [v.box for v in synced], 0.6, None,
                          {"vehicle": "emergency (flashing blue lights in view)",
                           "note": "the flashing light falls on several vehicles at once, so the emergency "
                                   "vehicle itself may be out of view or not boxed; check the clip",
                           "vehicles_lit": len(synced) + 1, "method": "flashing-lights check"})
        else:
            self.incident(db, "priority_vehicle", t, frame, [best.box], 0.75, best,
                          {"vehicle": "emergency (flashing blue lights)", "detected_as": best.kind,
                           "frames_lit": f"{lit} of {len(best.lights)}", "method": "flashing-lights check"})

    def check_priority(self, db, t, frame, v, aux):
        """Flag ambulances / fire trucks. Each vehicle is looked at a few times as it gets
        bigger in view; one type must match at least twice and in at least half the looks."""
        if (aux.priority_method == "unavailable" or v.kind not in PRIORITY_KINDS
                or "priority" in v.flags or v.priority_checks >= PRIORITY_MAX_CHECKS):
            return
        x1, y1, x2, y2 = (int(max(0, c)) for c in v.box)
        area = (x2 - x1) * (y2 - y1)
        if area < 3000 or area < v.priority_area * 1.2:
            return
        v.priority_checks, v.priority_area = v.priority_checks + 1, area
        kind, conf = aux.priority(frame[y1:y2, x1:x2])
        if kind is None:
            return
        v.priority_votes[kind] += 1
        v.priority_conf[kind] = max(conf, v.priority_conf.get(kind, 0.0))
        if v.priority_votes[kind] >= PRIORITY_MIN_HITS and v.priority_votes[kind] * 2 >= v.priority_checks:
            v.flags.add("priority")
            self.incident(db, "priority_vehicle", t, frame, [v.box], v.priority_conf[kind], v,
                          {"vehicle": kind, "detected_as": v.kind, "matches": v.priority_votes[kind],
                           "checks": v.priority_checks, "method": aux.priority_method})

    def check_obstruction(self, db, t, frame, vehicles):
        moving = sum(1 for v in vehicles if v.speed(t) > 0.5)
        for v in vehicles:
            if "obstruction" in v.flags or v.kind == "bicycle" or v.max_speed < 0.5:
                continue
            still = v.still_for(t)
            if still >= OBSTRUCTION_SECONDS and moving >= 1:
                v.flags.add("obstruction")
                self.incident(db, "obstruction", t, frame, [v.box], min(0.5 + still / 60, 0.95), v,
                              {"vehicle": v.kind, "stationary_seconds": round(still, 1)})

    def check_accident(self, db, t, frame, vehicles):
        live = {}
        for i, a in enumerate(vehicles):
            for b in vehicles[i + 1:]:
                if {a.kind, b.kind} == {"bicycle"}:
                    continue
                key = (a.id, b.id)
                if key in self.crash_done or iou(a.box, b.box) < 0.2:
                    continue
                live[key] = (a, b)
                if key not in self.crash_candidates:
                    sudden = any(v.speed(t, 0.7, at=t - 0.8) > 1.0 and v.speed(t, 0.6) < 0.3 for v in (a, b))
                    if sudden:
                        self.crash_candidates[key] = t
        for key, t0 in list(self.crash_candidates.items()):
            if key not in live or t - t0 > 8:
                del self.crash_candidates[key]
                continue
            a, b = live[key]
            if t - t0 >= 2.5 and a.speed(t) < 0.2 and b.speed(t) < 0.2:
                self.crash_done.add(key)
                del self.crash_candidates[key]
                self.incident(db, "accident", t, frame, [a.box, b.box], 0.6, a,
                              {"vehicles": [a.kind, b.kind], "note": "possible collision - please review"})

    def check_crowd(self, db, t, frame, people, vehicles):
        n = len(people)
        self.peak_people = max(self.peak_people, n)
        H, W = frame.shape[:2]
        for v in vehicles:                    # learn where the road is
            if v.speed(t) > 0.3:
                i, j = int((v.box[0] + v.box[2]) / 2 / W * 64), int(v.box[3] / H * 36)
                self.road[min(j, 35), min(i, 63)] += 1
        if n < CROWD_MIN_PEOPLE:
            if t - self.crowd_last > 5:
                self.crowd_since, self.crowd_flag, self.block_flag = None, False, False
            return
        self.crowd_last = t
        if self.crowd_since is None:
            self.crowd_since = t
        boxes = np.array([p.box for p in people])
        region = (boxes[:, 0].min(), boxes[:, 1].min(), boxes[:, 2].max(), boxes[:, 3].max())
        if not self.crowd_flag and t - self.crowd_since >= 2:
            self.crowd_flag = True
            self.incident(db, "crowd", t, frame, [region], min(0.5 + n / 40, 0.95), None, {"people": n})
        if self.crowd_flag and not self.block_flag and t - self.crowd_since >= 4:
            road = cv2.dilate((self.road > 0).astype(np.uint8), np.ones((3, 3), np.uint8))
            on_road = sum(1 for p in people
                          if road[min(int(p.box[3] / H * 36), 35), min(int((p.box[0] + p.box[2]) / 2 / W * 64), 63)])
            pad = 0.15 * (region[2] - region[0])
            stuck = [v for v in vehicles if v.still_for(t) >= 3 and v.max_speed > 0.3
                     and region[0] - pad <= (v.box[0] + v.box[2]) / 2 <= region[2] + pad
                     and region[1] - pad <= (v.box[1] + v.box[3]) / 2 <= region[3] + pad]
            if (self.road.sum() > 20 and on_road / n >= 0.5) or len(stuck) >= 2:
                self.block_flag = True
                self.incident(db, "crowd_blockage", t, frame, [region] + [v.box for v in stuck], 0.7, None,
                              {"people": n, "people_on_road": on_road, "vehicles_held_up": len(stuck)})

    def check_fight(self, db, t, frame, people, gray):
        if self.prev_gray is None or t - self.fight_cool < 10:
            return
        diff = cv2.absdiff(gray, self.prev_gray).astype(np.float32) / 255.0
        sy, sx = gray.shape[0] / frame.shape[0], gray.shape[1] / frame.shape[1]
        seen = set()
        for i, a in enumerate(people):
            for b in people[i + 1:]:
                ha = a.box[3] - a.box[1]
                gap = max(a.box[0], b.box[0]) - min(a.box[2], b.box[2])
                if ha < 60 or gap > 0.15 * ha or abs(a.box[3] - b.box[3]) > 0.4 * ha:
                    continue
                x1, y1 = min(a.box[0], b.box[0]), min(a.box[1], b.box[1])
                x2, y2 = max(a.box[2], b.box[2]), max(a.box[3], b.box[3])
                patch = diff[int(y1 * sy):int(y2 * sy) + 1, int(x1 * sx):int(x2 * sx) + 1]
                violent = patch.size and float(patch.mean()) > FIGHT_MOTION
                staying = a.speed(t) < 0.6 and b.speed(t) < 0.6     # walking past is not a fight
                key = (a.id, b.id)
                if violent and staying:
                    seen.add(key)
                    self.fight_since.setdefault(key, t)
                    if t - self.fight_since[key] >= 2.0:
                        self.fight_cool = t
                        self.fight_since.clear()
                        self.incident(db, "fight", t, frame, [(x1, y1, x2, y2)], 0.55, None,
                                      {"people_involved": 2, "note": "possible fight - please review"})
                        return
        for key in list(self.fight_since):
            if key not in seen and t - self.fight_since[key] > 1.0:
                del self.fight_since[key]

    # --------------------------------------------------------------- tracks
    def finalize_track(self, db, tr):
        if tr.kind == "person" or tr.n < 3 or tr.best_crop is None:
            return
        self.vehicle_counts[tr.kind] += 1
        image = self._save(f"veh_{tr.id:05d}.jpg", tr.best_crop)
        plate_image = self._save(f"plate_{tr.id:05d}.jpg", tr.plate_img) if tr.plate_img is not None else ""
        if tr.plate:
            self.plates_read += 1
        db.add(VehicleRecord(video_id=self.video_id, track_id=tr.id, vehicle_type=tr.kind,
                             first_seen=round(tr.first, 2), last_seen=round(tr.last, 2), image=image,
                             plate_text=tr.plate, plate_confidence=round(tr.plate_conf, 2), plate_image=plate_image))
        if tr.plate and tr.incident_ids:
            db.query(Incident).filter(Incident.id.in_(tr.incident_ids)).update(
                {"plate_text": tr.plate}, synchronize_session=False)
        db.commit()

    # ------------------------------------------------------------------ main
    def run(self, db, video):
        started = time.time()
        path = UPLOAD_DIR / video.stored_name
        cap = cv2.VideoCapture(str(path))
        if not cap.isOpened():
            raise RuntimeError("This file could not be opened as a video.")
        fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
        if not 1 <= fps <= 240:
            fps = 25.0
        total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) or 1
        video.fps, video.duration = fps, total / fps
        video.width, video.height = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)), int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        db.commit()

        stride = max(1, round(fps / ANALYSIS_FPS))
        self.out_fps = fps / stride
        model = detectors.new_detector()
        aux = detectors.get_aux()
        idx, last_progress = -1, 0.0
        while True:
            ok, frame = cap.read()
            if not ok:
                break
            idx += 1
            if idx % stride:
                continue
            t = idx / fps
            res = model.track(frame, persist=True, tracker="bytetrack.yaml", classes=[PERSON, *VEHICLES],
                              conf=0.25, verbose=False)[0]
            H, W = frame.shape[:2]
            present = []
            if res.boxes.id is not None:
                for box, tid, cls, conf in zip(res.boxes.xyxy.tolist(), res.boxes.id.int().tolist(),
                                               res.boxes.cls.int().tolist(), res.boxes.conf.tolist()):
                    tr = self.tracks.get(tid) or self.tracks.setdefault(tid, Track(tid, t))
                    tr.update(t, tuple(box), "person" if cls == PERSON else VEHICLES[cls])
                    present.append(tr)
                    if cls != PERSON:
                        x1, y1, x2, y2 = int(max(0, box[0])), int(max(0, box[1])), int(min(W, box[2])), int(min(H, box[3]))
                        score = (x2 - x1) * (y2 - y1) * conf
                        edge = x1 <= 2 or y1 <= 2 or x2 >= W - 2 or y2 >= H - 2     # prefer fully visible
                        if score * (0.5 if edge else 1) > tr.best_score * 1.15:
                            tr.best_score, tr.best_crop = score * (0.5 if edge else 1), frame[y1:y2, x1:x2].copy()
            people = [p for p in present if p.kind == "person"]
            vehicles = [v for v in present if v.kind != "person"]
            motos = [v for v in vehicles if v.kind == "motorcycle"]
            # A rider is a person, not a pedestrian - keep them out of crowd / fight logic.
            pedestrians = [p for p in people if not any(iou(p.box, m.box) > 0.15 for m in motos)]

            small = self._small(frame)
            gray = cv2.cvtColor(cv2.resize(frame, (320, max(2, int(320 * H / W)))), cv2.COLOR_BGR2GRAY)
            self._feed_clips(t, small)
            self.buffer.append((t, small))
            while self.buffer and t - self.buffer[0][0] > CLIP_BEFORE:
                self.buffer.popleft()
            self.check_helmets(db, t, frame, motos, people, aux)
            for v in vehicles:
                if v.kind != "bicycle":
                    self.check_plate(t, frame, v, aux)
                self.check_priority(db, t, frame, v, aux)
            self.check_lights(db, t, frame, vehicles)
            self.check_obstruction(db, t, frame, vehicles)
            self.check_accident(db, t, frame, vehicles)
            self.check_crowd(db, t, frame, pedestrians, vehicles)
            self.check_fight(db, t, frame, pedestrians, gray)
            self.prev_gray = gray

            for tid in [k for k, tr in self.tracks.items() if t - tr.last > 4]:     # tracks that left
                self.finalize_track(db, self.tracks.pop(tid))
            if time.time() - last_progress > 1:
                last_progress = time.time()
                video.progress = round(min(idx / total, 0.99), 3)
                db.commit()
        cap.release()
        self._feed_clips(0, None, force_close=True)
        for tr in self.tracks.values():
            self.finalize_track(db, tr)
        video.summary = {"vehicles": dict(self.vehicle_counts), "incidents": dict(self.incident_counts),
                         "plates_read": self.plates_read, "peak_people": self.peak_people,
                         "processing_seconds": round(time.time() - started, 1),
                         "frames_analysed": idx // stride + 1,
                         "helmet_method": aux.helmet_method, "plate_method": aux.plate_method,
                         "priority_method": "flashing lights + " + aux.priority_method if aux.priority_method != "unavailable" else "flashing lights"}


# ------------------------------------------------------------ job queue
_jobs = queue.Queue()
_worker = None


def clear_results(db, video_id):
    db.query(Incident).filter(Incident.video_id == video_id).delete()
    db.query(VehicleRecord).filter(VehicleRecord.video_id == video_id).delete()
    db.commit()
    folder = EVIDENCE_DIR / str(video_id)
    if folder.exists():
        for f in folder.iterdir():
            f.unlink(missing_ok=True)


def _work():
    while True:
        video_id = _jobs.get()
        with SessionLocal() as db:
            video = db.get(Video, video_id)
            if video is None or video.status != "queued":
                continue
            video.status, video.progress, video.error = "processing", 0, ""
            db.commit()
            try:
                clear_results(db, video_id)
                Analyzer(video_id).run(db, video)
                video.status, video.progress = "done", 1.0
            except Exception as exc:
                db.rollback()
                video = db.get(Video, video_id)
                video.status, video.error = "failed", str(exc)[:500]
            db.commit()


def enqueue(video_id):
    global _worker
    if _worker is None or not _worker.is_alive():
        _worker = threading.Thread(target=_work, name="video-analysis", daemon=True)
        _worker.start()
    _jobs.put(video_id)


def requeue_unfinished():
    """Called at startup: resume videos that were waiting when the server stopped."""
    with SessionLocal() as db:
        for v in db.query(Video).filter(Video.status.in_(["queued", "processing"])).all():
            v.status = "queued"
            db.commit()
            enqueue(v.id)

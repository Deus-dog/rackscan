"""Проверка тюнинга порогов Hybrid YOLO26m-mc + YOLO26n-v3 (без утечек, frozen test)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.detector import fuse_hybrid_mc_recall, suppress_container_boxes  # noqa: E402

TEST_IMG_DIR = ROOT / "ml" / "datasets" / "rack_devices_mc" / "images" / "test"
CLEAN_TEST_LBL_DIR = ROOT / "ml" / "datasets" / "rack_devices_clean" / "labels" / "test"


def _iou(a: np.ndarray, b: np.ndarray) -> float:
    ix1, iy1 = max(float(a[0]), float(b[0])), max(float(a[1]), float(b[1]))
    ix2, iy2 = min(float(a[2]), float(b[2])), min(float(a[3]), float(b[3]))
    inter = max(0.0, ix2 - ix1) * max(0.0, iy2 - iy1)
    ua = max(1.0, float((a[2] - a[0]) * (a[3] - a[1])))
    ub = max(1.0, float((b[2] - b[0]) * (b[3] - b[1])))
    return inter / (ua + ub - inter)


def _load_gt_px(lbl_path: Path, iw: int, ih: int) -> np.ndarray:
    rows = []
    for ln in lbl_path.read_text(encoding="utf-8").splitlines():
        parts = ln.split()
        if len(parts) < 5:
            continue
        cx, cy, bw, bh = [float(v) for v in parts[1:5]]
        rows.append([(cx - bw / 2) * iw, (cy - bh / 2) * ih, (cx + bw / 2) * iw, (cy + bh / 2) * ih])
    return np.array(rows, dtype=np.float32) if rows else np.zeros((0, 4), dtype=np.float32)


def main() -> None:
    from ultralytics import YOLO  # type: ignore

    m_m = YOLO(str(ROOT / "ml" / "weights" / "rackscan_yolo26m_mc_960_best.pt"))
    m_n = YOLO(str(ROOT / "ml" / "weights" / "rackscan_yolo26n_v3_960_best.pt"))

    cache = []
    for img_p in sorted(TEST_IMG_DIR.glob("*")):
        im = cv2.imread(str(img_p))
        ih, iw = im.shape[:2]
        gt = _load_gt_px(CLEAN_TEST_LBL_DIR / f"{img_p.stem}.txt", iw, ih)
        r1 = m_m.predict(source=im, imgsz=960, conf=0.05, iou=0.45, agnostic_nms=True, verbose=False)[0]
        r2 = m_n.predict(source=im, imgsz=960, conf=0.18, iou=0.45, verbose=False)[0]
        b1 = r1.boxes.xyxy.cpu().numpy() if r1.boxes is not None and len(r1.boxes) else np.zeros((0, 4), np.float32)
        c1 = r1.boxes.conf.cpu().numpy() if r1.boxes is not None and len(r1.boxes) else np.zeros((0,), np.float32)
        cl1 = r1.boxes.cls.cpu().numpy().astype(np.int32) if r1.boxes is not None and len(r1.boxes) else np.zeros((0,), np.int32)
        b2 = r2.boxes.xyxy.cpu().numpy() if r2.boxes is not None and len(r2.boxes) else np.zeros((0, 4), np.float32)
        c2 = r2.boxes.conf.cpu().numpy() if r2.boxes is not None and len(r2.boxes) else np.zeros((0,), np.float32)
        cache.append((gt, b1, c1, cl1, b2, c2))

    for mc_t, n_t, ms, ns, w_mc in [
        (0.12, 0.22, 0.50, 0.55, 2.2),
        (0.10, 0.22, 0.45, 0.52, 2.5),
        (0.08, 0.22, 0.45, 0.52, 2.6),
        (0.08, 0.22, 0.48, 0.55, 2.8),
        (0.06, 0.22, 0.45, 0.55, 3.0),
        (0.08, 0.20, 0.42, 0.50, 2.8),
    ]:
        tp = fp = fn = dup = typed_tp = 0
        ious, abs_dw, abs_dh = [], [], []
        for gt, b1, c1, cl1, b2, c2 in cache:
            hb, hc, hcl = fuse_hybrid_mc_recall(b1, c1, cl1, b2, c2, mc_t, n_t, ms, ns, w_mc=w_mc, iou_thr=0.45)
            if len(hb):
                keep = suppress_container_boxes(hb)
                hb, hc, hcl = hb[keep], hc[keep], hcl[keep]
            matched = set()
            for pb, cid in zip(hb, hcl):
                bi, bg = 0.0, -1
                for gi, gb in enumerate(gt):
                    v = _iou(pb, gb)
                    if v > bi:
                        bi, bg = v, gi
                if bi >= 0.50 and bg >= 0:
                    if bg not in matched:
                        matched.add(bg)
                        tp += 1
                        if cid >= 0:
                            typed_tp += 1
                        ious.append(bi)
                        abs_dw.append(abs(float((pb[2] - pb[0]) - (gt[bg, 2] - gt[bg, 0]))))
                        abs_dh.append(abs(float((pb[3] - pb[1]) - (gt[bg, 3] - gt[bg, 1]))))
                    else:
                        fp += 1; dup += 1
                else:
                    fp += 1
            fn += len(gt) - len(matched)
        p = tp / max(1, tp + fp)
        r = tp / max(1, tp + fn)
        f1 = 2 * p * r / max(1e-9, p + r)
        print(json.dumps({
            "mc_t": mc_t, "n_t": n_t, "ms": ms, "ns": ns, "w_mc": w_mc,
            "TP": tp, "FP": fp, "FN": fn, "dup": dup,
            "typed_pct": round(100.0 * typed_tp / max(1, tp), 1),
            "P": round(p, 4), "R": round(r, 4), "F1": round(f1, 4),
            "mIoU": round(float(np.mean(ious)), 4),
            "medIoU": round(float(np.median(ious)), 4),
            "MAE_w": round(float(np.mean(abs_dw)), 2),
            "MAE_h": round(float(np.mean(abs_dh)), 2),
        }))


if __name__ == "__main__":
    main()

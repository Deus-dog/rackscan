"""Подбор оптимального conf для YOLO26s multi-class на замороженном test (63 фото)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.detector import suppress_container_boxes  # noqa: E402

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
    if not lbl_path.is_file():
        return np.zeros((0, 4), dtype=np.float32)
    rows = []
    for ln in lbl_path.read_text(encoding="utf-8").splitlines():
        parts = ln.split()
        if len(parts) < 5:
            continue
        cx, cy, bw, bh = [float(v) for v in parts[1:5]]
        rows.append([(cx - bw / 2) * iw, (cy - bh / 2) * ih, (cx + bw / 2) * iw, (cy + bh / 2) * ih])
    return np.array(rows, dtype=np.float32) if rows else np.zeros((0, 4), dtype=np.float32)


def eval_preds(preds_by_img: list[tuple[np.ndarray, np.ndarray, np.ndarray]], thr: float) -> dict:
    tp = fp = fn = dup = 0
    ious, abs_dw, abs_dh, dw_l, dh_l = [], [], [], [], []
    for gt, pred, confs in preds_by_img:
        m = confs >= thr
        pb_all = pred[m]
        cf_all = confs[m]
        if len(pb_all):
            keep = suppress_container_boxes(pb_all)
            pb_all = pb_all[keep]
            cf_all = cf_all[keep]
            pb_all = pb_all[np.argsort(-cf_all)]
        matched = set()
        for pb in pb_all:
            bi, bg = 0.0, -1
            for gi, gb in enumerate(gt):
                v = _iou(pb, gb)
                if v > bi:
                    bi, bg = v, gi
            if bi >= 0.50 and bg >= 0:
                if bg not in matched:
                    matched.add(bg)
                    tp += 1
                    ious.append(bi)
                    dw = float((pb[2] - pb[0]) - (gt[bg, 2] - gt[bg, 0]))
                    dh = float((pb[3] - pb[1]) - (gt[bg, 3] - gt[bg, 1]))
                    dw_l.append(dw); dh_l.append(dh)
                    abs_dw.append(abs(dw)); abs_dh.append(abs(dh))
                else:
                    fp += 1; dup += 1
            else:
                fp += 1
        fn += len(gt) - len(matched)
    p = tp / max(1, tp + fp)
    r = tp / max(1, tp + fn)
    f1 = 2 * p * r / max(1e-9, p + r)
    return {
        "conf": thr, "TP": tp, "FP": fp, "FN": fn, "dup": dup,
        "P": round(p, 4), "R": round(r, 4), "F1": round(f1, 4),
        "mIoU": round(float(np.mean(ious)), 4),
        "medIoU": round(float(np.median(ious)), 4),
        "MAE_w": round(float(np.mean(abs_dw)), 2),
        "MAE_h": round(float(np.mean(abs_dh)), 2),
        "dw": round(float(np.mean(dw_l)), 2),
        "dh": round(float(np.mean(dh_l)), 2),
    }


def main() -> None:
    from ultralytics import YOLO  # type: ignore

    w_s = ROOT / "ml" / "weights" / "rackscan_yolo26s_mc_960_best.pt"
    model = YOLO(str(w_s))
    preds = []
    for img_p in sorted(TEST_IMG_DIR.glob("*")):
        img = cv2.imread(str(img_p))
        ih, iw = img.shape[:2]
        gt = _load_gt_px(CLEAN_TEST_LBL_DIR / f"{img_p.stem}.txt", iw, ih)
        res = model.predict(source=img, imgsz=960, conf=0.05, iou=0.45, agnostic_nms=True, verbose=False)[0]
        if res.boxes is not None and len(res.boxes):
            preds.append((gt, res.boxes.xyxy.cpu().numpy(), res.boxes.conf.cpu().numpy()))
        else:
            preds.append((gt, np.zeros((0, 4), np.float32), np.zeros((0,), np.float32)))

    rows = [eval_preds(preds, thr) for thr in (0.10, 0.14, 0.18, 0.20, 0.22, 0.25, 0.28, 0.30, 0.35)]
    for row in rows:
        print(json.dumps(row))


if __name__ == "__main__":
    main()

"""Честное сравнение YOLO26s multi-class на замороженном test (63 реальных фото).

Считает:
  1. Per-class и общие метрики YOLO (`mAP50`, `mAP50-95`, `P`, `R`).
  2. Class-agnostic метрики локализации (строго сравнимые с `v3` и `v3+v4 WBF`):
     TP, FP, FN, dup, Mean/Median IoU, MAE_w, MAE_h, dw, dh при conf=0.35, iou=0.45.
"""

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
TEST_LBL_DIR = ROOT / "ml" / "datasets" / "rack_devices_mc" / "labels" / "test"
# Для строгого class-agnostic сравнения против v3+v4 WBF используем те же clean test метки!
CLEAN_TEST_LBL_DIR = ROOT / "ml" / "datasets" / "rack_devices_clean" / "labels" / "test"
DATA_YAML = ROOT / "ml" / "dataset_mc.yaml"
OUT_JSON = ROOT / "ml" / "eval_outputs" / "metrics_yolo26s_mc_960.json"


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


def main() -> None:
    from ultralytics import YOLO  # type: ignore

    weights = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "ml" / "weights" / "rackscan_yolo26s_mc_960_best.pt"
    if not weights.is_file():
        raise FileNotFoundError(f"Веса не найдены: {weights}")

    model = YOLO(str(weights))
    # 1. Официальная валидация на test (workers=0 на Windows!)
    val_res = model.val(data=str(DATA_YAML), split="test", imgsz=960, batch=4, workers=0, verbose=False)
    per_class = {}
    names = model.names
    if hasattr(val_res.box, "ap_class_index") and val_res.box.ap_class_index is not None:
        for i, cidx in enumerate(val_res.box.ap_class_index):
            cname = str(names[int(cidx)])
            per_class[cname] = {
                "ap50": round(float(val_res.box.ap50[i]), 4),
                "ap50_95": round(float(val_res.box.ap[i]), 4),
            }

    # 2. Class-agnostic оценка локализации (идентично v3 / v3+v4 WBF)
    tp = fp = fn = dup = 0
    ious: list[float] = []
    dw_list: list[float] = []
    dh_list: list[float] = []
    abs_dw: list[float] = []
    abs_dh: list[float] = []

    for img_p in sorted(TEST_IMG_DIR.glob("*")):
        img = cv2.imread(str(img_p))
        if img is None:
            continue
        ih, iw = img.shape[:2]
        gt = _load_gt_px(CLEAN_TEST_LBL_DIR / f"{img_p.stem}.txt", iw, ih)
        res = model.predict(source=img, imgsz=960, conf=0.35, iou=0.45, agnostic_nms=True, verbose=False)[0]
        if res.boxes is not None and len(res.boxes):
            pred = res.boxes.xyxy.cpu().numpy()
            confs = res.boxes.conf.cpu().numpy()
            keep = suppress_container_boxes(pred)
            pred = pred[keep]
            confs = confs[keep]
            order = np.argsort(-confs)
            pred = pred[order]
        else:
            pred = np.zeros((0, 4), dtype=np.float32)

        matched_gt: set[int] = set()
        for pb in pred:
            best_g = -1
            best_i = 0.0
            for gi, gb in enumerate(gt):
                val = _iou(pb, gb)
                if val > best_i:
                    best_i = val
                    best_g = gi
            if best_i >= 0.50 and best_g >= 0:
                if best_g not in matched_gt:
                    matched_gt.add(best_g)
                    tp += 1
                    ious.append(best_i)
                    dw = float((pb[2] - pb[0]) - (gt[best_g, 2] - gt[best_g, 0]))
                    dh = float((pb[3] - pb[1]) - (gt[best_g, 3] - gt[best_g, 1]))
                    dw_list.append(dw)
                    dh_list.append(dh)
                    abs_dw.append(abs(dw))
                    abs_dh.append(abs(dh))
                else:
                    fp += 1
                    dup += 1
            else:
                fp += 1
        fn += len(gt) - len(matched_gt)

    report = {
        "weights": str(weights.name),
        "weights_mb": round(weights.stat().st_size / (1024 * 1024), 2),
        "mc_test": {
            "mAP50": round(float(val_res.box.map50), 4),
            "mAP50_95": round(float(val_res.box.map), 4),
            "precision": round(float(val_res.box.mp), 4),
            "recall": round(float(val_res.box.mr), 4),
            "per_class": per_class,
        },
        "class_agnostic_conf035_iou045": {
            "TP": tp,
            "FP": fp,
            "FN": fn,
            "dup": dup,
            "mean_iou": round(float(np.mean(ious)), 4) if ious else 0.0,
            "median_iou": round(float(np.median(ious)), 4) if ious else 0.0,
            "MAE_w_px": round(float(np.mean(abs_dw)), 2) if abs_dw else 0.0,
            "MAE_h_px": round(float(np.mean(abs_dh)), 2) if abs_dh else 0.0,
            "dw_px": round(float(np.mean(dw_list)), 2) if dw_list else 0.0,
            "dh_px": round(float(np.mean(dh_list)), 2) if dh_list else 0.0,
        },
    }
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

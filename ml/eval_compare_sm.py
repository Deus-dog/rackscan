"""Честное прямое сравнение YOLO26s-mc vs YOLO26m-mc (+ Hybrid с YOLO26n-v3) на frozen test."""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.detector import fuse_hybrid_mc_recall, suppress_container_boxes  # noqa: E402

TEST_IMG_DIR = ROOT / "ml" / "datasets" / "rack_devices_mc" / "images" / "test"
CLEAN_TEST_LBL_DIR = ROOT / "ml" / "datasets" / "rack_devices_clean" / "labels" / "test"
DATA_YAML = ROOT / "ml" / "dataset_mc.yaml"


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


def _eval_boxes(preds_list: list[tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]]) -> dict:
    tp = fp = fn = dup = typed_tp = 0
    ious, abs_dw, abs_dh = [], [], []
    for gt, pb_all, cf_all, acl in preds_list:
        if len(pb_all):
            keep = suppress_container_boxes(pb_all)
            pb_all, cf_all, acl = pb_all[keep], cf_all[keep], acl[keep]
            order = np.argsort(-cf_all)
            pb_all, acl = pb_all[order], acl[order]
        matched = set()
        for pb, cid in zip(pb_all, acl):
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
                    fp += 1
                    dup += 1
            else:
                fp += 1
        fn += len(gt) - len(matched)
    p = tp / max(1, tp + fp)
    r = tp / max(1, tp + fn)
    f1 = 2 * p * r / max(1e-9, p + r)
    return {
        "TP": tp, "FP": fp, "FN": fn, "dup": dup,
        "typed_pct": round(100.0 * typed_tp / max(1, tp), 1),
        "P": round(p, 4), "R": round(r, 4), "F1": round(f1, 4),
        "mIoU": round(float(np.mean(ious)), 4) if ious else 0.0,
        "medIoU": round(float(np.median(ious)), 4) if ious else 0.0,
        "MAE_w": round(float(np.mean(abs_dw)), 2) if abs_dw else 0.0,
        "MAE_h": round(float(np.mean(abs_dh)), 2) if abs_dh else 0.0,
    }


def _bench_cpu_ms(model, imgs: list[np.ndarray]) -> float:
    # Прогрев + медиана на CPU (имитация контейнера Railway!)
    _ = model.predict(source=imgs[0], imgsz=960, conf=0.12, iou=0.45, agnostic_nms=True, device="cpu", verbose=False)
    times = []
    for im in imgs[:6]:
        t0 = time.perf_counter()
        _ = model.predict(source=im, imgsz=960, conf=0.12, iou=0.45, agnostic_nms=True, device="cpu", verbose=False)
        times.append((time.perf_counter() - t0) * 1000.0)
    return round(float(np.median(times)), 1)


def main() -> None:
    from ultralytics import YOLO  # type: ignore

    imgs_data = []
    for img_p in sorted(TEST_IMG_DIR.glob("*")):
        im = cv2.imread(str(img_p))
        if im is None:
            continue
        ih, iw = im.shape[:2]
        gt = _load_gt_px(CLEAN_TEST_LBL_DIR / f"{img_p.stem}.txt", iw, ih)
        imgs_data.append((img_p, im, gt))

    m_n = YOLO(str(ROOT / "ml" / "weights" / "rackscan_yolo26n_v3_960_best.pt"))
    n_preds = []
    for _, im, _ in imgs_data:
        r2 = m_n.predict(source=im, imgsz=960, conf=0.22, iou=0.45, verbose=False)[0]
        b2 = r2.boxes.xyxy.cpu().numpy() if r2.boxes is not None and len(r2.boxes) else np.zeros((0, 4), np.float32)
        c2 = r2.boxes.conf.cpu().numpy() if r2.boxes is not None and len(r2.boxes) else np.zeros((0,), np.float32)
        n_preds.append((b2, c2))

    raw_imgs = [x[1] for x in imgs_data]
    report = {}
    for key, wpath in [
        ("yolo26s_mc", ROOT / "ml" / "weights" / "rackscan_yolo26s_mc_960_best.pt"),
        ("yolo26m_mc", ROOT / "ml" / "weights" / "rackscan_yolo26m_mc_960_best.pt"),
    ]:
        if not wpath.is_file():
            continue
        model = YOLO(str(wpath))
        vr = model.val(data=str(DATA_YAML), split="test", imgsz=960, batch=4, workers=0, verbose=False)
        per_class = {}
        if hasattr(vr.box, "ap_class_index") and vr.box.ap_class_index is not None:
            for i, cidx in enumerate(vr.box.ap_class_index):
                per_class[str(model.names[int(cidx)])] = {
                    "ap50": round(float(vr.box.ap50[i]), 4),
                    "ap50_95": round(float(vr.box.ap[i]), 4),
                }

        solo_035, solo_014, hybrid_rows = [], [], []
        for (_, im, gt), (b2, c2) in zip(imgs_data, n_preds):
            r1 = model.predict(source=im, imgsz=960, conf=0.10, iou=0.45, agnostic_nms=True, verbose=False)[0]
            b1 = r1.boxes.xyxy.cpu().numpy() if r1.boxes is not None and len(r1.boxes) else np.zeros((0, 4), np.float32)
            c1 = r1.boxes.conf.cpu().numpy() if r1.boxes is not None and len(r1.boxes) else np.zeros((0,), np.float32)
            cl1 = r1.boxes.cls.cpu().numpy().astype(np.int32) if r1.boxes is not None and len(r1.boxes) else np.zeros((0,), np.int32)

            m35 = c1 >= 0.35
            solo_035.append((gt, b1[m35], c1[m35], cl1[m35]))
            m14 = c1 >= 0.14
            solo_014.append((gt, b1[m14], c1[m14], cl1[m14]))
            hb, hc, hcl = fuse_hybrid_mc_recall(b1, c1, cl1, b2, c2, mc_thr=0.12, n_thr=0.22, mc_solo_thr=0.50, n_solo_thr=0.55, w_mc=2.2, iou_thr=0.45)
            hybrid_rows.append((gt, hb, hc, hcl))

        cpu_ms = _bench_cpu_ms(model, raw_imgs)
        report[key] = {
            "weights_mb": round(wpath.stat().st_size / (1024 * 1024), 2),
            "cpu_median_ms": cpu_ms,
            "mc_test": {
                "mAP50": round(float(vr.box.map50), 4),
                "mAP50_95": round(float(vr.box.map), 4),
                "P": round(float(vr.box.mp), 4),
                "R": round(float(vr.box.mr), 4),
                "per_class": per_class,
            },
            "solo_conf035": _eval_boxes(solo_035),
            "solo_conf014": _eval_boxes(solo_014),
            "hybrid_with_n_v3": _eval_boxes(hybrid_rows),
        }

    out = ROOT / "ml" / "eval_outputs" / "compare_yolo26s_vs_yolo26m.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

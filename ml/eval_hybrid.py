"""Проверка гибрида YOLO26s-mc (19.4 MB, 11 классов) + YOLO26n-v3 (5.5 MB, 1 класс) на frozen test."""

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
    rows = []
    for ln in lbl_path.read_text(encoding="utf-8").splitlines():
        parts = ln.split()
        if len(parts) < 5:
            continue
        cx, cy, bw, bh = [float(v) for v in parts[1:5]]
        rows.append([(cx - bw / 2) * iw, (cy - bh / 2) * ih, (cx + bw / 2) * iw, (cy + bh / 2) * ih])
    return np.array(rows, dtype=np.float32) if rows else np.zeros((0, 4), dtype=np.float32)


def fuse_hybrid(
    b_mc: np.ndarray, c_mc: np.ndarray, cl_mc: np.ndarray,
    b_n: np.ndarray, c_n: np.ndarray,
    mc_thr: float, n_thr: float, mc_solo_thr: float = 0.40, n_solo_thr: float = 0.48, w_mc: float = 2.0, iou_thr: float = 0.45,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Сохраняет точные рамки и классы YOLO26s-mc, добирая пропуски 1-классовым YOLO26n-v3."""
    m1 = c_mc >= mc_thr
    b1, c1, cl1 = b_mc[m1], c_mc[m1], cl_mc[m1]
    m2 = c_n >= n_thr
    b2, c2 = b_n[m2], c_n[m2]

    used_n = set()
    out_b, out_c, out_cl = [], [], []

    for i in range(len(b1)):
        best_j, best_iou = -1, iou_thr
        for j in range(len(b2)):
            if j in used_n:
                continue
            v = _iou(b1[i], b2[j])
            if v >= best_iou:
                best_iou, best_j = v, j
        if best_j >= 0:
            used_n.add(best_j)
            wm = float(c1[i]) * w_mc
            wn = float(c2[best_j])
            fused = (b1[i] * wm + b2[best_j] * wn) / (wm + wn)
            out_b.append(fused)
            out_c.append(max(float(c1[i]), float(c2[best_j])))
            out_cl.append(int(cl1[i]))
        else:
            if float(c1[i]) >= mc_solo_thr:
                out_b.append(b1[i])
                out_c.append(float(c1[i]))
                out_cl.append(int(cl1[i]))

    for j in range(len(b2)):
        if j in used_n:
            continue
        if float(c2[j]) >= n_solo_thr:
            out_b.append(b2[j])
            out_c.append(float(c2[j]))
            out_cl.append(-1)  # generic "device"

    if not out_b:
        return np.zeros((0, 4), np.float32), np.zeros((0,), np.float32), np.zeros((0,), np.int32)
    ab = np.stack(out_b).astype(np.float32)
    ac = np.array(out_c, dtype=np.float32)
    acl = np.array(out_cl, dtype=np.int32)
    keep = suppress_container_boxes(ab)
    ab, ac, acl = ab[keep], ac[keep], acl[keep]
    order = np.argsort(-ac)
    return ab[order], ac[order], acl[order]


def main() -> None:
    from ultralytics import YOLO  # type: ignore

    m_mc = YOLO(str(ROOT / "ml" / "weights" / "rackscan_yolo26s_mc_960_best.pt"))
    m_n = YOLO(str(ROOT / "ml" / "weights" / "rackscan_yolo26n_v3_960_best.pt"))

    cache = []
    for img_p in sorted(TEST_IMG_DIR.glob("*")):
        img = cv2.imread(str(img_p))
        ih, iw = img.shape[:2]
        gt = _load_gt_px(CLEAN_TEST_LBL_DIR / f"{img_p.stem}.txt", iw, ih)
        r1 = m_mc.predict(source=img, imgsz=960, conf=0.10, iou=0.45, agnostic_nms=True, verbose=False)[0]
        r2 = m_n.predict(source=img, imgsz=960, conf=0.20, iou=0.45, verbose=False)[0]
        b1 = r1.boxes.xyxy.cpu().numpy() if r1.boxes is not None and len(r1.boxes) else np.zeros((0, 4), np.float32)
        c1 = r1.boxes.conf.cpu().numpy() if r1.boxes is not None and len(r1.boxes) else np.zeros((0,), np.float32)
        cl1 = r1.boxes.cls.cpu().numpy().astype(np.int32) if r1.boxes is not None and len(r1.boxes) else np.zeros((0,), np.int32)
        b2 = r2.boxes.xyxy.cpu().numpy() if r2.boxes is not None and len(r2.boxes) else np.zeros((0, 4), np.float32)
        c2 = r2.boxes.conf.cpu().numpy() if r2.boxes is not None and len(r2.boxes) else np.zeros((0,), np.float32)
        cache.append((gt, b1, c1, cl1, b2, c2))

    # Сравниваем только YOLO26n-v3 vs Hybrid (YOLO26s-mc + YOLO26n-v3)
    for mc_t, n_t, ms, ns, w_mc in [
        (0.14, 0.25, 0.42, 0.48, 2.0),
        (0.14, 0.22, 0.45, 0.50, 2.2),
        (0.12, 0.25, 0.40, 0.45, 2.0),
        (0.15, 0.25, 0.38, 0.45, 2.0),
        (0.16, 0.28, 0.45, 0.52, 2.0),
        (0.12, 0.22, 0.50, 0.55, 2.2),
        (0.14, 0.22, 0.36, 0.42, 2.0),
    ]:
        tp = fp = fn = dup = typed_tp = total_pred = 0
        ious, abs_dw, abs_dh, dw_l, dh_l = [], [], [], [], []
        for gt, b1, c1, cl1, b2, c2 in cache:
            pb_all, _, acl = fuse_hybrid(b1, c1, cl1, b2, c2, mc_t, n_t, ms, ns, w_mc=w_mc)
            total_pred += len(pb_all)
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

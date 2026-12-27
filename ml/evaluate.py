"""Оценка обученной модели YOLO26n на тестовой выборке (п. 2.3–2.4 курсовой).

Вычисляет:
  - mAP50 и mAP50-95 на выборке test (через ultralytics val);
  - MAE ширины и высоты bbox В ПИКСЕЛЯХ ИСХОДНОГО ИЗОБРАЖЕНИЯ для совпавших объектов (IoU >= 0.5);
  - количество пропусков (FN) и ложных срабатываний (FP);
  - сохраняет визуальные примеры ошибок в ml/eval_outputs/ для вставки в пояснительную записку.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import cv2
import numpy as np
import yaml


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Оценка YOLO26n: mAP50 и MAE в px исходного фото")
    p.add_argument("--weights", type=str, required=True, help="Путь к best.pt")
    p.add_argument("--data", type=str, required=True, help="Путь к dataset.yaml")
    p.add_argument("--imgsz", type=int, default=640)
    p.add_argument("--conf", type=float, default=0.25)
    p.add_argument("--iou-match", type=float, default=0.50)
    p.add_argument("--max-error-images", type=int, default=12)
    p.add_argument("--tag", type=str, default="metrics_report")
    return p.parse_args()


def _iou(a: np.ndarray, b: np.ndarray) -> float:
    x1 = max(float(a[0]), float(b[0]))
    y1 = max(float(a[1]), float(b[1]))
    x2 = min(float(a[2]), float(b[2]))
    y2 = min(float(a[3]), float(b[3]))
    inter = max(0.0, x2 - x1) * max(0.0, y2 - y1)
    area_a = max(0.0, float(a[2] - a[0])) * max(0.0, float(a[3] - a[1]))
    area_b = max(0.0, float(b[2] - b[0])) * max(0.0, float(b[3] - b[1]))
    union = area_a + area_b - inter
    return inter / union if union > 0 else 0.0


def _load_gt_boxes(lbl_path: Path, img_w: int, img_h: int) -> list[np.ndarray]:
    if not lbl_path.is_file():
        return []
    boxes: list[np.ndarray] = []
    for ln in lbl_path.read_text(encoding="utf-8").splitlines():
        ln = ln.strip()
        if not ln:
            continue
        _, cx, cy, bw, bh = [float(v) for v in ln.split()[:5]]
        x1 = (cx - bw / 2.0) * img_w
        y1 = (cy - bh / 2.0) * img_h
        x2 = (cx + bw / 2.0) * img_w
        y2 = (cy + bh / 2.0) * img_h
        boxes.append(np.array([x1, y1, x2, y2], dtype=np.float32))
    return boxes


def main() -> None:
    from ultralytics import YOLO  # type: ignore

    args = parse_args()
    data_path = Path(args.data).resolve()
    cfg = yaml.safe_load(data_path.read_text(encoding="utf-8"))
    root = Path(cfg["path"])
    if not root.is_absolute():
        root = (data_path.parent / root).resolve()

    test_img_dir = root / cfg["test"]
    test_lbl_dir = Path(str(test_img_dir).replace("images", "labels"))
    out_dir = Path(__file__).resolve().parent / "eval_outputs"
    out_dir.mkdir(parents=True, exist_ok=True)

    model = YOLO(args.weights)

    # 1. Официальный расчёт mAP50 на test
    metrics = model.val(data=str(data_path), split="test", imgsz=args.imgsz, verbose=False)
    map50 = float(metrics.box.map50)
    map50_95 = float(metrics.box.map)
    precision = float(metrics.box.mp)
    recall = float(metrics.box.mr)

    # 2. Ручной расчёт MAE ширины и высоты в пикселях исходного изображения (п. 2.4)
    exts = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}
    test_images = sorted(p for p in test_img_dir.glob("*") if p.suffix.lower() in exts)

    w_errors: list[float] = []
    h_errors: list[float] = []
    tp = 0
    fp = 0
    fn = 0
    saved_errors = 0

    for img_path in test_images:
        img = cv2.imread(str(img_path))
        if img is None:
            continue
        ih, iw = img.shape[:2]
        gt_boxes = _load_gt_boxes(test_lbl_dir / f"{img_path.stem}.txt", iw, ih)

        res = model.predict(source=img, imgsz=args.imgsz, conf=args.conf, verbose=False)[0]
        pred_boxes = (
            res.boxes.xyxy.cpu().numpy() if (res.boxes is not None and len(res.boxes)) else np.zeros((0, 4))
        )

        # Жадное сопоставление по убыванию IoU (1-к-1)
        pairs: list[tuple[float, int, int]] = []
        for gi, g in enumerate(gt_boxes):
            for pi, pr in enumerate(pred_boxes):
                iou = _iou(g, pr)
                if iou >= args.iou_match:
                    pairs.append((iou, gi, pi))
        pairs.sort(key=lambda t: t[0], reverse=True)

        matched_g: set[int] = set()
        matched_p: set[int] = set()
        for _, gi, pi in pairs:
            if gi in matched_g or pi in matched_p:
                continue
            matched_g.add(gi)
            matched_p.add(pi)
            g = gt_boxes[gi]
            pr = pred_boxes[pi]
            w_errors.append(abs(float(pr[2] - pr[0]) - float(g[2] - g[0])))
            h_errors.append(abs(float(pr[3] - pr[1]) - float(g[3] - g[1])))

        cur_tp = len(matched_g)
        cur_fn = len(gt_boxes) - cur_tp
        cur_fp = len(pred_boxes) - cur_tp
        tp += cur_tp
        fn += cur_fn
        fp += cur_fp

        if (cur_fn > 0 or cur_fp > 0) and saved_errors < args.max_error_images:
            vis = img.copy()
            for gi, g in enumerate(gt_boxes):
                color = (0, 200, 0) if gi in matched_g else (0, 215, 255)  # жёлтый = пропуск FN
                cv2.rectangle(vis, (int(g[0]), int(g[1])), (int(g[2]), int(g[3])), color, 2)
            for pi, pr in enumerate(pred_boxes):
                if pi not in matched_p:
                    # красный = ложное срабатывание FP
                    cv2.rectangle(vis, (int(pr[0]), int(pr[1])), (int(pr[2]), int(pr[3])), (0, 0, 255), 2)
            cv2.imwrite(str(out_dir / f"err_{img_path.stem}.jpg"), vis)
            saved_errors += 1

    mae_w = float(np.mean(w_errors)) if w_errors else 0.0
    mae_h = float(np.mean(h_errors)) if h_errors else 0.0

    report = {
        "weights": str(args.weights),
        "test_images": len(test_images),
        "conf": args.conf,
        "iou_match": args.iou_match,
        "mAP50": round(map50, 4),
        "mAP50_95": round(map50_95, 4),
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "mae_width_px": round(mae_w, 2),
        "mae_height_px": round(mae_h, 2),
        "matched_pairs": len(w_errors),
    }

    (out_dir / f"{args.tag}.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    print("\n=== Итоги оценки на test ===")
    for k, v in report.items():
        print(f"  {k}: {v}")
    print(f"\nСохранён отчёт: {out_dir / f'{args.tag}.json'}")
    print(f"Сохранено примеров ошибок (FN=жёлтый, FP=красный): {saved_errors} в {out_dir}")


if __name__ == "__main__":
    main()

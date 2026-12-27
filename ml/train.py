"""Дообучение предобученной модели YOLO26n на одном классе `device` (п. 2.3 курсовой).

После обучения автоматически копирует лучшие веса (по val) в ml/weights/best.pt,
где их подхватывает backend/app/detector.py.
"""

from __future__ import annotations

import argparse
import shutil
from pathlib import Path


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Дообучение YOLO26n на классе device")
    p.add_argument("--data", type=str, required=True, help="Путь к dataset.yaml")
    p.add_argument("--model", type=str, default="yolo26n.pt", help="Предобученные веса")
    p.add_argument("--epochs", type=int, default=140)
    p.add_argument("--imgsz", type=int, default=960)
    p.add_argument("--batch", type=int, default=8)
    p.add_argument("--box", type=float, default=12.0, help="Вес loss для точности границ bbox")
    p.add_argument("--patience", type=int, default=35)
    p.add_argument("--close-mosaic", type=int, default=25, help="Сколько финальных эпох обучать без mosaic")
    p.add_argument("--erasing", type=float, default=0.05)
    p.add_argument("--cos-lr", action="store_true", help="Косинусное снижение learning rate")
    p.add_argument("--degrees", type=float, default=0.0)
    p.add_argument("--shear", type=float, default=0.0)
    p.add_argument("--perspective", type=float, default=0.0)
    p.add_argument("--copy-best", action="store_true", help="Сразу перезаписать ml/weights/best.pt")
    p.add_argument("--device", type=str, default="0", help="'0' для CUDA GPU или 'cpu'")
    p.add_argument("--workers", type=int, default=2)
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--name", type=str, default="rackscan_yolo26n_960")
    return p.parse_args()


def main() -> None:
    from ultralytics import YOLO  # type: ignore

    args = parse_args()
    ml_dir = Path(__file__).resolve().parent
    project_dir = ml_dir / "runs"

    model = YOLO(args.model)
    results = model.train(
        data=args.data,
        epochs=args.epochs,
        imgsz=args.imgsz,
        batch=args.batch,
        device=args.device,
        workers=args.workers,
        seed=args.seed,
        project=str(project_dir),
        name=args.name,
        exist_ok=True,
        patience=args.patience,
        box=args.box,
        cos_lr=args.cos_lr,
        erasing=args.erasing,
        # Геометрия стоек чувствительна к перевороту вверх ногами — отключаем flipud.
        # Поворот/shear/perspective по умолчанию отключены (0.0): для широких 1U-рамок (~11:1)
        # пересчёт повёрнутого bbox в осе-выровненный раздувает границы по высоте и ширине.
        flipud=0.0,
        fliplr=0.5,
        degrees=args.degrees,
        shear=args.shear,
        perspective=args.perspective,
        translate=0.06,
        scale=0.35,
        mosaic=1.0,
        close_mosaic=args.close_mosaic,
        hsv_h=0.015,
        hsv_s=0.35,
        hsv_v=0.35,
    )

    best_src = Path(results.save_dir) / "weights" / "best.pt"
    weights_dir = ml_dir / "weights"
    weights_dir.mkdir(parents=True, exist_ok=True)
    best_named = weights_dir / f"{args.name}_best.pt"
    best_dst = weights_dir / "best.pt"

    if best_src.is_file():
        shutil.copy2(best_src, best_named)
        print(f"\nГотово! Лучшие веса сохранены в: {best_named}")
        if args.copy_best:
            shutil.copy2(best_src, best_dst)
            print(f"Обновлён основной файл весов: {best_dst}")
    else:
        print(f"\nВнимание: {best_src} не найден.")


if __name__ == "__main__":
    main()

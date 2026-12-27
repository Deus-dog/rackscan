"""Возобновление обучения YOLO26m multi-class с чекпоинта last.pt (эпоха 19/100)."""

from __future__ import annotations

import shutil
from pathlib import Path


def main() -> None:
    from ultralytics import YOLO  # type: ignore

    ml_dir = Path(__file__).resolve().parent
    run_dir = ml_dir / "runs" / "rackscan_yolo26m_mc_960"
    last_pt = run_dir / "weights" / "last.pt"
    if not last_pt.is_file():
        raise FileNotFoundError(f"Чекпоинт не найден: {last_pt}")

    model = YOLO(str(last_pt))
    results = model.train(resume=True)

    best_src = Path(results.save_dir) / "weights" / "best.pt"
    weights_dir = ml_dir / "weights"
    weights_dir.mkdir(parents=True, exist_ok=True)
    best_named = weights_dir / "rackscan_yolo26m_mc_960_best.pt"
    if best_src.is_file():
        shutil.copy2(best_src, best_named)
        print(f"\nГотово! Лучшие веса YOLO26m сохранены в: {best_named}")
    else:
        print(f"\nВнимание: {best_src} не найден.")


if __name__ == "__main__":
    main()

"""Проверка датасета YOLO (1 класс: device) перед обучением — для п. 2.1–2.2 курсовой."""

from __future__ import annotations

import argparse
from pathlib import Path

import yaml


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Проверка структуры и статистики YOLO-датасета")
    p.add_argument("--data", type=str, required=True, help="Путь к dataset.yaml")
    return p.parse_args()


def _check_split(img_dir: Path, lbl_dir: Path) -> tuple[int, int, int, list[str]]:
    exts = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}
    images = sorted(p for p in img_dir.glob("*") if p.suffix.lower() in exts)
    total_boxes = 0
    empty_images = 0
    errors: list[str] = []

    for img in images:
        lbl = lbl_dir / f"{img.stem}.txt"
        if not lbl.exists():
            errors.append(f"Нет файла разметки для {img.name}")
            continue
        lines = [ln.strip() for ln in lbl.read_text(encoding="utf-8").splitlines() if ln.strip()]
        if not lines:
            empty_images += 1
            continue
        for li, ln in enumerate(lines, start=1):
            parts = ln.split()
            if len(parts) != 5:
                errors.append(f"{lbl.name}:{li} — ожидается 5 чисел, найдено {len(parts)}")
                continue
            cls_id = int(float(parts[0]))
            cx, cy, w, h = [float(x) for x in parts[1:]]
            if cls_id != 0:
                errors.append(f"{lbl.name}:{li} — неверный class_id={cls_id} (ожидается 0: device)")
            if not (0.0 <= cx <= 1.0 and 0.0 <= cy <= 1.0 and 0.0 < w <= 1.0 and 0.0 < h <= 1.0):
                errors.append(f"{lbl.name}:{li} — координаты вне [0..1]: {cx} {cy} {w} {h}")
            total_boxes += 1

    return len(images), total_boxes, empty_images, errors


def main() -> None:
    args = parse_args()
    data_path = Path(args.data).resolve()
    cfg = yaml.safe_load(data_path.read_text(encoding="utf-8"))
    root = Path(cfg["path"])
    if not root.is_absolute():
        root = (data_path.parent / root).resolve()

    print(f"Датасет: {root}")
    print(f"Классов: {cfg.get('nc')} | Имена: {cfg.get('names')}\n")

    all_errors: list[str] = []
    seen_names: dict[str, str] = {}
    for split in ("train", "val", "test"):
        rel = cfg.get(split)
        if not rel:
            print(f"[{split}] не указан")
            continue
        img_dir = root / rel
        lbl_dir = Path(str(img_dir).replace("images", "labels"))
        if not img_dir.is_dir():
            print(f"[{split}] папка не найдена: {img_dir}")
            continue
        for p in img_dir.glob("*"):
            if p.stem in seen_names:
                all_errors.append(f"Дубликат имени файла между {seen_names[p.stem]} и {split}: {p.name}")
            seen_names[p.stem] = split

        n_img, n_box, n_empty, errs = _check_split(img_dir, lbl_dir)
        all_errors.extend(errs)
        avg = (n_box / n_img) if n_img else 0.0
        print(f"[{split:5s}] изображений: {n_img:4d} | объектов device: {n_box:5d} | ср./фото: {avg:.2f} | пустых: {n_empty}")

    print()
    if all_errors:
        print(f"Найдено проблем: {len(all_errors)}")
        for e in all_errors[:25]:
            print("  -", e)
        if len(all_errors) > 25:
            print(f"  ... и ещё {len(all_errors) - 25}")
    else:
        print("Проверка пройдена: ошибок разметки и дубликатов имён не обнаружено.")


if __name__ == "__main__":
    main()

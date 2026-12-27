"""Объединяет один или несколько YOLO-датасетов (например, с Roboflow Universe)
в единый датасет из 1 класса `0: device` (для дообучения YOLO26n).

Автоматически:
  - читает имена классов из data.yaml каждого исходного датасета;
  - отбрасывает пустые слоты / шкафы целиком / кабели / порты (по ключевым словам);
  - переназначает все классы реального 19" оборудования в class_id = 0 (`device`);
  - удаляет дубликаты изображений по MD5-хэшу;
  - делит на train / val / test (70 / 15 / 15) и создаёт ml/dataset.yaml.

Пример:
  python ml/merge_roboflow.py --raw ml/datasets/raw --out ml/datasets/rack_devices
"""

from __future__ import annotations

import argparse
import hashlib
import random
import shutil
from pathlib import Path

import yaml

# Классы, которые НЕ являются установленным 19" устройством (отбрасываем)
EXCLUDE_KEYWORDS = (
    "empty",
    "available",
    "free",
    "open slot",
    "vacant",
    "missing",
    "blank",
    "brand",
    "logo",
    "rack",       # шкаф целиком (не отдельное устройство) — уточняем ниже!
    "cabinet",
    "enclosure",
    "cable",
    "wire",
    "cord",
    "port",
    "led",
    "light",
    "indicator",
    "label",
    "tag",
    "screw",
    "fan",
    "hole",
    "person",
    "door",
    "floor",
)

# Если имя содержит rack, но явно описывает устройство (напр. rack_device, rackmount_switch)
KEEP_OVERRIDE_KEYWORDS = (
    "used ru",
    "used unit",
    "occupied",
    "asr 9000",
    "asr9000",
    "switch",
    "server",
    "patch",
    "router",
    "firewall",
    "gateway",
    "ups",
    "pdu",
    "storage",
    "nas",
    "recorder",
    "nvr",
    "dvr",
    "modem",
    "organizer",
    "shelf",
    "tray",
    "closed unit",
    "unit",
    "appliance",
    "device",
    "cloudplate",
    "araknis",
    "axis",
    "cisco",
    "mikrotik",
    "ubiquiti",
    "unifi",
    "dell",
    "hp",
    "hpe",
    "cyberpower",
    "apc",
    "kvm",
    "panel",
    "power",
    "amp",
    "matrix",
    "controller",
    "chassis",
    "blade",
    "node",
)

IMG_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Сборка единого 1-классового датасета device")
    p.add_argument("--raw", type=str, default="ml/datasets/raw", help="Папка с распакованными датасетами")
    p.add_argument("--out", type=str, default="ml/datasets/rack_devices", help="Выходная папка датасета")
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--keep-all", action="store_true", help="Не фильтровать классы (только переименовать в 0: device)")
    return p.parse_args()


def _should_keep_class(name: str, keep_all: bool) -> bool:
    if keep_all:
        return True
    low = name.strip().lower().replace("_", " ").replace("-", " ")
    if any(
        k in low
        for k in (
            "empty",
            "available",
            "free",
            "vacant",
            "open slot",
            "missing",
            "blanking",
            "brand",
            "logo",
            "cable",
            "wire",
            "port",
            "led",
            "label",
            "screw",
        )
    ):
        return False
    if any(k in low for k in KEEP_OVERRIDE_KEYWORDS):
        return True
    if any(k in low for k in EXCLUDE_KEYWORDS):
        return False
    # По умолчанию сохраняем неизвестные аппаратные названия моделей
    return True


def _load_names(yaml_path: Path) -> list[str]:
    cfg = yaml.safe_load(yaml_path.read_text(encoding="utf-8"))
    names = cfg.get("names", [])
    if isinstance(names, dict):
        return [str(names[k]) for k in sorted(names.keys(), key=lambda x: int(x))]
    return [str(x) for x in names]


def _md5(path: Path) -> str:
    h = hashlib.md5()
    h.update(path.read_bytes())
    return h.hexdigest()


def _convert_label_line(line: str, keep_ids: set[int]) -> str | None:
    parts = line.strip().split()
    if len(parts) < 5:
        return None
    cls_id = int(float(parts[0]))
    if cls_id not in keep_ids:
        return None
    # Поддержка и bbox (5 чисел), и polygon YOLO-seg (конвертация в bbox)
    coords = [float(v) for v in parts[1:]]
    if len(coords) == 4:
        cx, cy, w, h = coords
    elif len(coords) >= 6 and len(coords) % 2 == 0:
        xs = coords[0::2]
        ys = coords[1::2]
        x1, x2 = max(0.0, min(xs)), min(1.0, max(xs))
        y1, y2 = max(0.0, min(ys)), min(1.0, max(ys))
        cx, cy = 0.5 * (x1 + x2), 0.5 * (y1 + y2)
        w, h = x2 - x1, y2 - y1
    else:
        return None
    cx = min(max(cx, 0.0), 1.0)
    cy = min(max(cy, 0.0), 1.0)
    w = min(max(w, 0.0), 1.0)
    h = min(max(h, 0.0), 1.0)
    if w <= 0.002 or h <= 0.002:
        return None
    return f"0 {cx:.6f} {cy:.6f} {w:.6f} {h:.6f}"


def main() -> None:
    args = parse_args()
    raw_dir = Path(args.raw).resolve()
    out_dir = Path(args.out).resolve()

    if not raw_dir.is_dir():
        raise SystemExit(
            f"Папка {raw_dir} не найдена. Распакуйте туда один или несколько YOLO-датасетов."
        )

    yaml_files = sorted(list(raw_dir.rglob("data.yaml")) + list(raw_dir.rglob("dataset.yaml")))
    if not yaml_files:
        raise SystemExit(f"В {raw_dir} не найден ни один data.yaml / dataset.yaml.")

    rng = random.Random(args.seed)
    seen_hashes: set[str] = set()
    collected: list[tuple[Path, list[str], str]] = []  # (img_path, lines, dataset_tag)

    for yf in yaml_files:
        ds_root = yf.parent
        names = _load_names(yf)
        keep_ids = {i for i, n in enumerate(names) if _should_keep_class(n, args.keep_all)}
        kept = [names[i] for i in sorted(keep_ids)]
        dropped = [names[i] for i in range(len(names)) if i not in keep_ids]

        print(f"\n=== Датасет: {ds_root.name} ===")
        print(f"  Оставляем ({len(kept)} -> 0:device): {kept[:15]}{' ...' if len(kept) > 15 else ''}")
        if dropped:
            print(f"  Отбрасываем ({len(dropped)}): {dropped[:15]}{' ...' if len(dropped) > 15 else ''}")

        if not keep_ids:
            print("  [пропуск: нет подходящих классов оборудования]")
            continue

        count_before = len(collected)
        for img_path in sorted(ds_root.rglob("*")):
            if img_path.suffix.lower() not in IMG_EXTS:
                continue
            # Ищем парный .txt в соседней папке labels
            parts = list(img_path.parts)
            lbl_path = None
            for idx in range(len(parts) - 1, -1, -1):
                if parts[idx].lower() == "images":
                    cand = Path(*parts[:idx], "labels", *parts[idx + 1 :]).with_suffix(".txt")
                    if cand.is_file():
                        lbl_path = cand
                        break
            if lbl_path is None:
                cand2 = img_path.with_suffix(".txt")
                if cand2.is_file():
                    lbl_path = cand2
            if lbl_path is None:
                continue

            digest = _md5(img_path)
            if digest in seen_hashes:
                continue
            seen_hashes.add(digest)

            lines: list[str] = []
            for ln in lbl_path.read_text(encoding="utf-8", errors="ignore").splitlines():
                conv = _convert_label_line(ln, keep_ids)
                if conv:
                    lines.append(conv)

            if not lines:
                continue
            collected.append((img_path, lines, ds_root.name))

        print(f"  Добавлено уникальных фото с разметкой: {len(collected) - count_before}")

    if not collected:
        raise SystemExit("Не удалось собрать ни одного размеченного изображения.")

    rng.shuffle(collected)
    n_total = len(collected)
    n_train = int(round(n_total * 0.70))
    n_val = int(round(n_total * 0.15))
    splits = {
        "train": collected[:n_train],
        "val": collected[n_train : n_train + n_val],
        "test": collected[n_train + n_val :],
    }

    if out_dir.exists():
        shutil.rmtree(out_dir)

    global_idx = 0
    for split_name, items in splits.items():
        img_out = out_dir / "images" / split_name
        lbl_out = out_dir / "labels" / split_name
        img_out.mkdir(parents=True, exist_ok=True)
        lbl_out.mkdir(parents=True, exist_ok=True)
        for src_img, lines, tag in items:
            global_idx += 1
            safe_tag = "".join(c if c.isalnum() else "_" for c in tag)[:16]
            stem = f"{safe_tag}_{split_name}_{global_idx:05d}"
            shutil.copy2(src_img, img_out / f"{stem}{src_img.suffix.lower()}")
            (lbl_out / f"{stem}.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")

    ds_yaml = {
        "path": str(out_dir),
        "train": "images/train",
        "val": "images/val",
        "test": "images/test",
        "nc": 1,
        "names": {0: "device"},
    }
    yaml_out = Path(__file__).resolve().parent / "dataset.yaml"
    yaml_out.write_text(yaml.safe_dump(ds_yaml, allow_unicode=True, sort_keys=False), encoding="utf-8")

    total_boxes = sum(len(lines) for _, lines, _ in collected)
    print("\n=== Готово ===")
    print(f"Всего изображений: {n_total} | объектов device: {total_boxes}")
    for k, v in splits.items():
        print(f"  {k:5s}: {len(v)} фото")
    print(f"Конфиг записан в: {yaml_out}")


if __name__ == "__main__":
    main()

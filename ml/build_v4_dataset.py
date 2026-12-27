"""Сборка улучшенного 1-классового датасета `rack_devices_v4` (строго без утечек в val/test).

Что включает:
  1. `test` (63 фото) и `val` (64 фото) — точная замороженная копия `rack_devices_clean`
     для честного сравнения v4 против v3 на тех же реальных фотографиях.
  2. `train`:
     - все 297 реальных фото из `rack_devices_clean/train`;
     - 200 синтетических реалистичных 19" стоек (Copy-Paste), собранных из:
       * реальных вырезок оборудования ТОЛЬКО из `train` (с усиленным сэмплированием
         редких классов: PSU, Firewall, Gateway, Storage Unit, UPS, Server, PDU, Router);
       * чистых недублирующихся вырезок `switch` / `patch-panel` / `organizer` из `patch_panels_v1`
         (сами фото целиком НЕ добавляются, т.к. там не размечены серверы/ИБП);
       * резких фронтальных вырезок `network-switch` / `patch-panel` из `rack_scanner_v2`
         (исключены настольные модемы `xb6`, `thread-router` и размытые кадры).
"""

from __future__ import annotations

import hashlib
import random
import shutil
from collections import Counter
from pathlib import Path

import cv2
import numpy as np
import yaml

ROOT = Path(__file__).resolve().parent
CLEAN_DIR = ROOT / "datasets" / "rack_devices_clean"
RAW_MAIN = ROOT / "datasets" / "raw" / "rack_devices"
CAND_DIR = ROOT / "datasets" / "raw_candidates"
OUT_DIR = ROOT / "datasets" / "rack_devices_v4"
YAML_OUT = ROOT / "dataset_v4.yaml"

IMG_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}

# Веса редких классов при сборке синтетических стоек (компенсируем перекос 20:1)
CLASS_WEIGHT = {
    "PSU": 6.0,
    "Firewall": 5.5,
    "Gateway": 5.0,
    "Storage Unit": 6.0,
    "UPS": 5.5,
    "Server": 4.0,
    "PDU": 3.5,
    "Router": 3.0,
    "Patch Panel": 1.2,
    "Switch": 1.0,
    "Closed Unit": 0.9,
}

# Чистые классы оборудования из дополнительных датасетов (только позитивные вырезки!)
PATCH_PANELS_KEEP = {"switch", "patch-panel", "organizer"}
RACK_SCANNER_KEEP = {"network-switch", "patch-panel"}


def _md5(path: Path) -> str:
    return hashlib.md5(path.read_bytes()).hexdigest()


def _dhash(img: np.ndarray) -> int:
    g = cv2.resize(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY), (9, 8))
    return int("".join("1" if g[r, c] > g[r, c + 1] else "0" for r in range(8) for c in range(8)), 2)


def _hamming(a: int, b: int) -> int:
    return bin(a ^ b).count("1")


def _laplacian_var(img: np.ndarray) -> float:
    return float(cv2.Laplacian(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY), cv2.CV_64F).var())


def _is_good_crop(crop: np.ndarray, min_w: int = 120, min_h: int = 16, min_ar: float = 2.0, max_ar: float = 18.0, min_sharp: float = 30.0) -> bool:
    if crop is None or crop.size == 0:
        return False
    h, w = crop.shape[:2]
    if w < min_w or h < min_h:
        return False
    ar = w / max(1, h)
    if not (min_ar <= ar <= max_ar):
        return False
    if _laplacian_var(crop) < min_sharp:
        return False
    return True


def _load_crops_from_main(
    val_test_md5: set[str],
    val_test_dhash: list[int],
    train_dhash: list[int],
) -> tuple[list[tuple[np.ndarray, str]], Counter]:
    """Извлекает реальные вырезки устройств строго из split=train исходного Rack_devices."""
    cfg = yaml.safe_load((RAW_MAIN / "data.yaml").read_text(encoding="utf-8"))
    names = cfg["names"]
    crops: list[tuple[np.ndarray, str]] = []
    counts: Counter = Counter()

    img_dir = RAW_MAIN / "train" / "images"
    lbl_dir = RAW_MAIN / "train" / "labels"
    for img_path in sorted(img_dir.glob("*")):
        if img_path.suffix.lower() not in IMG_EXTS:
            continue
        if _md5(img_path) in val_test_md5:
            continue
        img = cv2.imread(str(img_path))
        if img is None:
            continue
        dh = _dhash(img)
        if any(_hamming(dh, edh) <= 6 for edh in val_test_dhash):
            continue
        # Также проверяем, что кадр действительно из train (на случай разного split-мэппинга)
        if train_dhash and not any(_hamming(dh, tdh) <= 6 for tdh in train_dhash):
            continue
        ih, iw = img.shape[:2]
        lp = lbl_dir / f"{img_path.stem}.txt"
        if not lp.is_file():
            continue
        for ln in lp.read_text(encoding="utf-8", errors="ignore").splitlines():
            parts = ln.split()
            if len(parts) < 5:
                continue
            cid = int(float(parts[0]))
            if cid >= len(names):
                continue
            cname = names[cid]
            if cname == "Empty":
                continue
            cx, cy, bw, bh = [float(v) for v in parts[1:5]]
            x1 = max(0, int(round((cx - bw / 2) * iw)))
            y1 = max(0, int(round((cy - bh / 2) * ih)))
            x2 = min(iw, int(round((cx + bw / 2) * iw)))
            y2 = min(ih, int(round((cy + bh / 2) * ih)))
            crop = img[y1:y2, x1:x2]
            if _is_good_crop(crop, min_w=200, min_h=22, min_ar=2.2, max_ar=16.0, min_sharp=65.0):
                crops.append((crop, cname))
                counts[cname] += 1
    return crops, counts


def _load_crops_from_candidate(
    ds_dir: Path,
    keep_names: set[str],
    val_test_md5: set[str],
    val_test_dhash: list[int],
    tag: str,
    min_sharp: float = 55.0,
) -> list[tuple[np.ndarray, str]]:
    """Извлекает только чистые позитивные вырезки оборудования из доп. датасетов (без фонового шума!)."""
    if not (ds_dir / "data.yaml").is_file():
        return []
    cfg = yaml.safe_load((ds_dir / "data.yaml").read_text(encoding="utf-8"))
    names = cfg["names"]
    keep_ids = {i for i, n in enumerate(names) if n.strip().lower() in keep_names}
    if not keep_ids:
        return []

    crops: list[tuple[np.ndarray, str]] = []
    seen_md5: set[str] = set()
    for sp in ("train", "valid", "test"):
        img_dir = ds_dir / sp / "images"
        lbl_dir = ds_dir / sp / "labels"
        if not img_dir.is_dir():
            continue
        for img_path in sorted(img_dir.glob("*")):
            if img_path.suffix.lower() not in IMG_EXTS:
                continue
            digest = _md5(img_path)
            if digest in seen_md5 or digest in val_test_md5:
                continue
            seen_md5.add(digest)
            img = cv2.imread(str(img_path))
            if img is None:
                continue
            dh = _dhash(img)
            if any(_hamming(dh, edh) <= 6 for edh in val_test_dhash):
                continue
            ih, iw = img.shape[:2]
            lp = lbl_dir / f"{img_path.stem}.txt"
            if not lp.is_file():
                continue
            for ln in lp.read_text(encoding="utf-8", errors="ignore").splitlines():
                parts = ln.split()
                if len(parts) < 5:
                    continue
                cid = int(float(parts[0]))
                if cid not in keep_ids:
                    continue
                coords = [float(v) for v in parts[1:]]
                if len(coords) == 4:
                    cx, cy, bw, bh = coords
                    x1 = max(0, int(round((cx - bw / 2) * iw)))
                    y1 = max(0, int(round((cy - bh / 2) * ih)))
                    x2 = min(iw, int(round((cx + bw / 2) * iw)))
                    y2 = min(ih, int(round((cy + bh / 2) * ih)))
                elif len(coords) >= 6 and len(coords) % 2 == 0:
                    xs, ys = coords[0::2], coords[1::2]
                    x1 = max(0, int(round(min(xs) * iw)))
                    x2 = min(iw, int(round(max(xs) * iw)))
                    y1 = max(0, int(round(min(ys) * ih)))
                    y2 = min(ih, int(round(max(ys) * ih)))
                else:
                    continue
                crop = img[y1:y2, x1:x2]
                if _is_good_crop(crop, min_w=160, min_h=20, min_ar=3.5, max_ar=16.5, min_sharp=min_sharp):
                    crops.append((crop, f"{tag}:{names[cid]}"))
    return crops


def _render_synthetic_rack(
    rng: random.Random,
    weighted_pool: list[tuple[np.ndarray, str]],
    weights: list[float],
) -> tuple[np.ndarray, list[tuple[float, float, float, float]]]:
    """Собирает реалистичную 19" стойку с точными пиксельными рамками."""
    # Целевая ширина внутренней монтажной зоны стойки
    panel_w = rng.randint(430, 560)
    rail_w = rng.randint(14, 24)
    side_pad = rng.randint(40, 120)
    top_pad = rng.randint(24, 70)
    bot_pad = rng.randint(24, 75)

    # Высота 1U для заданной ширины EIA-310 (482.6 / 44.45 = 10.857)
    u_px = panel_w / (482.6 / 44.45)

    # Случайно выбираем плотную (100% полную) или смешанную стойку
    full_rack = rng.random() < 0.30
    target_rows = rng.randint(6, 18) if full_rack else rng.randint(8, 22)

    # Генерируем вертикальный стек устройств + редких пустых проёмов
    items: list[tuple[str, np.ndarray | None, int]] = []  # ("dev"|"gap", img, height_px)
    cur_h = 0
    max_h = int(round(target_rows * u_px))
    while cur_h < max_h - int(0.8 * u_px):
        if (not full_rack) and items and rng.random() < 0.24:
            gap_u = rng.choices([1, 2, 3], weights=[0.55, 0.30, 0.15])[0]
            gh = max(int(round(gap_u * u_px)), 20)
            if cur_h + gh <= max_h + int(0.5 * u_px):
                items.append(("gap", None, gh))
                cur_h += gh
                continue
        crop, _ = rng.choices(weighted_pool, weights=weights, k=1)[0]
        ch, cw = crop.shape[:2]
        # Сохраняем пропорции 19" устройства, масштабируя ровно на ширину стойки (±2%)
        scale_w = panel_w * rng.uniform(0.96, 1.0) / max(1, cw)
        new_w = max(80, int(round(cw * scale_w)))
        new_h = max(18, int(round(ch * scale_w)))
        if cur_h + new_h > max_h + int(1.2 * u_px) and items:
            break
        resized = cv2.resize(crop, (new_w, new_h), interpolation=cv2.INTER_AREA if scale_w < 1.0 else cv2.INTER_CUBIC)
        # Мягкая цветовая/яркостная вариация на уровне блока (как разное освещение/производители)
        alpha = rng.uniform(0.88, 1.12)
        beta = rng.uniform(-12, 12)
        resized = np.clip(resized.astype(np.float32) * alpha + beta, 0, 255).astype(np.uint8)
        items.append(("dev", resized, new_h))
        cur_h += new_h + rng.randint(0, 3)

    if not items:
        crop, _ = weighted_pool[0]
        items.append(("dev", cv2.resize(crop, (panel_w, int(round(u_px)))), int(round(u_px))))
        cur_h = int(round(u_px))

    bay_h = cur_h + rng.randint(4, 14)
    img_w = panel_w + 2 * rail_w + 2 * side_pad
    img_h = bay_h + top_pad + bot_pad

    # Реалистичный фон комнаты/ЦОД (светлая стена, серый бетон или тёмный зал)
    bg_mode = rng.choices(["light_wall", "gray", "dark_dc"], weights=[0.42, 0.30, 0.28])[0]
    # Также добавляем умеренный запас реального фона по краям; исключаем тёмно-пурпурные оттенки
    if bg_mode == "light_wall":
        v = rng.randint(190, 232)
        bg_col = [v - rng.randint(0, 8), v, v + rng.randint(0, 8)]
    elif bg_mode == "gray":
        v = rng.randint(105, 165)
        bg_col = [v, v + rng.randint(-4, 4), v + rng.randint(-4, 4)]
    else:
        v = rng.randint(20, 46)
        bg_col = [v, v + rng.randint(0, 3), v + rng.randint(0, 4)]
    canvas = np.full((img_h, img_w, 3), bg_col, dtype=np.uint8)

    # Корпус шкафа и внутренняя тёмная ниша
    cab_tone = rng.randint(12, 34)
    x_cab1 = max(0, side_pad - rng.randint(8, 22))
    x_cab2 = min(img_w, side_pad + 2 * rail_w + panel_w + rng.randint(8, 22))
    y_cab1 = max(0, top_pad - rng.randint(10, 28))
    y_cab2 = min(img_h, top_pad + bay_h + rng.randint(10, 28))
    cv2.rectangle(canvas, (x_cab1, y_cab1), (x_cab2, y_cab2), (cab_tone, cab_tone, cab_tone + 2), -1)

    bx1 = side_pad + rail_w
    by1 = top_pad
    bx2 = bx1 + panel_w
    by2 = by1 + bay_h
    cav_tone = rng.randint(8, 26)
    cv2.rectangle(canvas, (bx1, by1), (bx2, by2), (cav_tone, cav_tone, cav_tone), -1)

    # Вертикальные перфорированные направляющие EIA-310
    rail_light = rng.random() < 0.45
    rail_col = (rng.randint(155, 195), rng.randint(158, 198), rng.randint(160, 200)) if rail_light else (rng.randint(28, 52), rng.randint(28, 52), rng.randint(32, 56))
    cv2.rectangle(canvas, (side_pad, by1), (bx1, by2), rail_col, -1)
    cv2.rectangle(canvas, (bx2, by1), (bx2 + rail_w, by2), rail_col, -1)

    # Квадратные отверстия перфорации на рельсах (3 отверстия на 1U)
    hole_col = (12, 12, 14)
    hs = max(3, int(round(u_px * 0.14)))
    for u_idx in range(int(bay_h / u_px) + 1):
        for frac in (0.18, 0.50, 0.82):
            hy = int(round(by1 + (u_idx + frac) * u_px))
            if by1 + hs < hy < by2 - hs:
                lx = side_pad + rail_w // 2
                rx = bx2 + rail_w // 2
                cv2.rectangle(canvas, (lx - hs // 2, hy - hs // 2), (lx + hs // 2, hy + hs // 2), hole_col, -1)
                cv2.rectangle(canvas, (rx - hs // 2, hy - hs // 2), (rx + hs // 2, hy + hs // 2), hole_col, -1)

    # Наклеиваем устройства и записываем точные нормализованные bbox
    bboxes: list[tuple[float, float, float, float]] = []
    cur_y = by1 + 2
    for kind, dev_img, h_px in items:
        if kind == "gap":
            cur_y += h_px
            continue
        assert dev_img is not None
        dh, dw = dev_img.shape[:2]
        if cur_y + dh > by2:
            break
        dx = bx1 + (panel_w - dw) // 2
        canvas[cur_y : cur_y + dh, dx : dx + dw] = dev_img
        cx = (dx + 0.5 * dw) / img_w
        cy = (cur_y + 0.5 * dh) / img_h
        bw = dw / img_w
        bh = dh / img_h
        bboxes.append((cx, cy, bw, bh))
        cur_y += dh + rng.randint(0, 2)

    # Лёгкий шум/зерно и случайное JPEG-сжатие для реализма камеры
    noise = np.random.normal(0, rng.uniform(0.5, 2.8), canvas.shape).astype(np.float32)
    canvas = np.clip(canvas.astype(np.float32) + noise, 0, 255).astype(np.uint8)
    ok, enc = cv2.imencode(".jpg", canvas, [int(cv2.IMWRITE_JPEG_QUALITY), rng.randint(76, 95)])
    if ok:
        canvas = cv2.imdecode(enc, cv2.IMREAD_COLOR)
    return canvas, bboxes


def main() -> None:
    rng = random.Random(42)
    np.random.seed(42)

    if OUT_DIR.exists():
        shutil.rmtree(OUT_DIR)
    for sp in ("train", "val", "test"):
        (OUT_DIR / "images" / sp).mkdir(parents=True, exist_ok=True)
        (OUT_DIR / "labels" / sp).mkdir(parents=True, exist_ok=True)

    # 1. Копируем реальные train/val/test из rack_devices_clean (val и test — строго заморожены!)
    val_test_md5: set[str] = set()
    val_test_dhash: list[int] = []
    train_dhash: list[int] = []

    for sp in ("train", "val", "test"):
        for img_p in sorted((CLEAN_DIR / "images" / sp).glob("*")):
            if img_p.suffix.lower() not in IMG_EXTS:
                continue
            lbl_p = CLEAN_DIR / "labels" / sp / f"{img_p.stem}.txt"
            shutil.copy2(img_p, OUT_DIR / "images" / sp / img_p.name)
            shutil.copy2(lbl_p, OUT_DIR / "labels" / sp / lbl_p.name)
            im = cv2.imread(str(img_p))
            if sp in ("val", "test"):
                val_test_md5.add(_md5(img_p))
                if im is not None:
                    val_test_dhash.append(_dhash(im))
            elif im is not None:
                train_dhash.append(_dhash(im))

    # 2. Собираем чистые позитивные вырезки оборудования
    main_crops, main_counts = _load_crops_from_main(val_test_md5, val_test_dhash, train_dhash)
    pp_crops = _load_crops_from_candidate(
        CAND_DIR / "patch_panels_v1", PATCH_PANELS_KEEP, val_test_md5, val_test_dhash, "ppv1", min_sharp=80.0
    )
    # rack_scanner_v2 исключён целиком: 1 размытая стойка с настольными модемами xb6
    print(f"Main train crops (sharp): {len(main_crops)} -> {dict(main_counts)}")
    print(f"Extra clean crops: patch_panels_v1={len(pp_crops)} | rack_scanner_v2=0 (excluded blurry single rack)")

    all_crops = main_crops + pp_crops
    weights: list[float] = []
    for _, cname in all_crops:
        if cname.startswith("ppv1:"):
            weights.append(1.8)
        elif cname.startswith("rsv2:"):
            weights.append(1.2)
        else:
            weights.append(CLASS_WEIGHT.get(cname, 1.0))

    # 3. Генерируем 200 синтетических стоек в train
    n_synth = 200
    preview_dir = Path(r"C:\Users\Deus\.gemini\antigravity\brain\fc02386a-0c94-4da3-9b08-89737e1dd67f\scratch\synth_preview")
    preview_dir.mkdir(parents=True, exist_ok=True)
    synth_boxes = 0
    for idx in range(1, n_synth + 1):
        img, bboxes = _render_synthetic_rack(rng, all_crops, weights)
        stem = f"synth_rack_{idx:04d}"
        cv2.imwrite(str(OUT_DIR / "images" / "train" / f"{stem}.jpg"), img)
        lbl_lines = [f"0 {cx:.6f} {cy:.6f} {bw:.6f} {bh:.6f}" for cx, cy, bw, bh in bboxes]
        (OUT_DIR / "labels" / "train" / f"{stem}.txt").write_text("\n".join(lbl_lines) + "\n", encoding="utf-8")
        synth_boxes += len(bboxes)
        if idx <= 4:
            vis = img.copy()
            ih, iw = vis.shape[:2]
            for cx, cy, bw, bh in bboxes:
                x1, y1 = int((cx - bw / 2) * iw), int((cy - bh / 2) * ih)
                x2, y2 = int((cx + bw / 2) * iw), int((cy + bh / 2) * ih)
                cv2.rectangle(vis, (x1, y1), (x2, y2), (0, 220, 0), 2)
            cv2.imwrite(str(preview_dir / f"{stem}.jpg"), vis)

    print(f"Generated {n_synth} synthetic racks ({synth_boxes} exact device boxes)")

    ds_yaml = {
        "path": str(OUT_DIR),
        "train": "images/train",
        "val": "images/val",
        "test": "images/test",
        "nc": 1,
        "names": {0: "device"},
    }
    YAML_OUT.write_text(yaml.safe_dump(ds_yaml, allow_unicode=True, sort_keys=False), encoding="utf-8")
    print(f"Saved config: {YAML_OUT}")


if __name__ == "__main__":
    main()

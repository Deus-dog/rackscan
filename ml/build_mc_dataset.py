"""Сборка 11-классового датасета `rack_devices_mc` (строго без утечек в val/test).

Классы (11 шт., `Empty` исключён в фон):
  0: closed_unit   (Closed Unit / заглушка)
  1: firewall      (Firewall)
  2: gateway       (Gateway)
  3: pdu           (PDU)
  4: psu           (PSU)
  5: patch_panel   (Patch Panel)
  6: router        (Router)
  7: server        (Server)
  8: storage_unit  (Storage Unit)
  9: switch        (Switch)
  10: ups          (UPS)

Гарантии честной оценки:
  - Все 64 фото `val` и 63 фото `test` сопоставляются с `rack_devices_clean` по MD5/dHash
    (100% идентичные изображения и имена файлов — прямое сравнение с v3/v4!).
  - Синтетические Copy-Paste стойки (200 шт.) собираются СТРОГО из вырезок `train`
    плюс чистые недублирующиеся вырезки `switch`/`patch-panel`/`blanking-panel`
    из `patch_panels_v1` (с сохранением точного класса каждой вырезки).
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
OUT_DIR = ROOT / "datasets" / "rack_devices_mc"
YAML_OUT = ROOT / "dataset_mc.yaml"

IMG_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}

MC_CLASSES = [
    "closed_unit",
    "firewall",
    "gateway",
    "pdu",
    "psu",
    "patch_panel",
    "router",
    "server",
    "storage_unit",
    "switch",
    "ups",
]
MC_TO_ID = {name: i for i, name in enumerate(MC_CLASSES)}

RAW_NAME_TO_MC = {
    "Closed Unit": "closed_unit",
    "Firewall": "firewall",
    "Gateway": "gateway",
    "PDU": "pdu",
    "PSU": "psu",
    "Patch Panel": "patch_panel",
    "Router": "router",
    "Server": "server",
    "Storage Unit": "storage_unit",
    "Switch": "switch",
    "UPS": "ups",
}

PP_NAME_TO_MC = {
    "switch": "switch",
    "patch-panel": "patch_panel",
    "blanking-panel": "closed_unit",
}

# Усиленные веса для редких классов (компенсируем перекос 20:1 в многоклассовой задаче)
CLASS_WEIGHT = {
    "psu": 6.5,
    "firewall": 6.0,
    "gateway": 5.5,
    "storage_unit": 6.5,
    "ups": 5.0,
    "server": 3.5,
    "pdu": 3.5,
    "router": 3.2,
    "patch_panel": 1.1,
    "switch": 1.0,
    "closed_unit": 0.9,
}


def _md5(path: Path) -> str:
    return hashlib.md5(path.read_bytes()).hexdigest()


def _dhash(img: np.ndarray) -> int:
    g = cv2.resize(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY), (9, 8))
    return int("".join("1" if g[r, c] > g[r, c + 1] else "0" for r in range(8) for c in range(8)), 2)


def _hamming(a: int, b: int) -> int:
    return bin(a ^ b).count("1")


def _laplacian_var(img: np.ndarray) -> float:
    return float(cv2.Laplacian(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY), cv2.CV_64F).var())


def _is_clean_box(cx: float, cy: float, bw: float, bh: float, iw: int, ih: int) -> bool:
    if not (0.0 <= cx <= 1.0 and 0.0 <= cy <= 1.0 and 0.0 < bw <= 1.0 and 0.0 < bh <= 1.0):
        return False
    w_px = bw * iw
    h_px = bh * ih
    if w_px < 10 or h_px < 6:
        return False
    ar = w_px / max(h_px, 1e-3)
    if ar > 45.0 or ar < 0.08:
        return False
    return True


def _is_good_crop(crop: np.ndarray, min_w: int = 160, min_h: int = 20, min_ar: float = 2.0, max_ar: float = 16.5, min_sharp: float = 60.0) -> bool:
    if crop is None or crop.size == 0:
        return False
    h, w = crop.shape[:2]
    if w < min_w or h < min_h:
        return False
    ar = w / max(1, h)
    if not (min_ar <= ar <= max_ar):
        return False
    return _laplacian_var(crop) >= min_sharp


def _render_synthetic_rack_mc(
    rng: random.Random,
    weighted_pool: list[tuple[np.ndarray, int]],
    weights: list[float],
) -> tuple[np.ndarray, list[tuple[int, float, float, float, float]]]:
    panel_w = rng.randint(430, 560)
    rail_w = rng.randint(14, 24)
    side_pad = rng.randint(40, 120)
    top_pad = rng.randint(24, 70)
    bot_pad = rng.randint(24, 75)
    u_px = panel_w / (482.6 / 44.45)

    full_rack = rng.random() < 0.28
    target_rows = rng.randint(6, 18) if full_rack else rng.randint(8, 22)

    items: list[tuple[str, np.ndarray | None, int, int]] = []
    cur_h = 0
    max_h = int(round(target_rows * u_px))
    while cur_h < max_h - int(0.8 * u_px):
        if (not full_rack) and items and rng.random() < 0.22:
            gap_u = rng.choices([1, 2, 3], weights=[0.55, 0.30, 0.15])[0]
            gh = max(int(round(gap_u * u_px)), 20)
            if cur_h + gh <= max_h + int(0.5 * u_px):
                items.append(("gap", None, -1, gh))
                cur_h += gh
                continue
        crop, cid = rng.choices(weighted_pool, weights=weights, k=1)[0]
        ch, cw = crop.shape[:2]
        scale_w = panel_w * rng.uniform(0.96, 1.0) / max(1, cw)
        new_w = max(80, int(round(cw * scale_w)))
        new_h = max(18, int(round(ch * scale_w)))
        if cur_h + new_h > max_h + int(1.2 * u_px) and items:
            break
        resized = cv2.resize(crop, (new_w, new_h), interpolation=cv2.INTER_AREA if scale_w < 1.0 else cv2.INTER_CUBIC)
        alpha = rng.uniform(0.88, 1.12)
        beta = rng.uniform(-12, 12)
        resized = np.clip(resized.astype(np.float32) * alpha + beta, 0, 255).astype(np.uint8)
        items.append(("dev", resized, cid, new_h))
        cur_h += new_h + rng.randint(0, 3)

    if not items:
        crop, cid = weighted_pool[0]
        items.append(("dev", cv2.resize(crop, (panel_w, int(round(u_px)))), cid, int(round(u_px))))
        cur_h = int(round(u_px))

    bay_h = cur_h + rng.randint(4, 14)
    img_w = panel_w + 2 * rail_w + 2 * side_pad
    img_h = bay_h + top_pad + bot_pad

    bg_mode = rng.choices(["light_wall", "gray", "dark_dc"], weights=[0.42, 0.30, 0.28])[0]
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

    rail_light = rng.random() < 0.45
    rail_col = (
        (rng.randint(155, 195), rng.randint(158, 198), rng.randint(160, 200))
        if rail_light
        else (rng.randint(28, 52), rng.randint(28, 52), rng.randint(32, 56))
    )
    cv2.rectangle(canvas, (side_pad, by1), (bx1, by2), rail_col, -1)
    cv2.rectangle(canvas, (bx2, by1), (bx2 + rail_w, by2), rail_col, -1)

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

    bboxes: list[tuple[int, float, float, float, float]] = []
    cur_y = by1 + 2
    for kind, dev_img, cid, h_px in items:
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
        bboxes.append((cid, cx, cy, bw, bh))
        cur_y += dh + rng.randint(0, 2)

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

    # 1. Индексируем raw/rack_devices по MD5 и dHash
    raw_cfg = yaml.safe_load((RAW_MAIN / "data.yaml").read_text(encoding="utf-8"))
    raw_names = raw_cfg["names"]

    raw_by_md5: dict[str, tuple[Path, Path]] = {}
    raw_entries: list[tuple[int, Path, Path]] = []
    for sp in ("train", "valid", "test"):
        img_dir = RAW_MAIN / sp / "images"
        lbl_dir = RAW_MAIN / sp / "labels"
        for img_p in sorted(img_dir.glob("*")):
            if img_p.suffix.lower() not in IMG_EXTS:
                continue
            lbl_p = lbl_dir / f"{img_p.stem}.txt"
            if not lbl_p.is_file():
                continue
            digest = _md5(img_p)
            raw_by_md5[digest] = (img_p, lbl_p)
            im = cv2.imread(str(img_p))
            if im is not None:
                raw_entries.append((_dhash(im), img_p, lbl_p))

    def _find_raw_match(clean_img_p: Path, im: np.ndarray) -> tuple[Path, Path]:
        digest = _md5(clean_img_p)
        if digest in raw_by_md5:
            return raw_by_md5[digest]
        dh = _dhash(im)
        best = min(raw_entries, key=lambda e: _hamming(dh, e[0]))
        if _hamming(dh, best[0]) > 2:
            raise RuntimeError(f"Не найдено точное совпадение для {clean_img_p} (min hamming={_hamming(dh, best[0])})")
        return best[1], best[2]

    val_test_md5: set[str] = set()
    val_test_dhash: list[int] = []
    split_counts: dict[str, Counter] = {"train": Counter(), "val": Counter(), "test": Counter()}
    real_img_counts: Counter = Counter()
    crops: list[tuple[np.ndarray, int]] = []
    crop_counts: Counter = Counter()

    for sp in ("train", "val", "test"):
        for clean_img_p in sorted((CLEAN_DIR / "images" / sp).glob("*")):
            if clean_img_p.suffix.lower() not in IMG_EXTS:
                continue
            im = cv2.imread(str(clean_img_p))
            if im is None:
                continue
            ih, iw = im.shape[:2]
            raw_img_p, raw_lbl_p = _find_raw_match(clean_img_p, im)

            if sp in ("val", "test"):
                val_test_md5.add(_md5(clean_img_p))
                val_test_md5.add(_md5(raw_img_p))
                val_test_dhash.append(_dhash(im))

            shutil.copy2(clean_img_p, OUT_DIR / "images" / sp / clean_img_p.name)
            real_img_counts[sp] += 1

            out_lines: list[str] = []
            for ln in raw_lbl_p.read_text(encoding="utf-8", errors="ignore").splitlines():
                parts = ln.split()
                if len(parts) < 5:
                    continue
                rcid = int(float(parts[0]))
                if rcid >= len(raw_names):
                    continue
                rname = raw_names[rcid]
                mc_name = RAW_NAME_TO_MC.get(rname)
                if mc_name is None:
                    continue
                cx, cy, bw, bh = [float(v) for v in parts[1:5]]
                if not _is_clean_box(cx, cy, bw, bh, iw, ih):
                    continue
                cid = MC_TO_ID[mc_name]
                out_lines.append(f"{cid} {cx:.6f} {cy:.6f} {bw:.6f} {bh:.6f}")
                split_counts[sp][mc_name] += 1

                if sp == "train":
                    x1 = max(0, int(round((cx - bw / 2) * iw)))
                    y1 = max(0, int(round((cy - bh / 2) * ih)))
                    x2 = min(iw, int(round((cx + bw / 2) * iw)))
                    y2 = min(ih, int(round((cy + bh / 2) * ih)))
                    crop = im[y1:y2, x1:x2]
                    if _is_good_crop(crop, min_w=200, min_h=22, min_ar=2.2, max_ar=16.0, min_sharp=65.0):
                        crops.append((crop, cid))
                        crop_counts[mc_name] += 1

            (OUT_DIR / "labels" / sp / f"{clean_img_p.stem}.txt").write_text(
                ("\n".join(out_lines) + "\n") if out_lines else "",
                encoding="utf-8",
            )

    # 2. Добавляем чистые позитивные вырезки из patch_panels_v1 (без целых неполно-размеченных кадров!)
    pp_dir = CAND_DIR / "patch_panels_v1"
    pp_added: Counter = Counter()
    if (pp_dir / "data.yaml").is_file():
        pp_cfg = yaml.safe_load((pp_dir / "data.yaml").read_text(encoding="utf-8"))
        pp_names = pp_cfg["names"]
        seen_md5: set[str] = set()
        for sp in ("train", "valid", "test"):
            img_dir = pp_dir / sp / "images"
            lbl_dir = pp_dir / sp / "labels"
            if not img_dir.is_dir():
                continue
            for img_p in sorted(img_dir.glob("*")):
                if img_p.suffix.lower() not in IMG_EXTS:
                    continue
                digest = _md5(img_p)
                if digest in seen_md5 or digest in val_test_md5:
                    continue
                seen_md5.add(digest)
                im = cv2.imread(str(img_p))
                if im is None:
                    continue
                dh = _dhash(im)
                if any(_hamming(dh, edh) <= 6 for edh in val_test_dhash):
                    continue
                ih, iw = im.shape[:2]
                lp = lbl_dir / f"{img_p.stem}.txt"
                if not lp.is_file():
                    continue
                for ln in lp.read_text(encoding="utf-8", errors="ignore").splitlines():
                    parts = ln.split()
                    if len(parts) < 5:
                        continue
                    pcid = int(float(parts[0]))
                    if pcid >= len(pp_names):
                        continue
                    mc_name = PP_NAME_TO_MC.get(pp_names[pcid].strip().lower())
                    if mc_name is None:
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
                        x1, x2 = max(0, int(round(min(xs) * iw))), min(iw, int(round(max(xs) * iw)))
                        y1, y2 = max(0, int(round(min(ys) * ih))), min(ih, int(round(max(ys) * ih)))
                    else:
                        continue
                    crop = im[y1:y2, x1:x2]
                    if _is_good_crop(crop, min_w=160, min_h=20, min_ar=3.5, max_ar=16.5, min_sharp=80.0):
                        crops.append((crop, MC_TO_ID[mc_name]))
                        pp_added[mc_name] += 1

    # 3. Генерируем 200 синтетических многоклассовых стоек в train
    weights = [CLASS_WEIGHT.get(MC_CLASSES[cid], 1.0) for _, cid in crops]
    n_synth = 200
    synth_counts: Counter = Counter()
    for idx in range(1, n_synth + 1):
        img, bboxes = _render_synthetic_rack_mc(rng, crops, weights)
        stem = f"synth_mc_{idx:04d}"
        cv2.imwrite(str(OUT_DIR / "images" / "train" / f"{stem}.jpg"), img)
        lines = [f"{cid} {cx:.6f} {cy:.6f} {bw:.6f} {bh:.6f}" for cid, cx, cy, bw, bh in bboxes]
        (OUT_DIR / "labels" / "train" / f"{stem}.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
        for cid, *_ in bboxes:
            synth_counts[MC_CLASSES[cid]] += 1

    print(f"Real images matched cleanly: {dict(real_img_counts)}")
    for sp in ("train", "val", "test"):
        total = sum(split_counts[sp].values())
        print(f"  Real {sp} ({total} boxes): {dict(sorted(split_counts[sp].items()))}")
    print(f"Sharp train crops (main): {sum(crop_counts.values())} -> {dict(sorted(crop_counts.items()))}")
    print(f"Extra clean crops (ppv1): {sum(pp_added.values())} -> {dict(sorted(pp_added.items()))}")
    print(f"Synthetic train racks: {n_synth} ({sum(synth_counts.values())} boxes) -> {dict(sorted(synth_counts.items()))}")

    ds_yaml = {
        "path": str(OUT_DIR),
        "train": "images/train",
        "val": "images/val",
        "test": "images/test",
        "nc": len(MC_CLASSES),
        "names": {i: name for i, name in enumerate(MC_CLASSES)},
    }
    YAML_OUT.write_text(yaml.safe_dump(ds_yaml, allow_unicode=True, sort_keys=False), encoding="utf-8")
    print(f"Saved config: {YAML_OUT}")


if __name__ == "__main__":
    main()

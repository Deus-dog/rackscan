"""Генерирует 3 реалистичные синтетические демо-стойки (42U, 24U, 12U) для проверки UI и API.

Все изображения явно помечены в manifest.json как синтетические (is_synthetic: true)
и используются только для демонстрации геометрии EIA-310, упаковки 1U/2U и 3D-визуализации.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.constants import EIA_PANEL_WIDTH_MM, UNIT_HEIGHT_MM

OUT_DIR = ROOT / "backend" / "samples"


def _draw_device(
    canvas: np.ndarray,
    x0: int,
    y0: int,
    w: int,
    h: int,
    kind: str,
    rng: np.random.Generator,
) -> None:
    """Рисует аккуратную лицевую панель 19" устройства (сервер, коммутатор, ИБП, патч-панель)."""
    palettes = {
        "switch": ((56, 62, 72), (76, 84, 96)),
        "patch": ((40, 44, 52), (55, 60, 70)),
        "server": ((68, 72, 80), (96, 102, 112)),
        "storage": ((50, 56, 66), (78, 86, 98)),
        "ups": ((34, 38, 46), (52, 58, 68)),
        "organizer": ((46, 50, 58), (62, 68, 78)),
    }
    base_c, hi_c = palettes.get(kind, palettes["server"])
    # Небольшой зазор по высоте между устройствами, как в реальных стойках
    pad_y = max(2, int(h * 0.04))
    yy0 = y0 + pad_y
    yy1 = y0 + h - pad_y
    if yy1 <= yy0 + 4:
        yy0, yy1 = y0, y0 + h

    # Основной корпус с лёгким вертикальным градиентом
    for yy in range(yy0, yy1):
        t = (yy - yy0) / max(1, yy1 - yy0 - 1)
        shade = 1.0 - 0.22 * abs(t - 0.35)
        color = tuple(int(np.clip(c * shade, 0, 255)) for c in hi_c)
        cv2.line(canvas, (x0, yy), (x0 + w, yy), color, 1)

    # Крепёжные «уши» слева и справа (ширина ~4%)
    ear_w = max(8, int(w * 0.036))
    cv2.rectangle(canvas, (x0, yy0), (x0 + ear_w, yy1), base_c, -1)
    cv2.rectangle(canvas, (x0 + w - ear_w, yy0), (x0 + w, yy1), base_c, -1)
    # Винты
    for ex in (x0 + ear_w // 2, x0 + w - ear_w // 2):
        for ey in (yy0 + max(5, (yy1 - yy0) // 4), yy1 - max(5, (yy1 - yy0) // 4)):
            cv2.circle(canvas, (ex, ey), 2, (195, 202, 212), -1)

    ix0 = x0 + ear_w + 6
    ix1 = x0 + w - ear_w - 6
    ih = yy1 - yy0

    # Детали в зависимости от типа устройства
    if kind in ("switch", "patch"):
        port_h = max(7, min(14, int(ih * 0.34)))
        port_w = max(7, int((ix1 - ix0) / 34))
        gap = max(2, port_w // 3)
        py = yy0 + (ih - port_h) // 2
        px = ix0 + 8
        count = 0
        while px + port_w < ix1 - 54 and count < 24:
            if count > 0 and count % 8 == 0:
                px += gap * 3
            cv2.rectangle(canvas, (px, py), (px + port_w, py + port_h), (20, 24, 28), -1)
            cv2.rectangle(canvas, (px, py), (px + port_w, py + port_h), (120, 128, 140), 1)
            if kind == "switch" and rng.random() > 0.25:
                led = (70, 225, 110) if rng.random() > 0.15 else (60, 195, 250)
                cv2.circle(canvas, (px + port_w // 2, max(yy0 + 3, py - 3)), 1, led, -1)
            px += port_w + gap
            count += 1
        # SFP-слоты справа
        for k in range(4):
            sx = ix1 - 12 - k * (port_w + 4)
            cv2.rectangle(canvas, (sx - port_w, py), (sx, py + port_h), (28, 34, 42), -1)
            cv2.rectangle(canvas, (sx - port_w, py), (sx, py + port_h), (150, 160, 175), 1)

    elif kind == "server":
        # Дисковые корзины (bays)
        bays = 8 if h < 70 else 12
        bay_w = max(14, (ix1 - ix0 - 65) // bays)
        by0 = yy0 + max(4, int(ih * 0.16))
        by1 = yy1 - max(4, int(ih * 0.16))
        for b in range(bays):
            bx0 = ix0 + 4 + b * bay_w
            bx1 = bx0 + bay_w - 4
            if bx1 >= ix1 - 56:
                break
            cv2.rectangle(canvas, (bx0, by0), (bx1, by1), (36, 40, 48), -1)
            cv2.rectangle(canvas, (bx0, by0), (bx1, by1), (130, 138, 150), 1)
            # Перфорация диска
            for vy in range(by0 + 4, by1 - 3, 5):
                cv2.line(canvas, (bx0 + 3, vy), (bx1 - 3, vy), (22, 24, 30), 2)
            # Синий / зелёный индикатор
            cv2.rectangle(canvas, (bx0 + 3, by0 + 2), (bx0 + 7, by0 + 5), (245, 190, 65), -1)
            cv2.circle(canvas, (bx1 - 5, by0 + 4), 2, (80, 230, 120), -1)
        # Кнопка питания и статус-панель справа
        cv2.circle(canvas, (ix1 - 24, (yy0 + yy1) // 2), 4, (235, 185, 60), -1)
        cv2.rectangle(canvas, (ix1 - 44, by0 + 2), (ix1 - 34, by0 + 10), (90, 220, 120), -1)

    elif kind == "storage":
        # 4U массив дисков с сеткой 4x3
        cols, rows = 6, 3
        cw = (ix1 - ix0 - 28) // cols
        ch = max(10, (ih - 18) // rows)
        for r in range(rows):
            for c in range(cols):
                bx0 = ix0 + 8 + c * cw
                by0 = yy0 + 8 + r * ch
                bx1 = bx0 + cw - 5
                by1 = by0 + ch - 4
                cv2.rectangle(canvas, (bx0, by0), (bx1, by1), (28, 32, 40), -1)
                cv2.rectangle(canvas, (bx0, by0), (bx1, by1), (135, 145, 158), 1)
                cv2.circle(canvas, (bx0 + 6, (by0 + by1) // 2), 2, (80, 225, 120), -1)
                cv2.line(canvas, (bx0 + 14, (by0 + by1) // 2), (bx1 - 8, (by0 + by1) // 2), (165, 175, 190), 2)

    elif kind == "ups":
        # ЖК-дисплей + вертикальные вентиляционные щели
        lcd_x0 = ix0 + 18
        lcd_x1 = lcd_x0 + max(42, int((ix1 - ix0) * 0.16))
        lcd_y0 = yy0 + max(6, int(ih * 0.22))
        lcd_y1 = yy1 - max(6, int(ih * 0.22))
        cv2.rectangle(canvas, (lcd_x0, lcd_y0), (lcd_x1, lcd_y1), (195, 145, 55), -1)
        cv2.rectangle(canvas, (lcd_x0, lcd_y0), (lcd_x1, lcd_y1), (235, 210, 140), 1)
        # Индикаторы заряда
        for k in range(5):
            lx = lcd_x1 + 14 + k * 9
            cv2.rectangle(canvas, (lx, lcd_y0 + 2), (lx + 5, lcd_y1 - 2), (80, 225, 110), -1)
        # Вентиляция
        vx = lcd_x1 + 78
        while vx < ix1 - 14:
            cv2.line(canvas, (vx, yy0 + 6), (vx, yy1 - 6), (18, 20, 24), 3)
            vx += 8

    elif kind == "organizer":
        # Гребёнка кабельного органайзера
        step = max(14, (ix1 - ix0) // 18)
        for ox in range(ix0 + 10, ix1 - 10, step):
            cv2.rectangle(canvas, (ox, yy0 + 4), (ox + 5, yy1 - 4), (110, 118, 130), -1)

    # Тонкая верхняя и нижняя кромки корпуса для реалистичности
    cv2.rectangle(canvas, (x0, yy0), (x0 + w, yy1), (125, 132, 145), 1)
    cv2.line(canvas, (x0 + 1, yy0 + 1), (x0 + w - 1, yy0 + 1), (170, 178, 190), 1)


def _render_rack(
    n_u: int,
    layout: list[tuple[int, int, str]],  # (u_start, u_end, kind) снизу вверх
    seed: int,
    tilt_px: int = 0,
) -> tuple[np.ndarray, int, int, int, int]:
    """Рисует стойку на светлом минималистичном фоне с опциональным наклоном перспективы."""
    rng = np.random.default_rng(seed)
    unit_px = 26 if n_u >= 36 else (34 if n_u >= 20 else 48)
    rack_w = int(round(unit_px * (EIA_PANEL_WIDTH_MM / UNIT_HEIGHT_MM)))
    rack_h = n_u * unit_px

    pad_x = 120
    pad_y = 70
    frame_t = 26
    canvas_w = rack_w + 2 * (pad_x + frame_t)
    canvas_h = rack_h + 2 * (pad_y + frame_t)

    # Светлый студийный градиентный фон
    canvas = np.zeros((canvas_h, canvas_w, 3), dtype=np.uint8)
    for y in range(canvas_h):
        t = y / max(1, canvas_h - 1)
        val = int(242 - 18 * t)
        canvas[y, :] = (val + 4, val + 1, val - 2)

    rx0 = pad_x + frame_t
    ry0 = pad_y + frame_t
    rx1 = rx0 + rack_w
    ry1 = ry0 + rack_h

    # Внешний корпус шкафа
    cv2.rectangle(canvas, (rx0 - frame_t, ry0 - frame_t), (rx1 + frame_t, ry1 + frame_t), (28, 30, 34), -1)
    cv2.rectangle(canvas, (rx0 - frame_t, ry0 - frame_t), (rx1 + frame_t, ry1 + frame_t), (90, 96, 108), 2)

    # Тёмная внутренняя пустая ниша
    cv2.rectangle(canvas, (rx0, ry0), (rx1, ry1), (12, 13, 16), -1)

    # Боковые вертикальные рельсы с перфорацией под 1U
    rail_w = max(8, int(rack_w * 0.036))
    for rx in (rx0, rx1 - rail_w):
        cv2.rectangle(canvas, (rx, ry0), (rx + rail_w, ry1), (24, 26, 30), -1)
        for u in range(n_u):
            uy = ry0 + u * unit_px
            for dy in (int(unit_px * 0.25), int(unit_px * 0.5), int(unit_px * 0.75)):
                cv2.rectangle(
                    canvas,
                    (rx + rail_w // 2 - 2, uy + dy - 2),
                    (rx + rail_w // 2 + 2, uy + dy + 2),
                    (52, 56, 62),
                    -1,
                )

    # Рисуем устройства строго по их слотам (снизу вверх -> координаты y сверху вниз)
    occupied = set()
    for u_start, u_end, kind in layout:
        for u in range(u_start, u_end + 1):
            occupied.add(u)
        y_top = ry0 + (n_u - u_end) * unit_px
        dev_h = (u_end - u_start + 1) * unit_px
        _draw_device(canvas, rx0, y_top, rack_w, dev_h, kind, rng)

    # Лёгкая реалистичная зернистость матрицы камеры
    noise = rng.normal(0, 1.3, canvas.shape).astype(np.float32)
    canvas = np.clip(canvas.astype(np.float32) + noise, 0, 255).astype(np.uint8)

    if tilt_px > 0:
        src = np.array([[rx0, ry0], [rx1, ry0], [rx1, ry1], [rx0, ry1]], dtype=np.float32)
        dst = np.array(
            [
                [rx0 + tilt_px, ry0 + tilt_px // 2],
                [rx1 - tilt_px, ry0 + tilt_px // 2],
                [rx1 + tilt_px // 3, ry1 - tilt_px // 4],
                [rx0 - tilt_px // 3, ry1 - tilt_px // 4],
            ],
            dtype=np.float32,
        )
        # Применяем перспективу ко всему холсту
        full_src = np.array([[0, 0], [canvas_w, 0], [canvas_w, canvas_h], [0, canvas_h]], dtype=np.float32)
        full_dst = np.array(
            [
                [tilt_px, tilt_px // 2],
                [canvas_w - tilt_px, tilt_px // 2],
                [canvas_w, canvas_h],
                [0, canvas_h],
            ],
            dtype=np.float32,
        )
        M = cv2.getPerspectiveTransform(full_src, full_dst)
        canvas = cv2.warpPerspective(
            canvas,
            M,
            (canvas_w, canvas_h),
            borderMode=cv2.BORDER_CONSTANT,
            borderValue=(232, 232, 232),
        )
        _ = (src, dst)

    # Считаем эталонные свободные окна и максимум 1U/2U
    occ_u = len(occupied)
    free_u = n_u - occ_u
    max_2u = 0
    run = 0
    for u in range(1, n_u + 1):
        if u not in occupied:
            run += 1
        else:
            max_2u += run // 2
            run = 0
    max_2u += run // 2
    return canvas, occ_u, free_u, free_u, max_2u


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    specs = [
        {
            "id": "rack-42u-dc",
            "title": "ЦОД-стойка 42U (демо)",
            "description": "Смешанная нагрузка: серверы, СХД 4U, коммутаторы, ИБП и окна под 1U/2U.",
            "rack_height_u": 42,
            "filename": "rack_42u_dc.jpg",
            "seed": 101,
            "tilt_px": 0,
            "layout": [
                (1, 2, "ups"),
                (3, 4, "ups"),
                (7, 10, "storage"),
                (11, 12, "server"),
                (13, 14, "server"),
                (16, 17, "server"),
                (21, 22, "server"),
                (23, 23, "switch"),
                (24, 24, "organizer"),
                (25, 25, "patch"),
                (30, 31, "server"),
                (32, 32, "switch"),
                (35, 35, "patch"),
                (36, 36, "organizer"),
                (37, 37, "switch"),
                (40, 41, "server"),
                (42, 42, "patch"),
            ],
        },
        {
            "id": "rack-24u-office",
            "title": "Офисная стойка 24U (демо)",
            "description": "Нечётные свободные окна — наглядно видна разница между местами под 1U и 2U.",
            "rack_height_u": 24,
            "filename": "rack_24u_office.jpg",
            "seed": 202,
            "tilt_px": 0,
            "layout": [
                (1, 2, "ups"),
                (6, 7, "server"),
                (9, 9, "switch"),
                (10, 10, "organizer"),
                (11, 11, "patch"),
                (15, 16, "server"),
                (19, 19, "switch"),
                (22, 22, "patch"),
                (23, 23, "organizer"),
                (24, 24, "switch"),
            ],
        },
        {
            "id": "rack-12u-lab",
            "title": "Настенный шкаф 12U (демо)",
            "description": "Компактная стойка 12U с лёгкой перспективой съёмки снизу вверх.",
            "rack_height_u": 12,
            "filename": "rack_12u_lab.jpg",
            "seed": 303,
            "tilt_px": 18,
            "layout": [
                (1, 2, "ups"),
                (5, 5, "server"),
                (8, 8, "organizer"),
                (9, 9, "switch"),
                (12, 12, "patch"),
            ],
        },
    ]

    manifest = []
    for spec in specs:
        img, occ_u, free_u, max_1u, max_2u = _render_rack(
            n_u=spec["rack_height_u"],
            layout=spec["layout"],
            seed=spec["seed"],
            tilt_px=spec["tilt_px"],
        )
        out_path = OUT_DIR / spec["filename"]
        cv2.imwrite(str(out_path), img, [int(cv2.IMWRITE_JPEG_QUALITY), 92])
        manifest.append(
            {
                "id": spec["id"],
                "title": spec["title"],
                "description": spec["description"],
                "rack_height_u": spec["rack_height_u"],
                "expected_occupied_u": occ_u,
                "expected_free_u": free_u,
                "expected_max_1u": max_1u,
                "expected_max_2u": max_2u,
                "is_synthetic": True,
                "filename": spec["filename"],
            }
        )
        print(
            f"Generated {out_path.name}: {spec['rack_height_u']}U | "
            f"occupied={occ_u}U free={free_u}U max_1U={max_1u} max_2U={max_2u}"
        )

    (OUT_DIR / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()

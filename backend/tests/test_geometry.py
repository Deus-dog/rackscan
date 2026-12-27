"""Юнит-тесты геометрии EIA-310, гомографии, окон и упаковки 1U/2U."""

from __future__ import annotations

import sys
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.constants import EIA_PANEL_WIDTH_MM, UNIT_HEIGHT_MM
from app.geometry import (
    check_mixed_packing,
    evaluate_rack_geometry,
    find_free_windows,
    refine_rack_from_devices,
)
from app.schemas import Point2D, SlotState


def _rect_corners(x1: float, y1: float, x2: float, y2: float) -> list[Point2D]:
    return [
        Point2D(x=x1, y=y1),
        Point2D(x=x2, y=y1),
        Point2D(x=x2, y=y2),
        Point2D(x=x1, y=y2),
    ]


def test_exact_10u_rack_slots_and_packing():
    # Идеальная фронтальная 10U стойка: 1 мм = 1 px
    w = EIA_PANEL_WIDTH_MM
    h = 10 * UNIT_HEIGHT_MM
    corners = _rect_corners(0, 0, w, h)

    # Устройства (нумерация сверху вниз в px):
    # - 1U вверху -> U10
    # - 2U в слотах U6-U7 -> сверху это [3U..5U] от потолка
    # - 1U внизу -> U1
    raw = [
        {"id": "D1", "confidence": 0.95, "bbox_px": [0, 0.4, w, UNIT_HEIGHT_MM - 0.4]},
        {"id": "D2", "confidence": 0.91, "bbox_px": [0, 3 * UNIT_HEIGHT_MM + 0.4, w, 5 * UNIT_HEIGHT_MM - 0.4]},
        {"id": "D3", "confidence": 0.93, "bbox_px": [0, 9 * UNIT_HEIGHT_MM + 0.4, w, 10 * UNIT_HEIGHT_MM - 0.4]},
    ]

    devices, slots, windows, packing, mix, capacity, summary, warnings, _ = evaluate_rack_geometry(
        raw_devices=raw,
        corners=corners,
        corners_source="manual",
        rack_height_u=10,
        target_u=2,
        req_1u=2,
        req_2u=2,
    )

    assert summary.rack_height_u == 10
    assert summary.occupied_u == 4
    assert summary.free_u == 6
    assert summary.conflict_u == 0
    assert summary.largest_free_window_u == 4

    # Свободные окна снизу вверх: U2-U5 (4U) и U8-U9 (2U)
    assert [(win.u_start, win.u_end, win.length_u) for win in windows] == [(2, 5, 4), (8, 9, 2)]
    assert packing.max_1u == 6
    assert packing.max_2u == 3
    assert packing.max_3u == 1
    assert packing.max_4u == 1
    assert mix is not None and mix.fits is True and mix.leftover_free_u == 0
    assert [d.u_start for d in devices] == [10, 6, 1]
    assert [d.u_height for d in devices] == [1, 2, 1]


def test_odd_windows_packing_2u_vs_1u():
    # Свободны U1-U3 (3U) и U5-U7 (3U) => 6U всего, но только 2×2U!
    slots = [
        SlotState(u=1, status="free"),
        SlotState(u=2, status="free"),
        SlotState(u=3, status="free"),
        SlotState(u=4, status="occupied", device_ids=["D1"]),
        SlotState(u=5, status="free"),
        SlotState(u=6, status="free"),
        SlotState(u=7, status="free"),
    ]
    windows = find_free_windows(slots, target_u=2)
    assert len(windows) == 2
    assert sum(w.fit_1u for w in windows) == 6
    assert sum(w.fit_2u for w in windows) == 2

    mix_ok = check_mixed_packing(windows, req_1u=2, req_2u=2)
    assert mix_ok.fits is True and mix_ok.leftover_free_u == 0

    mix_fail = check_mixed_packing(windows, req_1u=0, req_2u=3)
    assert mix_fail.fits is False


def test_perspective_homography_recovers_exact_u():
    # Проецируем идеальную 12U стойку с трапецеидальным наклоном перспективы
    w = EIA_PANEL_WIDTH_MM * 1.5
    h = 12 * UNIT_HEIGHT_MM * 1.5
    src = np.array([[0, 0], [w, 0], [w, h], [0, h]], dtype=np.float32)
    dst = np.array([[110, 40], [640, 60], [710, 920], [50, 900]], dtype=np.float32)
    M = cv2.getPerspectiveTransform(src, dst)

    def _proj_box(u_start: int, u_end: int) -> list[float]:
        # Переводим из нумерации снизу вверх в src y сверху вниз
        y_top = (12 - u_end) * UNIT_HEIGHT_MM * 1.5 + 1.0
        y_bot = (12 - u_start + 1) * UNIT_HEIGHT_MM * 1.5 - 1.0
        pts = np.array([[[0, y_top], [w, y_top], [w, y_bot], [0, y_bot]]], dtype=np.float32)
        p = cv2.perspectiveTransform(pts, M)[0]
        return [float(p[:, 0].min()), float(p[:, 1].min()), float(p[:, 0].max()), float(p[:, 1].max())]

    corners = [Point2D(x=float(p[0]), y=float(p[1])) for p in dst]
    raw = [
        {"id": "D1", "confidence": 0.9, "bbox_px": _proj_box(11, 12)},  # 2U сверху
        {"id": "D2", "confidence": 0.9, "bbox_px": _proj_box(1, 4)},    # 4U снизу
    ]
    devices, _, windows, packing, _, _, summary, _, _ = evaluate_rack_geometry(
        raw_devices=raw,
        corners=corners,
        corners_source="manual",
        rack_height_u=12,
        target_u=2,
    )
    assert summary.occupied_u == 6
    assert summary.free_u == 6
    assert windows[0].u_start == 5 and windows[0].u_end == 10
    assert packing.max_2u == 3
    assert [(d.u_start, d.u_end) for d in devices] == [(11, 12), (1, 4)]


def test_auto_device_median_scale():
    # Без указания rack_height_u, на основе ширины 19" устройств
    px_per_mm = 1.0
    w = EIA_PANEL_WIDTH_MM * px_per_mm
    h = 12 * UNIT_HEIGHT_MM * px_per_mm
    corners = _rect_corners(50, 50, 50 + w, 50 + h)
    raw = [
        {"id": "D1", "confidence": 0.9, "bbox_px": [50, 50, 50 + w, 50 + UNIT_HEIGHT_MM]},
        {"id": "D2", "confidence": 0.9, "bbox_px": [50, 50 + 11 * UNIT_HEIGHT_MM, 50 + w, 50 + h]},
    ]
    _, _, _, _, _, _, summary, _, auto_h = evaluate_rack_geometry(
        raw_devices=raw,
        corners=corners,
        corners_source="manual",
        rack_height_u=None,
    )
    assert summary.scale_mode == "auto_ai_combined"
    assert summary.rack_height_u == 12
    assert auto_h is not None and auto_h.estimated_u == 12
    assert auto_h.confidence >= 0.70
    assert summary.occupied_u == 2
    assert summary.free_u == 10


def test_auto_height_distinguishes_42u_vs_36u_and_24u():
    for true_u in (12, 24, 42):
        w = EIA_PANEL_WIDTH_MM
        h = true_u * UNIT_HEIGHT_MM
        corners = _rect_corners(20, 20, 20 + w, 20 + h)
        raw = [
            {
                "id": "D1",
                "confidence": 0.95,
                "bbox_px": [20, 20 + 0.5, 20 + w, 20 + UNIT_HEIGHT_MM - 0.5],
            },
            {
                "id": "D2",
                "confidence": 0.95,
                "bbox_px": [20, 20 + 4 * UNIT_HEIGHT_MM + 0.5, 20 + w, 20 + 6 * UNIT_HEIGHT_MM - 0.5],
            },
            {
                "id": "D3",
                "confidence": 0.95,
                "bbox_px": [20, 20 + (true_u - 2) * UNIT_HEIGHT_MM + 0.5, 20 + w, 20 + true_u * UNIT_HEIGHT_MM - 0.5],
            },
        ]
        _, _, _, _, _, _, summary, _, auto_h = evaluate_rack_geometry(
            raw_devices=raw,
            corners=corners,
            corners_source="manual",
            rack_height_u=None,
        )
        assert summary.rack_height_u == true_u
        assert auto_h is not None and auto_h.estimated_u == true_u
        assert auto_h.candidates[0].rack_height_u == true_u


def test_refine_rack_filters_neighboring_rack():
    # Основная стойка справа (x=300..600), размытая соседняя слева (x=0..90)
    raw = [
        {"id": "D1", "confidence": 0.9, "bbox_px": [300, 100, 600, 140]},
        {"id": "D2", "confidence": 0.9, "bbox_px": [302, 145, 602, 185]},
        {"id": "D3", "confidence": 0.9, "bbox_px": [301, 230, 601, 310]},
        {"id": "BG1", "confidence": 0.6, "bbox_px": [5, 110, 95, 150]},
        {"id": "BG2", "confidence": 0.55, "bbox_px": [5, 220, 95, 260]},
    ]
    bad_corners = _rect_corners(0, 0, 640, 640)
    kept, fitted, src, dropped = refine_rack_from_devices(
        raw_devices=raw,
        corners=bad_corners,
        corners_source="auto_cabinet",
        image_width_px=640,
        image_height_px=640,
    )
    assert len(kept) == 3
    assert dropped == 2
    assert src == "auto_device_rails"
    assert 285 <= fitted[0].x <= 315
    assert 585 <= fitted[1].x <= 615


def test_no_phantom_slot_between_touching_devices():
    # 6 вплотную стоящих блоков внутри 7U рамы не должны давать «фантомный» свободный слот
    w = EIA_PANEL_WIDTH_MM
    h = 7 * UNIT_HEIGHT_MM
    corners = _rect_corners(0, 0, w, h)
    step = h / 6.0
    raw = [
        {"id": f"D{i + 1}", "confidence": 0.9, "bbox_px": [10, i * step + 1, w - 10, (i + 1) * step - 1]}
        for i in range(6)
    ]
    _, slots, windows, _, _, _, summary, _, _ = evaluate_rack_geometry(
        raw_devices=raw,
        corners=corners,
        corners_source="manual",
        rack_height_u=7,
    )
    assert summary.occupied_u == 7
    assert summary.free_u == 0
    assert windows == []
    assert all(sl.status == "occupied" for sl in slots)


def test_real_1u_gap_is_preserved():
    # Реальный зазор в 1U (44 мм) между двумя устройствами должен оставаться свободным слотом
    w = EIA_PANEL_WIDTH_MM
    h = 3 * UNIT_HEIGHT_MM
    corners = _rect_corners(0, 0, w, h)
    raw = [
        {"id": "D1", "confidence": 0.95, "bbox_px": [0, 1, w, UNIT_HEIGHT_MM - 1]},
        {"id": "D2", "confidence": 0.95, "bbox_px": [0, 2 * UNIT_HEIGHT_MM + 1, w, 3 * UNIT_HEIGHT_MM - 1]},
    ]
    _, slots, windows, _, _, _, summary, _, _ = evaluate_rack_geometry(
        raw_devices=raw,
        corners=corners,
        corners_source="manual",
        rack_height_u=3,
    )
    assert summary.occupied_u == 2
    assert summary.free_u == 1
    assert [(win.u_start, win.u_end) for win in windows] == [(2, 2)]
    assert [sl.status for sl in slots] == ["occupied", "free", "occupied"]


def test_suppress_container_boxes_drops_parent_only():
    from app.detector import suppress_container_boxes

    # Родительская рамка [0, 100..250] охватывает 3 отдельных 1U-блока + 2 NAS рядом (не контейнер)
    # + смещённый мега-бокс (дверь/стенка) [120, 400..800] перекрывающий 3 отдельных блока слева
    boxes = np.array(
        [
            [10, 100, 300, 250],  # контейнер (должен быть удалён)
            [15, 104, 295, 148],  # блок 1
            [15, 152, 295, 196],  # блок 2
            [15, 200, 295, 246],  # блок 3
            [20, 300, 140, 380],  # левый NAS
            [150, 300, 280, 380],  # правый NAS
            [120, 400, 500, 820],  # смещённый мега-бокс (должен быть удалён)
            [20, 410, 310, 455],  # блок A
            [20, 460, 310, 505],  # блок B
            [20, 510, 310, 555],  # блок C
        ],
        dtype=np.float32,
    )
    keep = suppress_container_boxes(boxes)
    assert keep == [1, 2, 3, 4, 5, 7, 8, 9]


def test_wbf_fuse_boxes_averages_and_normalizes():
    from app.detector import wbf_fuse_boxes

    b1 = np.array([[10, 10, 110, 50], [10, 200, 110, 240]], dtype=np.float32)
    c1 = np.array([0.80, 0.40], dtype=np.float32)
    cl1 = np.array([7, 9], dtype=np.int32)
    b2 = np.array([[14, 12, 114, 52]], dtype=np.float32)
    c2 = np.array([0.80], dtype=np.float32)
    cl2 = np.array([7], dtype=np.int32)
    fused_b, fused_c, fused_cls = wbf_fuse_boxes([b1, b2], [c1, c2], weights=[1.0, 1.0], iou_thr=0.5, cls_lists=[cl1, cl2])
    assert len(fused_b) == 2
    assert np.allclose(fused_b[0], [12, 11, 112, 51], atol=0.5)
    assert abs(float(fused_c[0]) - 0.80) < 1e-4
    assert int(fused_cls[0]) == 7
    # Одиночная рамка одной модели теряет половину уверенности
    assert abs(float(fused_c[1]) - 0.20) < 1e-4
    assert int(fused_cls[1]) == 9


def test_multiclass_power_and_weight_defaults():
    w = EIA_PANEL_WIDTH_MM
    h = 8 * UNIT_HEIGHT_MM
    corners = _rect_corners(0, 0, w, h)
    raw = [
        {"id": "D1", "label": "patch_panel", "confidence": 0.9, "bbox_px": [0, 0.5, w, UNIT_HEIGHT_MM - 0.5]},
        {"id": "D2", "label": "server", "confidence": 0.92, "bbox_px": [0, UNIT_HEIGHT_MM + 0.5, w, 3 * UNIT_HEIGHT_MM - 0.5]},
        {"id": "D3", "label": "ups", "confidence": 0.91, "bbox_px": [0, 6 * UNIT_HEIGHT_MM + 0.5, w, 8 * UNIT_HEIGHT_MM - 0.5]},
    ]
    devices, _, _, _, _, capacity, _, _, _ = evaluate_rack_geometry(
        raw_devices=raw,
        corners=corners,
        corners_source="manual",
        rack_height_u=8,
    )
    by_id = {d.id: d for d in devices}
    assert by_id["D1"].device_type_ru == "Патч-панель"
    assert by_id["D1"].estimated_power_w == 0.0
    assert by_id["D2"].estimated_power_w == 440.0  # 2U * 220 W
    assert by_id["D3"].estimated_weight_kg == 36.0  # 2U * 18 kg
    assert capacity.estimated_power_w == 0.0 + 440.0 + 160.0
    assert capacity.estimated_weight_kg == 1.5 + 18.0 + 36.0


def test_fuse_hybrid_mc_recall():
    from app.detector import fuse_hybrid_mc_recall

    b_mc = np.array([[10, 10, 110, 50], [10, 300, 110, 340]], dtype=np.float32)
    c_mc = np.array([0.22, 0.25], dtype=np.float32)
    cl_mc = np.array([9, 7], dtype=np.int32)  # switch, weak unconfirmed server

    b_n = np.array([[14, 12, 114, 52], [10, 120, 110, 160]], dtype=np.float32)
    c_n = np.array([0.75, 0.80], dtype=np.float32)  # confirms switch + catches missed device

    fb, fc, fcl = fuse_hybrid_mc_recall(b_mc, c_mc, cl_mc, b_n, c_n)
    assert len(fb) == 2
    # Подтверждённый switch сохраняет свой класс, пропущенное устройство добирается как -1
    assert set(int(v) for v in fcl) == {-1, 9}
    assert all(float(s) >= 0.70 for s in fc)


def test_manual_device_exact_slots_on_tilted_rack():
    # Стойка 32U с наклоном 20%: ручное устройство U4..U6 должно попадать ТОЧНО в U4..U6
    n_u = 32
    tl, tr = Point2D(x=140, y=50), Point2D(x=660, y=75)
    br, bl = Point2D(x=740, y=1320), Point2D(x=70, y=1290)
    raw = [
        {
            "id": "M1",
            "label": "server",
            "manual": True,
            "manual_u_start": 4,
            "manual_u_end": 6,
            "confidence": 1.0,
            "bbox_px": [0, 0, 10, 10],  # пересчитается через обратную гомографию H^-1
        }
    ]
    devs, _, _, _, _, _, _, _, _ = evaluate_rack_geometry(raw, [tl, tr, br, bl], "manual", n_u)
    assert len(devs) == 1
    assert (devs[0].u_start, devs[0].u_end, devs[0].u_height) == (4, 6, 3)
    assert devs[0].estimated_power_w == 660.0
    assert devs[0].estimated_weight_kg == 27.0
    assert devs[0].bbox_px.y2 > devs[0].bbox_px.y1 > 900

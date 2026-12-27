"""Геометрия EIA-310, гомография OpenCV, карта слотов и упаковка модулей 1U/2U/3U/4U."""

from __future__ import annotations

import math
from typing import Optional

import cv2
import numpy as np

from .constants import (
    DEFAULT_POWER_PER_U_W,
    DEFAULT_WEIGHT_PER_U_KG,
    EIA_PANEL_WIDTH_MM,
    PRESET_RACKS_U,
    PX_PER_MM_RECTIFIED,
    SLOT_OVERLAP_RATIO,
    UNCERTAIN_U_DELTA,
    UNIT_HEIGHT_MM,
    WATTS_TO_BTU_HR,
    get_device_type_meta,
    normalize_device_type,
)
from .schemas import (
    AutoHeightEstimate,
    BBoxPx,
    CapacitySummary,
    DeviceDetection,
    FreeWindow,
    HeightCandidate,
    MixCheckResult,
    PackingSummary,
    Point2D,
    RackSummary,
    SlotState,
    SuggestedPlacement,
)


def order_corners(pts: np.ndarray) -> np.ndarray:
    """Упорядочивает 4 точки как [TL, TR, BR, BL]."""
    pts = np.asarray(pts, dtype=np.float32).reshape(4, 2)
    s = pts.sum(axis=1)
    diff = np.diff(pts, axis=1).reshape(-1)
    ordered = np.zeros((4, 2), dtype=np.float32)
    ordered[0] = pts[np.argmin(s)]      # top-left
    ordered[2] = pts[np.argmax(s)]      # bottom-right
    ordered[1] = pts[np.argmin(diff)]   # top-right
    ordered[3] = pts[np.argmax(diff)]   # bottom-left
    return ordered


def points_to_array(corners: list[Point2D]) -> np.ndarray:
    return order_corners(np.array([[c.x, c.y] for c in corners], dtype=np.float32))


def array_to_points(arr: np.ndarray) -> list[Point2D]:
    ordered = order_corners(arr)
    return [Point2D(x=round(float(p[0]), 2), y=round(float(p[1]), 2)) for p in ordered]


def _trim_cabinet_bezel(img_bgr: np.ndarray, quad: np.ndarray) -> np.ndarray:
    """Сужает внешний контур шкафа до внутренней монтажной зоны 19" (если есть однородная рамка)."""
    tw, th = 400, 800
    dst = np.array([[0, 0], [tw, 0], [tw, th], [0, th]], dtype=np.float32)
    H = cv2.getPerspectiveTransform(quad, dst)
    H_inv = np.linalg.inv(H)
    rect = cv2.warpPerspective(img_bgr, H, (tw, th))
    gray = cv2.cvtColor(rect, cv2.COLOR_BGR2GRAY).astype(np.float32)

    def _find_bezel_edge(profile_std: np.ndarray, profile_mean: np.ndarray, limit: int) -> int:
        # Ищем узкую однородную полосу рамки корпуса (std низкий), за которой идёт резкий скачок
        if limit < 8:
            return 0
        border_mean = float(np.median(profile_mean[2 : min(10, limit)]))
        border_std = float(np.median(profile_std[2 : min(10, limit)]))
        if border_std > 12.0:
            return 0
        # Сначала доходим до конца ровной полосы
        idx = 2
        while idx < limit:
            if abs(float(profile_mean[idx]) - border_mean) > 10.0 or float(profile_std[idx]) > border_std + 12.0:
                # Убеждаемся, что после границы действительно идёт внутренняя область (не одиночная линия шума)
                window_mean = float(np.median(profile_mean[idx : min(idx + 8, limit + 16)]))
                window_std = float(np.median(profile_std[idx : min(idx + 8, limit + 16)]))
                if abs(window_mean - border_mean) > 8.0 or window_std > border_std + 8.0:
                    return idx
            idx += 1
        return 0

    col_std = np.std(gray[int(th * 0.12) : int(th * 0.88), :], axis=0)
    col_mean = np.mean(gray[int(th * 0.12) : int(th * 0.88), :], axis=0)
    row_std = np.std(gray[:, int(tw * 0.12) : int(tw * 0.88)], axis=1)
    row_mean = np.mean(gray[:, int(tw * 0.12) : int(tw * 0.88)], axis=1)

    max_x = int(tw * 0.14)
    max_y = int(th * 0.12)
    left = _find_bezel_edge(col_std, col_mean, max_x)
    right = _find_bezel_edge(col_std[::-1], col_mean[::-1], max_x)
    top = _find_bezel_edge(row_std, row_mean, max_y)
    bottom = _find_bezel_edge(row_std[::-1], row_mean[::-1], max_y)

    # Применяем сужение только если найдена согласованная рамка (хотя бы с 2 противоположных сторон)
    has_lr = left >= 6 and right >= 6
    has_tb = top >= 6 and bottom >= 6
    if not (has_lr and has_tb):
        return quad

    inner_dst = np.array(
        [[left, top], [tw - right, top], [tw - right, th - bottom], [left, th - bottom]],
        dtype=np.float32,
    ).reshape(-1, 1, 2)
    trimmed = cv2.perspectiveTransform(inner_dst, H_inv).reshape(4, 2)
    return order_corners(trimmed)


def detect_rack_corners(img_bgr: np.ndarray) -> tuple[list[Point2D], str]:
    """Пытается автоматически определить 4 угла монтажной зоны 19" стойки.

    Возвращает упорядоченный список [TL, TR, BR, BL] и источник детекции.
    """
    h, w = img_bgr.shape[:2]
    img_area = float(h * w)
    gray = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY)
    blur = cv2.GaussianBlur(gray, (5, 5), 0)

    # Попытка 1: поиск чёткого четырёхугольного контура монтажной рамы
    edges = cv2.Canny(blur, 45, 140)
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (5, 5))
    closed = cv2.morphologyEx(edges, cv2.MORPH_CLOSE, kernel, iterations=2)
    contours, _ = cv2.findContours(closed, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

    best_quad = None
    best_score = -1.0

    for cnt in sorted(contours, key=cv2.contourArea, reverse=True)[:12]:
        area = cv2.contourArea(cnt)
        area_ratio = area / img_area
        if area_ratio < 0.14 or area_ratio > 0.97:
            continue
        peri = cv2.arcLength(cnt, True)
        approx = cv2.approxPolyDP(cnt, 0.025 * peri, True)
        if len(approx) != 4 or not cv2.isContourConvex(approx):
            continue
        quad = order_corners(approx.reshape(4, 2))
        qw = 0.5 * (np.linalg.norm(quad[1] - quad[0]) + np.linalg.norm(quad[2] - quad[3]))
        qh = 0.5 * (np.linalg.norm(quad[3] - quad[0]) + np.linalg.norm(quad[2] - quad[1]))
        if qh < 10 or qw < 10:
            continue
        aspect = qw / qh
        if not (0.16 <= aspect <= 2.3):
            continue
        # Приоритет крупным контурам с разумным положением в кадре
        cx = float(quad[:, 0].mean()) / w
        cy = float(quad[:, 1].mean()) / h
        center_bonus = 1.0 - min(0.5, math.hypot(cx - 0.5, cy - 0.5))
        score = area_ratio * center_bonus
        if score > best_score:
            best_score = score
            best_quad = quad

    if best_quad is not None:
        refined = _trim_cabinet_bezel(img_bgr, best_quad)
        src_name = "auto_inner_bay" if not np.allclose(refined, best_quad) else "auto_contour"
        return array_to_points(refined), src_name

    # Попытка 2: оценка границ тёмного шкафа стойки по контрасту с фоном
    border_pixels = np.concatenate([gray[0, :], gray[-1, :], gray[:, 0], gray[:, -1]])
    bg_median = float(np.median(border_pixels))
    diff_mask = (np.abs(gray.astype(np.float32) - bg_median) > 22).astype(np.uint8) * 255
    diff_mask = cv2.morphologyEx(diff_mask, cv2.MORPH_OPEN, kernel, iterations=2)
    diff_mask = cv2.morphologyEx(diff_mask, cv2.MORPH_CLOSE, kernel, iterations=3)
    ys, xs = np.where(diff_mask > 0)
    if len(xs) > img_area * 0.12:
        x1, x2 = np.percentile(xs, [2, 98])
        y1, y2 = np.percentile(ys, [2, 98])
        if (x2 - x1) > w * 0.25 and (y2 - y1) > h * 0.25:
            quad = np.array([[x1, y1], [x2, y1], [x2, y2], [x1, y2]], dtype=np.float32)
            return array_to_points(quad), "auto_cabinet"

    # Запасной вариант: аккуратный внутренний отступ
    mx, my = w * 0.08, h * 0.05
    quad = np.array([[mx, my], [w - mx, my], [w - mx, h - my], [mx, h - my]], dtype=np.float32)
    return array_to_points(quad), "default_inset"


def estimate_true_rect_aspect(
    quad: np.ndarray,
    image_width_px: Optional[int] = None,
    image_height_px: Optional[int] = None,
) -> tuple[float, bool]:
    """Оценивает физическое отношение высоты к ширине (H/W) прямоугольной стойки.

    При заметной перспективе использует классическое восстановление по 4 углам
    (Zhang / Hartley), а при почти фронтальном снимке — отношение средних сторон.
    Возвращает (ratio_h_over_w, used_perspective_recovery).
    """
    q = order_corners(quad)
    w_px = 0.5 * (float(np.linalg.norm(q[1] - q[0])) + float(np.linalg.norm(q[2] - q[3])))
    h_px = 0.5 * (float(np.linalg.norm(q[3] - q[0])) + float(np.linalg.norm(q[2] - q[1])))
    simple_ratio = h_px / max(w_px, 1.0)

    if image_width_px and image_height_px and _estimate_perspective_skew(q) > 0.025:
        cx = image_width_px * 0.5
        cy = image_height_px * 0.5
        # Z-порядок углов: m1=TL, m2=TR, m3=BL, m4=BR
        m1 = np.array([q[0, 0] - cx, q[0, 1] - cy, 1.0], dtype=np.float64)
        m2 = np.array([q[1, 0] - cx, q[1, 1] - cy, 1.0], dtype=np.float64)
        m3 = np.array([q[3, 0] - cx, q[3, 1] - cy, 1.0], dtype=np.float64)
        m4 = np.array([q[2, 0] - cx, q[2, 1] - cy, 1.0], dtype=np.float64)

        den2 = float(np.dot(np.cross(m2, m4), m3))
        den3 = float(np.dot(np.cross(m3, m4), m2))
        if abs(den2) > 1e-6 and abs(den3) > 1e-6:
            k2 = float(np.dot(np.cross(m1, m4), m3)) / den2
            k3 = float(np.dot(np.cross(m1, m4), m2)) / den3
            n2 = k2 * m2 - m1
            n3 = k3 * m3 - m1
            f_den = float(n2[2] * n3[2])
            if abs(f_den) > 1e-6:
                f_sq = -float(n2[0] * n3[0] + n2[1] * n3[1]) / f_den
                diag = max(float(image_width_px), float(image_height_px))
                if f_sq > (0.25 * diag) ** 2 and f_sq < (10.0 * diag) ** 2:
                    w_sq = float(n2[0] ** 2 + n2[1] ** 2 + f_sq * (n2[2] ** 2))
                    h_sq = float(n3[0] ** 2 + n3[1] ** 2 + f_sq * (n3[2] ** 2))
                    if w_sq > 1e-6 and h_sq > 1e-6:
                        persp_ratio = math.sqrt(h_sq / w_sq)
                        if 0.65 * simple_ratio <= persp_ratio <= 1.65 * simple_ratio:
                            return persp_ratio, True

    return simple_ratio, False


def estimate_rail_units_fft(
    img_bgr: np.ndarray,
    quad: np.ndarray,
    min_u: int = 4,
    max_u: int = 52,
) -> Optional[float]:
    """Оценивает высоту стойки в U по периодичности квадратных отверстий на направляющих (FFT).

    По стандарту EIA-310 на каждый юнит (44.45 мм) приходится один повторяющийся блок из 3 отверстий.
    """
    tw, th = 480, 1200
    dst = np.array([[0, 0], [tw, 0], [tw, th], [0, th]], dtype=np.float32)
    H = cv2.getPerspectiveTransform(order_corners(quad), dst)
    rect = cv2.warpPerspective(img_bgr, H, (tw, th))
    gray = cv2.cvtColor(rect, cv2.COLOR_BGR2GRAY).astype(np.float32)

    # Левая и правая вертикальные направляющие (~1.5%..5.5% от края)
    left_strip = gray[:, int(tw * 0.01) : int(tw * 0.055)]
    right_strip = gray[:, int(tw * 0.945) : int(tw * 0.99)]

    def _strip_spectrum(strip: np.ndarray) -> np.ndarray:
        sig = np.mean(np.abs(cv2.Sobel(strip, cv2.CV_32F, 0, 1, ksize=3)), axis=1)
        sig = sig - np.mean(sig)
        window = np.hanning(len(sig))
        spec = np.abs(np.fft.rfft(sig * window))
        return spec

    spec = 0.5 * (_strip_spectrum(left_strip) + _strip_spectrum(right_strip))
    if len(spec) <= max_u:
        return None

    band = spec[min_u : max_u + 1]
    peak_idx = int(np.argmax(band))
    peak_val = float(band[peak_idx])
    med_val = float(np.median(band)) + 1e-6
    # Требуем уверенный спектральный пик (явно выраженная перфорация)
    if peak_val / med_val < 3.8:
        return None
    return float(min_u + peak_idx)


def _grid_alignment_error(
    raw_devices: list[dict],
    quad: np.ndarray,
    candidate_u: int,
) -> float:
    """Средняя ошибка попадания границ и высот найденных устройств в целочисленную сетку U."""
    if not raw_devices:
        return 0.5
    dst_w = EIA_PANEL_WIDTH_MM * PX_PER_MM_RECTIFIED
    dst_h = candidate_u * UNIT_HEIGHT_MM * PX_PER_MM_RECTIFIED
    dst = np.array([[0, 0], [dst_w, 0], [dst_w, dst_h], [0, dst_h]], dtype=np.float32)
    H = cv2.getPerspectiveTransform(quad, dst)

    errs: list[float] = []
    for raw in raw_devices:
        x1, y1, x2, y2 = [float(v) for v in raw["bbox_px"]]
        pts = np.array([[[x1, y1], [x2, y1], [x2, y2], [x1, y2]]], dtype=np.float32)
        p = cv2.perspectiveTransform(pts, H)[0]
        y_top_u = float(0.5 * (p[0, 1] + p[1, 1])) / (UNIT_HEIGHT_MM * PX_PER_MM_RECTIFIED)
        y_bot_u = float(0.5 * (p[2, 1] + p[3, 1])) / (UNIT_HEIGHT_MM * PX_PER_MM_RECTIFIED)
        h_u = max(0.0, y_bot_u - y_top_u)
        if h_u < 0.35:
            continue
        top_err = abs(y_top_u - round(y_top_u))
        bot_err = abs(y_bot_u - round(y_bot_u))
        h_err = abs(h_u - max(1.0, round(h_u)))
        errs.append(0.30 * top_err + 0.30 * bot_err + 0.40 * h_err)

    return float(np.mean(errs)) if errs else 0.5


def estimate_rack_height_u(
    raw_devices: list[dict],
    quad: np.ndarray,
    image_width_px: Optional[int] = None,
    image_height_px: Optional[int] = None,
    img_bgr: Optional[np.ndarray] = None,
) -> AutoHeightEstimate:
    """Автоматически определяет высоту стойки в юнитах (U) без ручного ввода.

    Объединяет 3 физических признака стандарта EIA-310:
      1. Соотношение сторон рабочей зоны H/W (с восстановлением перспективы по 4 углам).
      2. Выравнивание границ и высот найденных устройств по целочисленной сетке 1U.
      3. Периодичность перфорации вертикальных направляющих (FFT, если хорошо видна).
    """
    ratio_hw, used_persp = estimate_true_rect_aspect(quad, image_width_px, image_height_px)
    aspect_u = ratio_hw * (EIA_PANEL_WIDTH_MM / UNIT_HEIGHT_MM)

    quad_h_px = 0.5 * (
        float(np.linalg.norm(quad[3] - quad[0])) + float(np.linalg.norm(quad[2] - quad[1]))
    )
    device_widths = [
        float(d["bbox_px"][2] - d["bbox_px"][0])
        for d in raw_devices
        if (d["bbox_px"][2] - d["bbox_px"][0]) > 10
    ]
    dev_u: Optional[float] = None
    if device_widths:
        median_w = float(np.median(device_widths))
        dev_u = (quad_h_px * (EIA_PANEL_WIDTH_MM / max(median_w, 1.0))) / UNIT_HEIGHT_MM

    rail_u: Optional[float] = None
    if img_bgr is not None:
        rail_u = estimate_rail_units_fft(img_bgr, quad)

    # Взвешенная базовая оценка
    terms: list[tuple[float, float]] = [(aspect_u, 1.2)]
    if dev_u is not None and 0.65 * aspect_u <= dev_u <= 1.55 * aspect_u:
        terms.append((dev_u, 0.9))
    if rail_u is not None and 0.72 * aspect_u <= rail_u <= 1.38 * aspect_u:
        terms.append((rail_u, 1.0))

    raw_est = sum(val * wt for val, wt in terms) / sum(wt for _, wt in terms)

    # Ограничиваем кандидаты разумным диапазоном вокруг сырой оценки (исключаем кратные гармоники вроде 32U для 11U)
    low_bound = max(4, int(math.floor(raw_est * 0.72)))
    high_bound = min(52, int(math.ceil(raw_est * 1.32)))
    candidate_pool = [p for p in PRESET_RACKS_U if low_bound <= p <= high_bound]
    nearest_int = max(4, min(52, int(round(raw_est))))
    if nearest_int not in candidate_pool:
        candidate_pool.append(nearest_int)
    if not candidate_pool:
        candidate_pool = [nearest_int]
    candidate_pool = sorted(set(candidate_pool))

    scored: list[HeightCandidate] = []
    for cand in candidate_pool:
        dist_aspect = abs(cand - raw_est) / max(raw_est, 4.0)
        aspect_score = math.exp(-(dist_aspect ** 2) / (2.0 * (0.10 ** 2)))
        grid_err = _grid_alignment_error(raw_devices, quad, cand) if raw_devices else 0.25
        grid_score = math.exp(-(grid_err ** 2) / (2.0 * (0.14 ** 2)))
        if raw_devices:
            total = 0.62 * aspect_score + 0.38 * grid_score
        else:
            total = aspect_score
        if rail_u is not None:
            rail_dist = abs(cand - rail_u) / max(rail_u, 4.0)
            rail_score = math.exp(-(rail_dist ** 2) / (2.0 * (0.08 ** 2)))
            total = 0.78 * total + 0.22 * rail_score
        scored.append(
            HeightCandidate(
                rack_height_u=cand,
                score=round(float(np.clip(total, 0.0, 0.99)), 3),
                grid_residual_u=round(grid_err, 3),
            )
        )

    scored.sort(key=lambda c: c.score, reverse=True)
    best = scored[0]
    runner_up = scored[1] if len(scored) > 1 else None
    margin = (best.score - runner_up.score) if runner_up else 0.4
    conf = float(np.clip(0.45 * best.score + 0.55 * min(1.0, best.score + margin * 0.5), 0.35, 0.98))

    methods = []
    if used_persp:
        methods.append("перспектива H/W")
    else:
        methods.append("пропорции H/W")
    if dev_u is not None:
        methods.append("сетка 1U по устройствам")
    if rail_u is not None:
        methods.append("шаг перфорации (FFT)")

    method_key = "aspect_plus_devices_grid" if raw_devices else "aspect_ratio"
    if rail_u is not None and raw_devices:
        method_key = "combined_all_3"

    explanation = (
        f"Определено автоматически: {best.rack_height_u}U (сырая оценка {raw_est:.1f}U, "
        f"ошибка сетки {best.grid_residual_u:.2f}U). "
        f"Учтено: {', '.join(methods)}."
    )

    return AutoHeightEstimate(
        estimated_u=best.rack_height_u,
        raw_estimate_u=round(raw_est, 2),
        confidence=round(conf, 3),
        method=method_key,
        aspect_estimate_u=round(aspect_u, 2),
        device_width_estimate_u=round(dev_u, 2) if dev_u is not None else None,
        rail_fft_estimate_u=round(rail_u, 2) if rail_u is not None else None,
        explanation=explanation,
        candidates=scored[:3],
    )


def _snap_rack_height_u(estimated_u: float, min_required_u: int) -> int:
    val = max(float(min_required_u), estimated_u)
    nearest = min(PRESET_RACKS_U, key=lambda p: abs(p - val))
    if abs(nearest - val) <= 1.25 and nearest >= min_required_u:
        return nearest
    return max(1, int(round(val)))


def _extend_vertical_bounds_along_rails(
    img_bgr: np.ndarray,
    al: float,
    bl: float,
    ar: float,
    br: float,
    y_top: float,
    y_bot: float,
    q_y1: float,
    q_y2: float,
    image_width_px: int,
    image_height_px: int,
) -> tuple[float, float]:
    """Расширяет верхнюю и нижнюю границы стойки вдоль найденных направляющих.

    Использует два физических признака стойки, чтобы:
      - НЕ захватывать колёсики и пол под стойкой (между колёсиками виден светлый пол);
      - НЕ останавливаться посреди корпуса ПК, если по бокам продолжаются монтажные рельсы
        (включая нижний ИБП под ПК).
    """
    gray = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY).astype(np.float32)
    hsv = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2HSV).astype(np.float32)
    edges = cv2.Canny(gray.astype(np.uint8), 45, 130)

    # Сэмплируем цвет фона далеко за пределами стойки (чтобы не попасть на чёрную раму шкафа!)
    bg_samples = []
    for y in np.linspace(max(0.0, y_top), min(image_height_px - 1.0, y_bot), 25):
        yi = int(y)
        lx = int(max(0, min(image_width_px - 1, al * y + bl)))
        rx = int(max(0, min(image_width_px - 1, ar * y + br)))
        if lx > 65:
            bg_samples.append(img_bgr[yi, max(0, lx - 110) : max(1, lx - 55)])
        elif lx > 25:
            bg_samples.append(img_bgr[yi, 0 : max(1, lx - 20)])
        if image_width_px - rx > 65:
            bg_samples.append(img_bgr[yi, min(image_width_px - 1, rx + 55) : min(image_width_px, rx + 110)])
        elif image_width_px - rx > 25:
            bg_samples.append(img_bgr[yi, min(image_width_px - 1, rx + 20) : image_width_px])

    if bg_samples:
        bg_px = np.concatenate([s.reshape(-1, 3) for s in bg_samples if s.size > 0], axis=0)
        bg_bgr_med = np.median(bg_px, axis=0)
        bg_med = float(np.median(cv2.cvtColor(bg_px.reshape(1, -1, 3).astype(np.uint8), cv2.COLOR_BGR2GRAY)))
        bg_is_light = bg_med > 110.0
    else:
        bg_bgr_med = np.array([128.0, 128.0, 128.0], dtype=np.float32)
        bg_med = 128.0
        bg_is_light = True

    # Проверяем, есть ли рядом с линиями рельсов яркая/перфорированная металлическая направляющая
    # (как серебристые EIA-310 стойки на шкафу с ПК и ИБП)
    def _rail_band_score(y_int: int) -> float:
        lx = int(max(0, min(image_width_px - 2, al * y_int + bl)))
        rx = int(max(lx + 10, min(image_width_px - 1, ar * y_int + br)))
        rw = max(5, int((rx - lx) * 0.055))
        l_edge = edges[y_int, max(0, lx - 3) : min(image_width_px, lx + rw)]
        r_edge = edges[y_int, max(0, rx - rw) : min(image_width_px, rx + 3)]
        if l_edge.size == 0 or r_edge.size == 0:
            return 0.0
        return 0.5 * (float(np.mean(l_edge > 0)) + float(np.mean(r_edge > 0)))

    # Эталон перфорации рельса в области уже найденных устройств
    known_ys = np.linspace(y_top, y_bot, 24).astype(int)
    known_ys = np.clip(known_ys, 2, image_height_px - 3)
    ref_rail = float(np.median([_rail_band_score(int(yy)) for yy in known_ys]))
    has_strong_rails = ref_rail >= 0.14

    def _row_is_rack(y_int: int) -> bool:
        if y_int < 2 or y_int >= image_height_px - 2:
            return False
        lx = int(max(0, min(image_width_px - 2, al * y_int + bl)))
        rx = int(max(lx + 10, min(image_width_px - 1, ar * y_int + br)))
        w_span = rx - lx
        if w_span < 40:
            return False
        # Смотрим внутреннюю 84% ширины (исключая самые боковые колёса/стенки)
        pad = max(6, int(w_span * 0.08))
        ix0, ix1 = lx + pad, rx - pad
        if ix1 <= ix0 + 10:
            return False

        row_bgr = img_bgr[y_int, ix0:ix1].astype(np.float32)
        row_g = gray[y_int, ix0:ix1]
        row_e = edges[y_int, ix0:ix1]
        row_s = hsv[y_int, ix0:ix1, 1]

        edge_r = float(np.mean(row_e > 0))
        std_l = float(np.std(row_g))
        # Доля пикселей, похожих на цвет пола/стены (отсекает строку между колёсиками!)
        color_dist = np.linalg.norm(row_bgr - bg_bgr_med, axis=1)
        frac_bg_color = float(np.mean((color_dist < 42.0) & (np.abs(row_g - bg_med) < 34.0)))
        # Доля тёмного/металлического тела стойки (нейтральные или тёмные пиксели)
        frac_dark_or_metal = float(np.mean((row_g < 95.0) | (row_s < 45.0)))

        # Строка между колёсиками на полу: проверяем и яркий пол, и тёплый оттенок дерева/плитки в тени
        mid0 = ix0 + int((ix1 - ix0) * 0.18)
        mid1 = ix1 - int((ix1 - ix0) * 0.18)
        mid_g = gray[y_int, mid0:mid1]
        mid_h = hsv[y_int, mid0:mid1, 0]
        mid_s = hsv[y_int, mid0:mid1, 1]
        # Тёплый оттенок пола (дерево/ламинат/линолеум в OpenCV H∈[4..28], S>52)
        mid_warm_floor = float(np.mean((mid_h >= 4.0) & (mid_h <= 28.0) & (mid_s > 52.0) & (mid_g > 35.0)))
        mid_wood_or_floor = float(np.mean((mid_g > 55.0) & (mid_s > 70.0)))
        # Затенённый деревянный пол между колёсиками (низкая яркость, но выраженно красный R >> B, S > 120)
        mid_bgr_row = img_bgr[y_int, mid0:mid1].astype(np.float32)
        mid_shadow_wood = float(
            np.mean(
                (mid_bgr_row[:, 2] - mid_bgr_row[:, 0] > 12.0)
                & (mid_bgr_row[:, 2] > mid_bgr_row[:, 1] + 5.0)
                & (mid_s > 120.0)
            )
        )

        # Проверяем реальную локальную насыщенность/цвет фона стены или затенённого пола между ножками
        if bg_is_light and (
            frac_bg_color > 0.36
            or mid_wood_or_floor > 0.32
            or mid_warm_floor > 0.25
            or mid_shadow_wood > 0.40
        ):
            return False

        # Наличие явных рельсов по бокам (надёжно держит границы на стойках с ПК и ИБП)
        rail_ok = has_strong_rails and _rail_band_score(y_int) >= max(0.09, ref_rail * 0.55)

        if frac_dark_or_metal >= 0.78 and mid_shadow_wood < 0.30 and (bg_is_light or rail_ok or edge_r >= 0.055):
            return True
        if rail_ok and mid_wood_or_floor < 0.22 and mid_warm_floor < 0.18 and mid_shadow_wood < 0.30:
            return True
        if (
            edge_r >= 0.095
            and std_l >= 24.0
            and mid_wood_or_floor < 0.22
            and mid_warm_floor < 0.18
            and mid_shadow_wood < 0.30
            and frac_bg_color < 0.22
        ):
            return True
        return False

    def _walk(start_y: float, end_y: float, step: int) -> float:
        cur = int(round(start_y))
        bound = int(round(end_y))
        last_valid = cur
        miss_streak = 0
        # Короткий порог пропуска (не перешагиваем зазор между рамой и колёсиками)
        max_miss = int(image_height_px * (0.032 if has_strong_rails else 0.012))
        max_miss = max(8, min(26, max_miss))
        while (step < 0 and cur > bound) or (step > 0 and cur < bound):
            cur += step
            if _row_is_rack(cur):
                last_valid = cur
                miss_streak = 0
            else:
                miss_streak += 1
                if miss_streak > max_miss:
                    break
        return float(last_valid)

    # Не позволяем доходить до самого нижнего края фото (колёсики/плинтус), если устройства выше
    max_extend = max(140.0, (y_bot - y_top) * 1.25)
    limit_top = max(0.0, y_top - min(max_extend, max(y_top - q_y1, (y_bot - y_top) * 0.55)))
    limit_bot = min(float(image_height_px), y_bot + min(max_extend, max(q_y2 - y_bot, (y_bot - y_top) * 1.05)))

    new_top = _walk(y_top, limit_top, -3)
    new_bot = _walk(y_bot, limit_bot, +3)
    return max(0.0, new_top), min(float(image_height_px), new_bot)


def is_blank_plate_crop(img_bgr: np.ndarray, bbox_px: list[float] | tuple[float, ...]) -> bool:
    """Консервативно определяет гладкую съёмную 19" заглушку (blank plate).

    Исключает высокие серверы/СХД (3U/4U) и активное тёмное оборудование со светодиодами
    или слабоконтрастными дисковыми корзинами (Synology/APC/серверы).
    """
    h, w = img_bgr.shape[:2]
    x1, y1, x2, y2 = [int(round(float(v))) for v in bbox_px]
    x1, y1 = max(0, x1), max(0, y1)
    x2, y2 = min(w, x2), min(h, y2)
    bw = x2 - x1
    bh = y2 - y1
    if bw < 40 or bh < 12:
        return False
    # Заглушки бывают преимущественно 1U (иногда плоские 2U): отсекаем высокие 3U/4U шасси
    if (bw / max(bh, 1)) < 5.5:
        return False

    # Исключаем крепёжные «уши» по бокам и тонкие швы сверху/снизу
    ix1 = x1 + int(bw * 0.10)
    ix2 = x2 - int(bw * 0.10)
    iy1 = y1 + max(2, int(bh * 0.20))
    iy2 = y2 - max(2, int(bh * 0.20))
    if ix2 <= ix1 + 10 or iy2 <= iy1 + 4:
        return False

    crop = img_bgr[iy1:iy2, ix1:ix2]
    gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
    # Проверяем как стандартные, так и чувствительные границы (для чёрных отсеков дисков)
    edge_hi = float(np.mean(cv2.Canny(gray, 55, 145) > 0))
    edge_lo = float(np.mean(cv2.Canny(gray, 25, 70) > 0))
    std_l = float(np.std(gray))

    # Проверяем наличие ярких цветных индикаторов (LED питания/сети/дисков)
    hsv = cv2.cvtColor(crop, cv2.COLOR_BGR2HSV)
    led_pixels = int(np.sum((hsv[:, :, 1] > 105) & (hsv[:, :, 2] > 155)))
    if led_pixels >= 6:
        return False

    return edge_hi < 0.045 and edge_lo < 0.075 and std_l < 22.0


def refine_rack_from_devices(
    raw_devices: list[dict],
    corners: list[Point2D],
    corners_source: str,
    image_width_px: int,
    image_height_px: int,
    img_bgr: Optional[np.ndarray] = None,
) -> tuple[list[dict], list[Point2D], str, int]:
    """Выделяет основную колонну 19" устройств и уточняет 4 угла по краям рамок.

    Отбрасывает детекции с соседних/размытых стоек по горизонтальному пересечению.
    Если автоподбор контура захватил лишний фон или не покрывает найденную стойку,
    восстанавливает левую и правую направляющие по линейной аппроксимации краёв устройств.
    """
    if len(raw_devices) < 2 or corners_source == "manual":
        return raw_devices, corners, corners_source, 0

    n = len(raw_devices)
    boxes = [tuple(float(v) for v in d["bbox_px"]) for d in raw_devices]

    # 1. Кластеризация по горизонтальному перекрытию (вертикально стоящие устройства одной стойки)
    adj: list[list[int]] = [[] for _ in range(n)]
    for i in range(n):
        ax1, _, ax2, _ = boxes[i]
        aw = max(1.0, ax2 - ax1)
        for j in range(i + 1, n):
            bx1, _, bx2, _ = boxes[j]
            bw = max(1.0, bx2 - bx1)
            overlap = min(ax2, bx2) - max(ax1, bx1)
            if overlap > 0 and (overlap / min(aw, bw)) >= 0.42:
                adj[i].append(j)
                adj[j].append(i)

    visited = [False] * n
    clusters: list[list[int]] = []
    for i in range(n):
        if visited[i]:
            continue
        stack = [i]
        visited[i] = True
        comp: list[int] = []
        while stack:
            cur = stack.pop()
            comp.append(cur)
            for nb in adj[cur]:
                if not visited[nb]:
                    visited[nb] = True
                    stack.append(nb)
        clusters.append(comp)

    best_cluster = list(range(n))
    if len(clusters) > 1:
        best_score = -1.0
        for comp in clusters:
            area = sum(max(1.0, boxes[k][2] - boxes[k][0]) * max(1.0, boxes[k][3] - boxes[k][1]) for k in comp)
            cx = float(np.mean([0.5 * (boxes[k][0] + boxes[k][2]) for k in comp]))
            center_dist = abs(cx - image_width_px * 0.5) / max(1.0, image_width_px * 0.5)
            center_weight = 1.0 - 0.35 * min(1.0, center_dist)
            score = area * (1.0 + 0.25 * len(comp)) * center_weight
            if score > best_score:
                best_score = score
                best_cluster = comp

    kept_set = set(best_cluster)
    kept_devices = [raw_devices[i] for i in sorted(kept_set)]
    dropped_count = n - len(kept_devices)

    # 2. Подгоняем 4 угла по краям основной стойки, если контур неточен или слишком широк
    widths = [max(1.0, float(d["bbox_px"][2] - d["bbox_px"][0])) for d in kept_devices]
    med_w = float(np.median(widths))
    full_w_devs = [d for d, w in zip(kept_devices, widths) if 0.72 * med_w <= w <= 1.28 * med_w]
    if len(full_w_devs) < 2:
        full_w_devs = kept_devices

    dev_x1 = min(float(d["bbox_px"][0]) for d in full_w_devs)
    dev_x2 = max(float(d["bbox_px"][2]) for d in full_w_devs)
    dev_y1 = min(float(d["bbox_px"][1]) for d in kept_devices)
    dev_y2 = max(float(d["bbox_px"][3]) for d in kept_devices)

    quad = points_to_array(corners)
    q_w = 0.5 * (float(np.linalg.norm(quad[1] - quad[0])) + float(np.linalg.norm(quad[2] - quad[3])))
    q_y1 = float(0.5 * (quad[0, 1] + quad[1, 1]))
    q_y2 = float(0.5 * (quad[2, 1] + quad[3, 1]))
    q_x1 = float(0.5 * (quad[0, 0] + quad[3, 0]))
    q_x2 = float(0.5 * (quad[1, 0] + quad[2, 0]))

    # Проверяем, хорошо ли существующий контур охватывает устройства
    width_ratio = q_w / max(med_w, 1.0)
    covers_y = q_y1 <= dev_y1 + 18 and q_y2 >= dev_y2 - 18
    covers_x = q_x1 <= dev_x1 + 22 and q_x2 >= dev_x2 - 22
    contour_is_good = (
        corners_source == "auto_inner_bay"
        and 0.92 <= width_ratio <= 1.22
        and covers_y
        and covers_x
    )

    if contour_is_good:
        return kept_devices, corners, corners_source, dropped_count

    # Подгоняем вертикальные линии x = a*y + b по левым и правым краям полноширинных устройств
    ys = np.array([0.5 * (float(d["bbox_px"][1]) + float(d["bbox_px"][3])) for d in full_w_devs], dtype=np.float64)
    ls = np.array([float(d["bbox_px"][0]) for d in full_w_devs], dtype=np.float64)
    rs = np.array([float(d["bbox_px"][2]) for d in full_w_devs], dtype=np.float64)

    y_top = dev_y1
    y_bot = dev_y2
    # Если найденный контур разумно расширяет верх/низ (например, свободные слоты сверху/снизу),
    # оставляем его границы, но только когда ширина контура близка к ширине устройств
    if 0.88 <= width_ratio <= 1.26:
        y_top = min(dev_y1, max(0.0, q_y1))
        y_bot = max(dev_y2, min(float(image_height_px), q_y2))

    y_span = float(ys.max() - ys.min()) if len(ys) else 0.0
    if len(full_w_devs) >= 3 and y_span > 40.0:
        al, bl = np.polyfit(ys, ls, 1)
        ar, br = np.polyfit(ys, rs, 1)
        # Ограничиваем наклон линий разумными пределами (|dx/dy| <= 0.25)
        if abs(al) > 0.25 or abs(ar) > 0.25:
            al, bl = 0.0, float(np.median(ls))
            ar, br = 0.0, float(np.median(rs))
    else:
        al, bl = 0.0, float(np.median(ls))
        ar, br = 0.0, float(np.median(rs))

    # Расширяем верх/низ вдоль направляющих, чтобы захватывать пустые секции и корпуса ПК внутри стойки
    if img_bgr is not None:
        y_top, y_bot = _extend_vertical_bounds_along_rails(
            img_bgr=img_bgr,
            al=float(al),
            bl=float(bl),
            ar=float(ar),
            br=float(br),
            y_top=y_top,
            y_bot=y_bot,
            q_y1=q_y1,
            q_y2=q_y2,
            image_width_px=image_width_px,
            image_height_px=image_height_px,
        )

    tl_x, bl_x = al * y_top + bl, al * y_bot + bl
    tr_x, br_x = ar * y_top + br, ar * y_bot + br

    fitted = np.array(
        [
            [max(0.0, min(image_width_px, tl_x)), max(0.0, min(image_height_px, y_top))],
            [max(0.0, min(image_width_px, tr_x)), max(0.0, min(image_height_px, y_top))],
            [max(0.0, min(image_width_px, br_x)), max(0.0, min(image_height_px, y_bot))],
            [max(0.0, min(image_width_px, bl_x)), max(0.0, min(image_height_px, y_bot))],
        ],
        dtype=np.float32,
    )
    return kept_devices, array_to_points(fitted), "auto_device_rails", dropped_count


def _estimate_perspective_skew(quad: np.ndarray) -> float:
    """Возвращает относительную разницу длин верхней/нижней или боковых сторон."""
    top_w = float(np.linalg.norm(quad[1] - quad[0]))
    bot_w = float(np.linalg.norm(quad[2] - quad[3]))
    left_h = float(np.linalg.norm(quad[3] - quad[0]))
    right_h = float(np.linalg.norm(quad[2] - quad[1]))
    w_skew = abs(top_w - bot_w) / max(top_w, bot_w, 1.0)
    h_skew = abs(left_h - right_h) / max(left_h, right_h, 1.0)
    return max(w_skew, h_skew)


def detect_suspect_occupied_slots(
    img_bgr: np.ndarray,
    quad: np.ndarray,
    n_u: int,
    slots: list[SlotState],
) -> int:
    """Проверяет помеченные как «свободные» слоты на наличие нестандартных объектов
    (например, обычного корпуса ПК на полке или тёмной панели, пропущенной детектором).

    Анализирует яркость, контраст и плотность контуров внутри каждого «свободного» слота
    на выровненной плоскости стойки. Возвращает число слотов, переведённых в статус `suspect`.
    """
    if n_u <= 0 or img_bgr is None:
        return 0
    tw = 480
    unit_px = 40
    th = n_u * unit_px
    dst = np.array([[0, 0], [tw, 0], [tw, th], [0, th]], dtype=np.float32)
    H = cv2.getPerspectiveTransform(order_corners(quad), dst)
    rect = cv2.warpPerspective(img_bgr, H, (tw, th))
    gray = cv2.cvtColor(rect, cv2.COLOR_BGR2GRAY)
    edges = cv2.Canny(gray, 50, 130)

    x0 = int(tw * 0.08)
    x1 = int(tw * 0.92)
    flagged = 0

    for slot in slots:
        if slot.status != "free":
            continue
        # Нумерация слотов снизу вверх -> координаты y сверху вниз
        y_top = (n_u - slot.u) * unit_px + int(unit_px * 0.14)
        y_bot = (n_u - slot.u + 1) * unit_px - int(unit_px * 0.14)
        strip = gray[y_top:y_bot, x0:x1]
        estrip = edges[y_top:y_bot, x0:x1]
        if strip.size == 0:
            continue

        mean_luma = float(np.mean(strip))
        std_luma = float(np.std(strip))
        edge_ratio = float(np.mean(estrip > 0))

        # Считаем слот подозрительным (вероятно занят ПК / полкой / пропущенной панелью),
        # если внутри заметная фактура и резкие контуры (не пустая тёмная ниша и не ровная стена)
        is_textured_object = edge_ratio >= 0.085 and std_luma >= 25.0
        is_bright_chassis = mean_luma >= 62.0 and std_luma >= 26.0 and edge_ratio >= 0.055
        if is_textured_object or is_bright_chassis:
            slot.status = "suspect"
            slot.reason = f"Возможен объект (контуры {edge_ratio * 100:.1f}%, σ={std_luma:.0f})"
            flagged += 1

    # Заполняем одиночный свободный 1U-слот, зажатый между двумя suspect-слотами (напр. стекло ПК)
    by_u = {s.u: s for s in slots}
    for s in slots:
        if s.status == "free":
            prev_s = by_u.get(s.u - 1)
            next_s = by_u.get(s.u + 1)
            if prev_s and next_s and prev_s.status == "suspect" and next_s.status == "suspect":
                s.status = "suspect"
                s.reason = "Внутри нестандартного объекта"
                flagged += 1

    return flagged


def find_free_windows(slots: list[SlotState], target_u: int) -> list[FreeWindow]:
    windows: list[FreeWindow] = []
    run_start: Optional[int] = None
    for slot in slots:
        if slot.status == "free":
            if run_start is None:
                run_start = slot.u
        elif run_start is not None:
            run_end = slot.u - 1
            length = run_end - run_start + 1
            windows.append(
                FreeWindow(
                    u_start=run_start,
                    u_end=run_end,
                    length_u=length,
                    fit_1u=length,
                    fit_2u=length // 2,
                    fit_3u=length // 3,
                    fit_4u=length // 4,
                    fit_target_u=length // max(1, target_u),
                )
            )
            run_start = None
    if run_start is not None and slots:
        run_end = slots[-1].u
        length = run_end - run_start + 1
        windows.append(
            FreeWindow(
                u_start=run_start,
                u_end=run_end,
                length_u=length,
                fit_1u=length,
                fit_2u=length // 2,
                fit_3u=length // 3,
                fit_4u=length // 4,
                fit_target_u=length // max(1, target_u),
            )
        )
    return windows


def build_packing(windows: list[FreeWindow], target_u: int) -> PackingSummary:
    target_u = max(1, int(target_u))
    max_1u = sum(w.fit_1u for w in windows)
    max_2u = sum(w.fit_2u for w in windows)
    max_3u = sum(w.fit_3u for w in windows)
    max_4u = sum(w.fit_4u for w in windows)
    target_windows = [w for w in windows if w.length_u >= target_u]
    target_max_count = sum(w.fit_target_u for w in windows)

    suggested_1u_slots: list[int] = []
    suggested_2u_blocks: list[SuggestedPlacement] = []
    mixed_optimal_2u: list[SuggestedPlacement] = []
    mixed_optimal_1u: list[int] = []

    for w in windows:
        for u in range(w.u_start, w.u_end + 1):
            suggested_1u_slots.append(u)
        pos = w.u_start
        while pos + 1 <= w.u_end:
            block = SuggestedPlacement(size_u=2, u_start=pos, u_end=pos + 1)
            suggested_2u_blocks.append(block)
            mixed_optimal_2u.append(block)
            pos += 2
        if pos == w.u_end:
            mixed_optimal_1u.append(pos)

    return PackingSummary(
        max_1u=max_1u,
        max_2u=max_2u,
        max_3u=max_3u,
        max_4u=max_4u,
        target_u=target_u,
        target_fits=target_max_count > 0,
        target_max_count=target_max_count,
        target_windows=target_windows,
        suggested_1u_slots=suggested_1u_slots,
        suggested_2u_blocks=suggested_2u_blocks,
        mixed_optimal_2u=mixed_optimal_2u,
        mixed_optimal_1u=mixed_optimal_1u,
    )


def check_mixed_packing(
    windows: list[FreeWindow], req_1u: int, req_2u: int
) -> MixCheckResult:
    """Проверяет, поместится ли заданная комбинация модулей 2U и 1U.

    Сначала размещает модули 2U с предпочтением чётных окон (чтобы не дробить запас),
    затем распределяет модули 1U начиная с самых маленьких оставшихся окон.
    """
    req_1u = max(0, int(req_1u))
    req_2u = max(0, int(req_2u))
    intervals = [[w.u_start, w.u_end] for w in windows]
    placements: list[SuggestedPlacement] = []

    placed_2u = 0
    while placed_2u < req_2u:
        # Ищем окно длиной >= 2: приоритет чётным и минимальным подходящим окнам
        candidates = [
            (idx, iv[1] - iv[0] + 1)
            for idx, iv in enumerate(intervals)
            if iv[1] - iv[0] + 1 >= 2
        ]
        if not candidates:
            break
        candidates.sort(key=lambda item: (item[1] % 2, item[1], intervals[item[0]][0]))
        best_idx = candidates[0][0]
        start = intervals[best_idx][0]
        placements.append(SuggestedPlacement(size_u=2, u_start=start, u_end=start + 1))
        intervals[best_idx][0] += 2
        placed_2u += 1

    placed_1u = 0
    while placed_1u < req_1u:
        candidates = [
            (idx, iv[1] - iv[0] + 1)
            for idx, iv in enumerate(intervals)
            if iv[1] - iv[0] + 1 >= 1
        ]
        if not candidates:
            break
        # Для 1U выгоднее занимать самые маленькие (особенно одиночные) окна
        candidates.sort(key=lambda item: (item[1], intervals[item[0]][0]))
        best_idx = candidates[0][0]
        start = intervals[best_idx][0]
        placements.append(SuggestedPlacement(size_u=1, u_start=start, u_end=start))
        intervals[best_idx][0] += 1
        placed_1u += 1

    leftover = sum(max(0, iv[1] - iv[0] + 1) for iv in intervals)
    fits = (placed_2u == req_2u) and (placed_1u == req_1u)
    placements.sort(key=lambda p: (p.u_start, p.size_u))

    if fits:
        msg = (
            f"Поместится: {req_2u} × 2U и {req_1u} × 1U "
            f"(останется свободно {leftover}U)."
        )
    else:
        missing_2u = req_2u - placed_2u
        missing_1u = req_1u - placed_1u
        parts = []
        if missing_2u > 0:
            parts.append(f"{missing_2u} × 2U")
        if missing_1u > 0:
            parts.append(f"{missing_1u} × 1U")
        msg = f"Не помещается: не хватает места под {', '.join(parts)}."

    return MixCheckResult(
        requested_1u=req_1u,
        requested_2u=req_2u,
        fits=fits,
        placements=placements,
        leftover_free_u=leftover,
        message=msg,
    )


def evaluate_rack_geometry(
    raw_devices: list[dict],
    corners: list[Point2D],
    corners_source: str,
    rack_height_u: Optional[int],
    target_u: int = 2,
    req_1u: int = 0,
    req_2u: int = 0,
    max_power_w: Optional[float] = None,
    max_weight_kg: Optional[float] = None,
    power_per_u_w: float = DEFAULT_POWER_PER_U_W,
    weight_per_u_kg: float = DEFAULT_WEIGHT_PER_U_KG,
    image_width_px: Optional[int] = None,
    image_height_px: Optional[int] = None,
    img_bgr: Optional[np.ndarray] = None,
    treat_blanks_as_free: bool = True,
    preset_suspect_slots: Optional[list[int]] = None,
) -> tuple[
    list[DeviceDetection],
    list[SlotState],
    list[FreeWindow],
    PackingSummary,
    Optional[MixCheckResult],
    CapacitySummary,
    RackSummary,
    list[str],
    Optional[AutoHeightEstimate],
]:
    """Переводит рамки устройств (в px исходного фото) в мм, U, слоты и раскладку."""
    quad = points_to_array(corners)
    warnings: list[str] = []

    skew = _estimate_perspective_skew(quad)
    if skew > 0.14:
        warnings.append(
            f"Заметен сильный наклон кадра ({skew * 100:.0f}%). "
            "Проверьте 4 угла монтажной зоны для максимальной точности."
        )

    quad_w_px = 0.5 * (
        float(np.linalg.norm(quad[1] - quad[0])) + float(np.linalg.norm(quad[2] - quad[3]))
    )

    auto_height: Optional[AutoHeightEstimate] = None
    # Определяем высоту стойки и режим масштаба
    if rack_height_u is not None and rack_height_u > 0:
        n_u = int(rack_height_u)
        scale_mode = "homography_preset"
    else:
        auto_height = estimate_rack_height_u(
            raw_devices=raw_devices,
            quad=quad,
            image_width_px=image_width_px,
            image_height_px=image_height_px,
            img_bgr=img_bgr,
        )
        n_u = auto_height.estimated_u
        if raw_devices:
            scale_mode = "auto_ai_combined"
        else:
            scale_mode = "auto_contour"

    rack_height_mm = n_u * UNIT_HEIGHT_MM
    dst_w = EIA_PANEL_WIDTH_MM * PX_PER_MM_RECTIFIED
    dst_h = rack_height_mm * PX_PER_MM_RECTIFIED
    dst = np.array([[0, 0], [dst_w, 0], [dst_w, dst_h], [0, dst_h]], dtype=np.float32)

    H = cv2.getPerspectiveTransform(quad, dst)
    H_inv = np.linalg.inv(H)
    scale_mm_per_px = EIA_PANEL_WIDTH_MM / max(quad_w_px, 1.0)

    def _project_pt(x: float, y: float) -> tuple[float, float]:
        vec = np.array([[[x, y]]], dtype=np.float32)
        p = cv2.perspectiveTransform(vec, H)[0, 0]
        return float(p[0]) / PX_PER_MM_RECTIFIED, float(p[1]) / PX_PER_MM_RECTIFIED

    def _unproject_pt(x_mm: float, y_mm: float) -> tuple[float, float]:
        vec = np.array([[[x_mm * PX_PER_MM_RECTIFIED, y_mm * PX_PER_MM_RECTIFIED]]], dtype=np.float32)
        p = cv2.perspectiveTransform(vec, H_inv)[0, 0]
        return float(p[0]), float(p[1])

    devices: list[DeviceDetection] = []
    dev_phys: dict[str, tuple[float, float, float, float]] = {}
    slot_claims: dict[int, list[tuple[str, float]]] = {u: [] for u in range(1, n_u + 1)}

    for idx, raw in enumerate(raw_devices, start=1):
        x1, y1, x2, y2 = [float(v) for v in raw["bbox_px"]]
        if x2 < x1:
            x1, x2 = x2, x1
        if y2 < y1:
            y1, y2 = y2, y1

        manual_flag = bool(raw.get("manual", False))
        mu_s = raw.get("manual_u_start")
        mu_e = raw.get("manual_u_end")
        if mu_s is not None and mu_e is not None:
            u_start = max(1, min(n_u, int(mu_s)))
            u_end = max(1, min(n_u, int(mu_e)))
            if u_end < u_start:
                u_start, u_end = u_end, u_start
            y_top_mm = (n_u - u_end) * UNIT_HEIGHT_MM
            y_bot_mm = (n_u - u_start + 1) * UNIT_HEIGHT_MM
            dev_top_from_floor = rack_height_mm - y_top_mm
            dev_bottom_from_floor = rack_height_mm - y_bot_mm
            height_mm = y_bot_mm - y_top_mm
            width_mm = EIA_PANEL_WIDTH_MM
            u_raw = float(u_end - u_start + 1)
            occupied = list(range(u_start, u_end + 1))
            u_height = len(occupied)
            uncertain = False
            # Точные экранные координаты по обратной гомографии (без смещения на наклоне!)
            tl_px = _unproject_pt(0.0, y_top_mm)
            tr_px = _unproject_pt(EIA_PANEL_WIDTH_MM, y_top_mm)
            bl_px = _unproject_pt(0.0, y_bot_mm)
            br_px = _unproject_pt(EIA_PANEL_WIDTH_MM, y_bot_mm)
            x1 = min(tl_px[0], tr_px[0], bl_px[0], br_px[0])
            x2 = max(tl_px[0], tr_px[0], bl_px[0], br_px[0])
            y1 = 0.5 * (tl_px[1] + tr_px[1])
            y2 = 0.5 * (bl_px[1] + br_px[1])
            tl_x, bl_x = 0.0, 0.0
            tr_x, br_x = EIA_PANEL_WIDTH_MM, EIA_PANEL_WIDTH_MM
            width_px = x2 - x1
            height_px = y2 - y1
        else:
            width_px = x2 - x1
            height_px = y2 - y1

            tl_x, tl_y = _project_pt(x1, y1)
            tr_x, tr_y = _project_pt(x2, y1)
            br_x, br_y = _project_pt(x2, y2)
            bl_x, bl_y = _project_pt(x1, y2)

            y_top_mm = max(0.0, min(rack_height_mm, 0.5 * (tl_y + tr_y)))
            y_bot_mm = max(0.0, min(rack_height_mm, 0.5 * (bl_y + br_y)))
            if y_bot_mm <= y_top_mm:
                continue

            height_mm = y_bot_mm - y_top_mm
            width_mm = abs(0.5 * ((tr_x - tl_x) + (br_x - bl_x)))
            u_raw_homog = height_mm / UNIT_HEIGHT_MM

            # Инвариантная к общей высоте оценка по собственным пропорциям 19" устройства (482.6 / 44.45)
            # Защищает от растягивания нижних 2U-блоков в 3U при съёмке сверху вниз.
            if (not manual_flag) and width_px >= 40 and 0.65 <= (width_mm / EIA_PANEL_WIDTH_MM) <= 1.35:
                u_local = (height_px / width_px) * (EIA_PANEL_WIDTH_MM / UNIT_HEIGHT_MM)
                if abs(u_local - u_raw_homog) <= 0.85:
                    u_raw = 0.55 * u_raw_homog + 0.45 * u_local
                else:
                    u_raw = u_raw_homog
            else:
                u_raw = u_raw_homog

            # Перевод из «сверху вниз» в стандартную нумерацию ЦОД «снизу вверх» (1U..N_U)
            dev_bottom_from_floor = rack_height_mm - y_bot_mm
            dev_top_from_floor = rack_height_mm - y_top_mm
            dev_center_mm = 0.5 * (dev_bottom_from_floor + dev_top_from_floor)

            # Выбираем непрерывное окно длиной u_int = max(1, round(u_raw)) с максимальным перекрытием
            u_int = max(1, min(n_u, int(round(u_raw))))
            best_start = 1
            best_score = -1.0
            for s_cand in range(1, n_u - u_int + 2):
                e_cand = s_cand + u_int - 1
                win_bot = (s_cand - 1) * UNIT_HEIGHT_MM
                win_top = e_cand * UNIT_HEIGHT_MM
                ov = max(0.0, min(dev_top_from_floor, win_top) - max(dev_bottom_from_floor, win_bot))
                win_center = 0.5 * (win_bot + win_top)
                score = ov - 0.01 * abs(dev_center_mm - win_center)
                if score > best_score:
                    best_score = score
                    best_start = s_cand

            occupied = list(range(best_start, best_start + u_int))
            u_start = occupied[0]
            u_end = occupied[-1]
            u_height = len(occupied)
            uncertain = abs(u_raw - u_height) > UNCERTAIN_U_DELTA

        dev_id = str(raw.get("id") or f"D{idx}")
        if "is_blank" in raw and raw["is_blank"] is not None:
            is_blank = bool(raw["is_blank"])
        elif not manual_flag and img_bgr is not None:
            is_blank = is_blank_plate_crop(img_bgr, [x1, y1, x2, y2])
        else:
            is_blank = False

        if not (treat_blanks_as_free and is_blank):
            dev_phys[dev_id] = (
                min(tl_x, bl_x),
                max(tr_x, br_x),
                dev_bottom_from_floor,
                dev_top_from_floor,
            )
            for u in occupied:
                s_bot = (u - 1) * UNIT_HEIGHT_MM
                s_top = u * UNIT_HEIGHT_MM
                ov_ratio = max(0.0, min(dev_top_from_floor, s_top) - max(dev_bottom_from_floor, s_bot)) / UNIT_HEIGHT_MM
                slot_claims[u].append((dev_id, ov_ratio))

        raw_label = str(raw.get("label") or "device")
        dev_type = normalize_device_type(raw.get("device_type") or raw_label)
        meta = get_device_type_meta(dev_type)
        dev_type_ru = str(meta["ru"])
        if is_blank:
            est_w = 0.0
            est_kg = round(u_height * 0.8, 2)
        elif raw.get("power_w") is not None:
            est_w = round(float(raw.get("power_w")), 1)
            est_kg = round(
                float(raw.get("weight_kg"))
                if raw.get("weight_kg") is not None
                else u_height * (float(meta["weight_kg_per_u"]) if dev_type != "device" else weight_per_u_kg),
                2,
            )
        else:
            unit_w = float(meta["power_w_per_u"]) if dev_type != "device" else power_per_u_w
            unit_kg = float(meta["weight_kg_per_u"]) if dev_type != "device" else weight_per_u_kg
            est_w = round(u_height * unit_w, 1)
            est_kg = round(
                float(raw.get("weight_kg")) if raw.get("weight_kg") is not None else u_height * unit_kg,
                2,
            )

        devices.append(
            DeviceDetection(
                id=dev_id,
                label=raw_label,
                device_type=dev_type,
                device_type_ru=dev_type_ru,
                confidence=round(float(raw.get("confidence", 1.0)), 3),
                bbox_px=BBoxPx(
                    x1=round(x1, 1),
                    y1=round(y1, 1),
                    x2=round(x2, 1),
                    y2=round(y2, 1),
                ),
                width_px=round(width_px, 1),
                height_px=round(height_px, 1),
                width_mm=round(width_mm, 1),
                height_mm=round(height_mm, 1),
                nominal_height_mm=round(u_height * UNIT_HEIGHT_MM, 1),
                u_raw=round(u_raw, 2),
                u_height=u_height,
                u_start=u_start,
                u_end=u_end,
                occupied_slots=occupied,
                uncertain=uncertain,
                is_blank=is_blank,
                manual=manual_flag,
                manual_u_start=u_start if (mu_s is not None and mu_e is not None) else None,
                manual_u_end=u_end if (mu_s is not None and mu_e is not None) else None,
                note=str(raw.get("note") or ("Заглушка" if is_blank else "")),
                power_w=raw.get("power_w"),
                weight_kg=raw.get("weight_kg"),
                estimated_power_w=est_w,
                estimated_weight_kg=est_kg,
            )
        )

    # Сортируем устройства сверху вниз (как на фото) для удобной таблицы
    devices.sort(key=lambda d: (-d.u_end, d.id))

    slots: list[SlotState] = []
    occupied_u = 0
    free_u = 0
    conflict_u = 0
    for u in range(1, n_u + 1):
        claims = slot_claims[u]
        if len(claims) == 0:
            slots.append(SlotState(u=u, status="free", device_ids=[]))
            free_u += 1
        elif len(claims) == 1:
            slots.append(SlotState(u=u, status="occupied", device_ids=[claims[0][0]]))
            occupied_u += 1
        else:
            # Если один блок реально занимает слот (>= 55%), а второй лишь слегка задевает край (< 40%) —
            # отдаём слот основному устройству, не создавая ложного конфликта
            sorted_claims = sorted(claims, key=lambda item: item[1], reverse=True)
            if sorted_claims[0][1] >= 0.55 and sorted_claims[1][1] < 0.40:
                slots.append(SlotState(u=u, status="occupied", device_ids=[sorted_claims[0][0]]))
                occupied_u += 1
            else:
                slots.append(SlotState(u=u, status="conflict", device_ids=[c[0] for c in sorted_claims]))
                occupied_u += 1
                conflict_u += 1

    # Отмечаем слоты под съёмными заглушками
    blank_slot_set = {u for d in devices if d.is_blank for u in d.occupied_slots}
    blank_u = len(blank_slot_set)
    for sl in slots:
        if sl.status == "free" and sl.u in blank_slot_set:
            sl.reason = "Заглушка (можно снять)"

    # Убираем «фантомные» одиночные свободные слоты, зажатые между двумя вплотную стоящими
    # устройствами (реальный зазор < 0.45U — физически меньше 20 мм, 1U-модуль туда не поместится).
    dev_by_id = {d.id: d for d in devices}
    slots_by_u = {sl.u: sl for sl in slots}
    for sl in slots:
        if sl.status != "free" or sl.u in blank_slot_set:
            continue
        prev_sl = slots_by_u.get(sl.u - 1)
        next_sl = slots_by_u.get(sl.u + 1)
        if not prev_sl or not next_sl:
            continue
        if prev_sl.status not in ("occupied", "conflict") or next_sl.status not in ("occupied", "conflict"):
            continue
        s_bot = (sl.u - 1) * UNIT_HEIGHT_MM
        s_top = sl.u * UNIT_HEIGHT_MM
        s_center = 0.5 * (s_bot + s_top)
        best_pair: Optional[tuple[float, str, float, float]] = None
        for low_id in prev_sl.device_ids:
            low_p = dev_phys.get(low_id)
            if not low_p:
                continue
            lx1, lx2, l_bot, l_top = low_p
            lw = max(1.0, lx2 - lx1)
            for high_id in next_sl.device_ids:
                if high_id == low_id:
                    continue
                high_p = dev_phys.get(high_id)
                if not high_p:
                    continue
                hx1, hx2, h_bot, h_top = high_p
                hw = max(1.0, hx2 - hx1)
                x_ov = min(lx2, hx2) - max(lx1, hx1)
                if x_ov < 0.45 * min(lw, hw):
                    continue
                gap_mm = h_bot - l_top
                if gap_mm < 0.45 * UNIT_HEIGHT_MM:
                    ov_low = max(0.0, min(l_top, s_top) - max(l_bot, s_bot))
                    ov_high = max(0.0, min(h_top, s_top) - max(h_bot, s_bot))
                    if ov_low > ov_high + 1e-3:
                        winner_id = low_id
                    elif ov_high > ov_low + 1e-3:
                        winner_id = high_id
                    else:
                        dist_low = abs(0.5 * (l_bot + l_top) - s_center)
                        dist_high = abs(0.5 * (h_bot + h_top) - s_center)
                        winner_id = low_id if dist_low <= dist_high else high_id
                    if best_pair is None or gap_mm < best_pair[0]:
                        best_pair = (gap_mm, winner_id, ov_low, ov_high)
        if best_pair is not None:
            _, winner_id, _, _ = best_pair
            sl.status = "occupied"
            sl.device_ids = [winner_id]
            sl.reason = "Зазор между блоками меньше 1U"
            occupied_u += 1
            free_u -= 1
            wdev = dev_by_id.get(winner_id)
            if wdev is not None and sl.u not in wdev.occupied_slots:
                wdev.occupied_slots = sorted(wdev.occupied_slots + [sl.u])
                wdev.u_start = wdev.occupied_slots[0]
                wdev.u_end = wdev.occupied_slots[-1]
                wdev.u_height = len(wdev.occupied_slots)
                wdev.nominal_height_mm = round(wdev.u_height * UNIT_HEIGHT_MM, 1)
                wmeta = get_device_type_meta(wdev.device_type)
                if wdev.is_blank:
                    wdev.estimated_power_w = 0.0
                    wdev.estimated_weight_kg = round(wdev.u_height * 0.8, 2)
                else:
                    if wdev.power_w is None:
                        unit_w = float(wmeta["power_w_per_u"]) if wdev.device_type != "device" else power_per_u_w
                        wdev.estimated_power_w = round(wdev.u_height * unit_w, 1)
                    if wdev.weight_kg is None:
                        unit_kg = float(wmeta["weight_kg_per_u"]) if wdev.device_type != "device" else weight_per_u_kg
                        wdev.estimated_weight_kg = round(wdev.u_height * unit_kg, 2)

    suspect_u = 0
    if img_bgr is not None:
        # Не помечаем как suspect слоты, где уже распознана съёмная заглушка
        non_blank_free = [sl for sl in slots if sl.u not in blank_slot_set]
        suspect_u = detect_suspect_occupied_slots(img_bgr, quad, n_u, non_blank_free)
        free_u -= suspect_u
    elif preset_suspect_slots:
        preset_set = set(preset_suspect_slots)
        for sl in slots:
            if sl.status == "free" and sl.u in preset_set and sl.u not in blank_slot_set:
                sl.status = "suspect"
                sl.reason = "Возможен нестандартный объект"
                suspect_u += 1
        free_u -= suspect_u

    uncertain_count = sum(1 for d in devices if d.uncertain)
    if blank_u > 0 and treat_blanks_as_free:
        warnings.append(f"Заглушки учтены как свободные: {blank_u}U")
    if suspect_u > 0:
        warnings.append(f"Возможно занято (нестандартный объект): {suspect_u}U")
    if conflict_u > 0:
        warnings.append(
            f"Обнаружено перекрытие устройств в {conflict_u} юн. "
            "Проверьте дублирующиеся рамки или скорректируйте углы."
        )
    if uncertain_count > 0:
        warnings.append(
            f"У {uncertain_count} устройств(а) дробная высота отличается от целого U "
            "более чем на 0.28U — помечены жёлтым."
        )

    free_windows = find_free_windows(slots, target_u=target_u)
    packing = build_packing(free_windows, target_u=target_u)

    mix_check: Optional[MixCheckResult] = None
    if req_1u > 0 or req_2u > 0:
        mix_check = check_mixed_packing(free_windows, req_1u=req_1u, req_2u=req_2u)

    est_power = 0.0
    est_weight = 0.0
    for d in devices:
        if d.estimated_power_w is not None:
            est_power += float(d.estimated_power_w)
        elif d.power_w is not None:
            est_power += float(d.power_w)
        else:
            est_power += d.u_height * power_per_u_w
        if d.estimated_weight_kg is not None:
            est_weight += float(d.estimated_weight_kg)
        elif d.weight_kg is not None:
            est_weight += float(d.weight_kg)
        else:
            est_weight += d.u_height * weight_per_u_kg

    rem_power = (max_power_w - est_power) if max_power_w is not None else None
    pow_pct = (est_power / max_power_w * 100.0) if (max_power_w and max_power_w > 0) else None
    rem_weight = (max_weight_kg - est_weight) if max_weight_kg is not None else None
    wgt_pct = (est_weight / max_weight_kg * 100.0) if (max_weight_kg and max_weight_kg > 0) else None

    capacity = CapacitySummary(
        max_power_w=round(max_power_w, 1) if max_power_w is not None else None,
        estimated_power_w=round(est_power, 1),
        remaining_power_w=round(rem_power, 1) if rem_power is not None else None,
        power_utilization_pct=round(pow_pct, 1) if pow_pct is not None else None,
        estimated_heat_btu_hr=round(est_power * WATTS_TO_BTU_HR, 1),
        max_weight_kg=round(max_weight_kg, 1) if max_weight_kg is not None else None,
        estimated_weight_kg=round(est_weight, 1),
        remaining_weight_kg=round(rem_weight, 1) if rem_weight is not None else None,
        weight_utilization_pct=round(wgt_pct, 1) if wgt_pct is not None else None,
        power_per_u_default_w=power_per_u_w,
        weight_per_u_default_kg=weight_per_u_kg,
    )

    largest_win = max((w.length_u for w in free_windows), default=0)
    summary = RackSummary(
        rack_height_u=n_u,
        rack_height_mm=round(rack_height_mm, 1),
        rack_width_mm=EIA_PANEL_WIDTH_MM,
        occupied_u=occupied_u,
        free_u=free_u,
        blank_u=blank_u,
        suspect_u=suspect_u,
        conflict_u=conflict_u,
        fill_percent=round((occupied_u / n_u) * 100.0, 1) if n_u > 0 else 0.0,
        device_count=len(devices),
        uncertain_count=uncertain_count,
        largest_free_window_u=largest_win,
        scale_mm_per_px=round(scale_mm_per_px, 3),
        scale_mode=scale_mode,
    )

    return devices, slots, free_windows, packing, mix_check, capacity, summary, warnings, auto_height

"""REST API FastAPI для сервиса «СтойкаСкан» (RackScan)."""

from __future__ import annotations

import base64
import csv
import io
import json
import re
import uuid
from pathlib import Path
from typing import Optional

import cv2
import numpy as np
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles

from .constants import (
    DEFAULT_POWER_PER_U_W,
    DEFAULT_WEIGHT_PER_U_KG,
    EIA_HOLE_PITCH_MM,
    EIA_INNER_OPENING_MM,
    EIA_PANEL_WIDTH_MM,
    PRESET_RACKS_U,
    STANDARD_TARGET_U,
    UNIT_HEIGHT_MM,
)
from .detector import RackDetector
from .geometry import detect_rack_corners, evaluate_rack_geometry, order_corners, refine_rack_from_devices
from .samples import get_sample_path, list_samples
from .schemas import (
    AnalyzeResponse,
    Point2D,
    PresetInfo,
    RecalculateRequest,
    SampleInfo,
)

app = FastAPI(
    title="СтойкаСкан API",
    description=(
        "Автоматический аудит 19-дюймовых серверных стоек (стандарт EIA-310 / IEC 60297): "
        "многоклассовое детектирование оборудования (YOLO26, 11 классов), выравнивание перспективы, "
        "расчёт занятых/свободных юнитов, питания/массы и подбор мест под 1U/2U/3U/4U модули."
    ),
    version="2.0.0",
)

MAX_UPLOAD_BYTES = 25 * 1024 * 1024  # 25 МБ на файл (защита памяти контейнера Railway)
MAX_BATCH_FILES = 12

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

detector = RackDetector()


def _decode_image(image_bytes: bytes) -> np.ndarray:
    if len(image_bytes) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="Файл слишком большой (максимум 25 МБ).")
    arr = np.frombuffer(image_bytes, dtype=np.uint8)
    img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if img is None:
        raise HTTPException(status_code=400, detail="Не удалось декодировать изображение.")
    h, w = img.shape[:2]
    if max(h, w) > 4096:
        scale = 4096.0 / max(h, w)
        img = cv2.resize(img, (max(1, int(round(w * scale))), max(1, int(round(h * scale)))), interpolation=cv2.INTER_AREA)
    return img


def _safe_filename_stem(name: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", name or "rack").strip("._-")
    return cleaned[:64] or "rack"


def _encode_data_url(img_bgr: np.ndarray, max_dim: int = 1400) -> str:
    h, w = img_bgr.shape[:2]
    scale = min(1.0, max_dim / max(h, w))
    out = img_bgr
    if scale < 1.0:
        out = cv2.resize(img_bgr, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_AREA)
    ok, buf = cv2.imencode(".jpg", out, [int(cv2.IMWRITE_JPEG_QUALITY), 88])
    if not ok:
        raise HTTPException(status_code=500, detail="Ошибка кодирования изображения.")
    b64 = base64.b64encode(buf.tobytes()).decode("ascii")
    return f"data:image/jpeg;base64,{b64}"


def _validate_corners(corners: list[Point2D]) -> None:
    if len(corners) != 4:
        raise HTTPException(status_code=400, detail="Требуется ровно 4 угла монтажной зоны.")
    for c in corners:
        if not (np.isfinite(c.x) and np.isfinite(c.y)):
            raise HTTPException(status_code=400, detail="Координаты углов должны быть конечными числами.")
    pts = order_corners(np.array([[c.x, c.y] for c in corners], dtype=np.float32))
    area = float(cv2.contourArea(pts))
    if not np.isfinite(area) or area < 100.0:
        raise HTTPException(
            status_code=400,
            detail="Углы монтажной зоны совпадают или лежат на одной прямой.",
        )
    if not cv2.isContourConvex(pts.astype(np.float32)):
        raise HTTPException(
            status_code=400,
            detail="Контур монтажной зоны самопересекается — проверьте порядок углов.",
        )


def _parse_corners(corners_json: Optional[str]) -> Optional[list[Point2D]]:
    if not corners_json:
        return None
    try:
        raw = json.loads(corners_json)
        if not isinstance(raw, list) or len(raw) != 4:
            raise ValueError("Ожидается массив из 4 точек.")
        parsed = [Point2D(x=float(p["x"]), y=float(p["y"])) for p in raw]
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Неверный формат corners: {exc}") from exc
    _validate_corners(parsed)
    return parsed


def _filter_devices_to_quad(raw_devices: list[dict], corners: list[Point2D]) -> tuple[list[dict], int]:
    """Оставляет только устройства, центры которых попадают внутрь ручного контура стойки."""
    if not raw_devices:
        return [], 0
    quad = order_corners(np.array([[c.x, c.y] for c in corners], dtype=np.float32))
    # Небольшой допуск наружу (для крепёжных «ушей» и слегка выступающих рамок)
    center = quad.mean(axis=0)
    expanded = center + (quad - center) * np.array([1.14, 1.06], dtype=np.float32)
    kept: list[dict] = []
    for raw in raw_devices:
        x1, y1, x2, y2 = [float(v) for v in raw["bbox_px"]]
        cx, cy = 0.5 * (x1 + x2), 0.5 * (y1 + y2)
        if cv2.pointPolygonTest(expanded.astype(np.float32), (cx, cy), False) >= 0:
            kept.append(raw)
    dropped = len(raw_devices) - len(kept)
    for idx, item in enumerate(kept, start=1):
        item["id"] = f"D{idx}"
    return kept, dropped


def _run_analysis(
    img_bgr: np.ndarray,
    filename: str,
    rack_height_u: Optional[int],
    corners_input: Optional[list[Point2D]],
    conf: float,
    target_u: int,
    req_1u: int,
    req_2u: int,
    max_power_w: Optional[float],
    max_weight_kg: Optional[float],
    power_per_u_w: float,
    weight_per_u_kg: float,
    include_image_data_url: bool = True,
    rack_id: Optional[str] = None,
    treat_blanks_as_free: bool = True,
) -> AnalyzeResponse:
    h, w = img_bgr.shape[:2]
    if corners_input is not None:
        corners = corners_input
        corners_source = "manual"
    else:
        corners, corners_source = detect_rack_corners(img_bgr)

    raw_devices = detector.detect(
        img_bgr=img_bgr,
        corners=corners,
        rack_height_u=rack_height_u,
        conf=conf,
    )

    dropped_count = 0
    if detector.mode != "heuristic_preview":
        if corners_input is None:
            raw_devices, corners, corners_source, dropped_count = refine_rack_from_devices(
                raw_devices=raw_devices,
                corners=corners,
                corners_source=corners_source,
                image_width_px=w,
                image_height_px=h,
                img_bgr=img_bgr,
            )
        else:
            raw_devices, dropped_count = _filter_devices_to_quad(raw_devices, corners)

    devices, slots, free_windows, packing, mix_check, capacity, summary, warnings, auto_height = (
        evaluate_rack_geometry(
            raw_devices=raw_devices,
            corners=corners,
            corners_source=corners_source,
            rack_height_u=rack_height_u,
            target_u=target_u,
            req_1u=req_1u,
            req_2u=req_2u,
            max_power_w=max_power_w,
            max_weight_kg=max_weight_kg,
            power_per_u_w=power_per_u_w,
            weight_per_u_kg=weight_per_u_kg,
            image_width_px=w,
            image_height_px=h,
            img_bgr=img_bgr,
            treat_blanks_as_free=treat_blanks_as_free,
        )
    )

    if dropped_count > 0:
        lbl = "вне выбранной области" if corners_input is not None else "с соседней стойки"
        warnings.append(f"Отфильтровано {lbl}: {dropped_count}")
    if detector.mode == "heuristic_preview":
        warnings.insert(0, "Превью OpenCV (веса best.pt не найдены)")

    return AnalyzeResponse(
        rack_id=rack_id or f"rack-{uuid.uuid4().hex[:8]}",
        filename=filename,
        image_width_px=w,
        image_height_px=h,
        detector_mode=detector.mode,  # type: ignore[arg-type]
        detector_label=detector.label,
        model_path=detector.model_path,
        corners=corners,
        corners_source=corners_source,
        image_data_url=_encode_data_url(img_bgr) if include_image_data_url else None,
        devices=devices,
        slots=slots,
        free_windows=free_windows,
        packing=packing,
        mix_check=mix_check,
        capacity=capacity,
        auto_height=auto_height,
        summary=summary,
        warnings=warnings,
    )


@app.get("/api/health", tags=["Система"])
def health() -> dict:
    return {
        "status": "ok",
        "detector_mode": detector.mode,
        "detector_label": detector.label,
        "model_path": detector.model_path,
        "note": detector.status_note,
    }


@app.post("/api/reload-model", tags=["Система"])
def reload_model() -> dict:
    loaded = detector.try_load_yolo()
    return {
        "reloaded": loaded,
        "detector_mode": detector.mode,
        "detector_label": detector.label,
        "note": detector.status_note,
    }


@app.get("/api/presets", response_model=PresetInfo, tags=["Справочник"])
def presets() -> PresetInfo:
    return PresetInfo(
        eia_panel_width_mm=EIA_PANEL_WIDTH_MM,
        eia_hole_pitch_mm=EIA_HOLE_PITCH_MM,
        eia_inner_opening_mm=EIA_INNER_OPENING_MM,
        unit_height_mm=UNIT_HEIGHT_MM,
        preset_racks_u=PRESET_RACKS_U,
        standard_target_u=STANDARD_TARGET_U,
        default_power_per_u_w=DEFAULT_POWER_PER_U_W,
        default_weight_per_u_kg=DEFAULT_WEIGHT_PER_U_KG,
    )


@app.get("/api/samples", response_model=list[SampleInfo], tags=["Демо"])
def samples() -> list[SampleInfo]:
    return list_samples()


@app.get("/api/samples/{sample_id}/image", tags=["Демо"])
def sample_image(sample_id: str) -> Response:
    found = get_sample_path(sample_id)
    if not found:
        raise HTTPException(status_code=404, detail="Демо-стойка не найдена.")
    _, path = found
    return Response(content=path.read_bytes(), media_type="image/jpeg")


@app.post("/api/samples/{sample_id}/analyze", response_model=AnalyzeResponse, tags=["Демо"])
def analyze_sample(
    sample_id: str,
    target_u: int = 2,
    req_1u: int = 0,
    req_2u: int = 0,
    conf: float = 0.25,
    auto_height: bool = True,
    max_power_w: Optional[float] = None,
    max_weight_kg: Optional[float] = None,
    power_per_u_w: float = DEFAULT_POWER_PER_U_W,
    weight_per_u_kg: float = DEFAULT_WEIGHT_PER_U_KG,
) -> AnalyzeResponse:
    found = get_sample_path(sample_id)
    if not found:
        raise HTTPException(status_code=404, detail="Демо-стойка не найдена.")
    info, path = found
    img_bgr = _decode_image(path.read_bytes())
    return _run_analysis(
        img_bgr=img_bgr,
        filename=info.filename,
        rack_height_u=None if auto_height else info.rack_height_u,
        corners_input=None,
        conf=conf,
        target_u=target_u,
        req_1u=req_1u,
        req_2u=req_2u,
        max_power_w=max_power_w,
        max_weight_kg=max_weight_kg,
        power_per_u_w=power_per_u_w,
        weight_per_u_kg=weight_per_u_kg,
        include_image_data_url=True,
        rack_id=info.id,
    )


@app.post("/api/analyze", response_model=AnalyzeResponse, tags=["Анализ"])
async def analyze(
    file: UploadFile = File(...),
    rack_height_u: Optional[int] = Form(default=None),
    corners: Optional[str] = Form(default=None),
    conf: float = Form(default=0.25),
    target_u: int = Form(default=2),
    req_1u: int = Form(default=0),
    req_2u: int = Form(default=0),
    max_power_w: Optional[float] = Form(default=None),
    max_weight_kg: Optional[float] = Form(default=None),
    power_per_u_w: float = Form(default=DEFAULT_POWER_PER_U_W),
    weight_per_u_kg: float = Form(default=DEFAULT_WEIGHT_PER_U_KG),
    include_image_data_url: bool = Form(default=True),
    treat_blanks_as_free: bool = Form(default=True),
) -> AnalyzeResponse:
    data = await file.read()
    if not data:
        raise HTTPException(status_code=400, detail="Пустой файл изображения.")
    img_bgr = _decode_image(data)
    parsed_corners = _parse_corners(corners)
    return _run_analysis(
        img_bgr=img_bgr,
        filename=file.filename or "rack.jpg",
        rack_height_u=rack_height_u if (rack_height_u and rack_height_u > 0) else None,
        corners_input=parsed_corners,
        conf=conf,
        target_u=target_u,
        req_1u=req_1u,
        req_2u=req_2u,
        max_power_w=max_power_w,
        max_weight_kg=max_weight_kg,
        power_per_u_w=power_per_u_w,
        weight_per_u_kg=weight_per_u_kg,
        include_image_data_url=include_image_data_url,
        treat_blanks_as_free=treat_blanks_as_free,
    )


@app.post("/api/analyze-batch", response_model=list[AnalyzeResponse], tags=["Анализ"])
async def analyze_batch(
    files: list[UploadFile] = File(...),
    rack_height_u: Optional[int] = Form(default=None),
    conf: float = Form(default=0.25),
    target_u: int = Form(default=2),
    req_1u: int = Form(default=0),
    req_2u: int = Form(default=0),
    max_power_w: Optional[float] = Form(default=None),
    max_weight_kg: Optional[float] = Form(default=None),
    power_per_u_w: float = Form(default=DEFAULT_POWER_PER_U_W),
    weight_per_u_kg: float = Form(default=DEFAULT_WEIGHT_PER_U_KG),
) -> list[AnalyzeResponse]:
    if not files:
        raise HTTPException(status_code=400, detail="Файлы не переданы.")
    results: list[AnalyzeResponse] = []
    skipped_empty = 0
    for f in files[:MAX_BATCH_FILES]:
        data = await f.read()
        if not data:
            skipped_empty += 1
            continue
        img_bgr = _decode_image(data)
        resp = _run_analysis(
            img_bgr=img_bgr,
            filename=f.filename or "rack.jpg",
            rack_height_u=rack_height_u if (rack_height_u and rack_height_u > 0) else None,
            corners_input=None,
            conf=conf,
            target_u=target_u,
            req_1u=req_1u,
            req_2u=req_2u,
            max_power_w=max_power_w,
            max_weight_kg=max_weight_kg,
            power_per_u_w=power_per_u_w,
            weight_per_u_kg=weight_per_u_kg,
            include_image_data_url=True,
        )
        results.append(resp)
    if not results:
        raise HTTPException(status_code=400, detail="Все переданные файлы оказались пустыми.")
    if skipped_empty > 0:
        results[0].warnings.append(f"Пропущено пустых файлов: {skipped_empty}")
    if len(files) > MAX_BATCH_FILES:
        results[0].warnings.append(f"Обработано первые {MAX_BATCH_FILES} из {len(files)} файлов")
    return results


@app.post("/api/recalculate", response_model=AnalyzeResponse, tags=["Анализ"])
def recalculate(payload: RecalculateRequest) -> AnalyzeResponse:
    """Пересчитывает геометрию, слоты и раскладку 1U/2U без повторного запуска детектора."""
    _validate_corners(payload.corners)

    raw_devices = [
        {
            "id": d.id,
            "label": d.label,
            "device_type": d.device_type or d.label,
            "confidence": d.confidence,
            "bbox_px": [d.bbox_px.x1, d.bbox_px.y1, d.bbox_px.x2, d.bbox_px.y2],
            "is_blank": d.is_blank,
            "manual": d.manual,
            "manual_u_start": d.manual_u_start,
            "manual_u_end": d.manual_u_end,
            "note": d.note,
            "power_w": d.power_w,
            "weight_kg": d.weight_kg,
        }
        for d in payload.devices
    ]

    devices, slots, free_windows, packing, mix_check, capacity, summary, warnings, auto_height = (
        evaluate_rack_geometry(
            raw_devices=raw_devices,
            corners=payload.corners,
            corners_source=payload.corners_source,
            rack_height_u=payload.rack_height_u,
            target_u=payload.target_u,
            req_1u=payload.req_1u,
            req_2u=payload.req_2u,
            max_power_w=payload.max_power_w,
            max_weight_kg=payload.max_weight_kg,
            power_per_u_w=payload.power_per_u_w,
            weight_per_u_kg=payload.weight_per_u_kg,
            image_width_px=payload.image_width_px,
            image_height_px=payload.image_height_px,
            treat_blanks_as_free=payload.treat_blanks_as_free,
            preset_suspect_slots=payload.suspect_slots,
        )
    )

    return AnalyzeResponse(
        rack_id=payload.rack_id,
        filename=payload.filename,
        image_width_px=payload.image_width_px,
        image_height_px=payload.image_height_px,
        detector_mode=payload.detector_mode,
        detector_label=payload.detector_label or detector.label,
        model_path=payload.model_path,
        corners=payload.corners,
        corners_source=payload.corners_source,
        image_data_url=None,
        devices=devices,
        slots=slots,
        free_windows=free_windows,
        packing=packing,
        mix_check=mix_check,
        capacity=capacity,
        auto_height=auto_height,
        summary=summary,
        warnings=warnings,
    )


@app.post("/api/export/csv", tags=["Экспорт"])
def export_csv(report: AnalyzeResponse) -> StreamingResponse:
    buf = io.StringIO()
    writer = csv.writer(buf, delimiter=";")
    writer.writerow(["Стойка", report.filename])
    writer.writerow(["Высота (U)", report.summary.rack_height_u])
    writer.writerow(["Занято (U)", report.summary.occupied_u])
    writer.writerow(["Свободно (U)", report.summary.free_u])
    writer.writerow(["Заполнение (%)", report.summary.fill_percent])
    writer.writerow(["Макс. модулей 1U", report.packing.max_1u])
    writer.writerow(["Макс. модулей 2U", report.packing.max_2u])
    writer.writerow(["Макс. модулей 3U", report.packing.max_3u])
    writer.writerow(["Макс. модулей 4U", report.packing.max_4u])
    writer.writerow([])
    writer.writerow(
        ["ID", "Тип", "Слоты (U)", "Высота (U)", "U (дробн.)", "Высота (мм)", "Ширина (мм)", "Питание (Вт)", "Масса (кг)", "Conf", "bbox_px", "Примечание"]
    )
    for d in report.devices:
        slots_str = f"U{d.u_start}" if d.u_start == d.u_end else f"U{d.u_start}-U{d.u_end}"
        bbox_str = f"{d.bbox_px.x1},{d.bbox_px.y1},{d.bbox_px.x2},{d.bbox_px.y2}"
        writer.writerow(
            [
                d.id,
                d.device_type_ru,
                slots_str,
                d.u_height,
                d.u_raw,
                d.height_mm,
                d.width_mm,
                d.estimated_power_w if d.estimated_power_w is not None else "",
                d.estimated_weight_kg if d.estimated_weight_kg is not None else "",
                d.confidence,
                bbox_str,
                d.note,
            ]
        )
    writer.writerow([])
    writer.writerow(["Свободные окна", "Начало (U)", "Конец (U)", "Длина (U)", "Под 1U", "Под 2U", "Под 3U", "Под 4U"])
    for idx, w in enumerate(report.free_windows, start=1):
        writer.writerow([f"W{idx}", w.u_start, w.u_end, w.length_u, w.fit_1u, w.fit_2u, w.fit_3u, w.fit_4u])

    csv_bytes = ("\ufeff" + buf.getvalue()).encode("utf-8")
    safe_id = _safe_filename_stem(report.rack_id)
    return StreamingResponse(
        iter([csv_bytes]),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{safe_id}_audit.csv"'},
    )


# Раздача собранного React-фронтенда в одном сервисе (Railway / Docker / прод)
_FRONTEND_DIST = Path(__file__).resolve().parents[2] / "frontend" / "dist"
if _FRONTEND_DIST.is_dir():
    _assets_dir = _FRONTEND_DIST / "assets"
    if _assets_dir.is_dir():
        app.mount("/assets", StaticFiles(directory=str(_assets_dir)), name="assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    def serve_spa(full_path: str):
        if full_path.startswith("api/") or full_path in ("docs", "redoc", "openapi.json"):
            raise HTTPException(status_code=404, detail="Не найдено")
        candidate = (_FRONTEND_DIST / full_path).resolve()
        if full_path and candidate.is_file() and _FRONTEND_DIST.resolve() in candidate.parents:
            return FileResponse(str(candidate))
        index_html = _FRONTEND_DIST / "index.html"
        if index_html.is_file():
            return FileResponse(str(index_html))
        raise HTTPException(status_code=404, detail="Фронтенд не собран")

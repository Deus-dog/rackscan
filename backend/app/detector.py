"""Загрузчик детектора YOLO26n (best.pt) и честный OpenCV превью-детектор.

Если файл обученных весов ml/weights/best.pt найден и установлен ultralytics,
используется реальная модель YOLO26n (1 класс: device).
Иначе автоматически включается режим heuristic_preview (анализ горизонтальных
панелей внутри монтажной зоны с помощью OpenCV), что явно отражается в API и UI.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Optional

import cv2
import numpy as np

from .constants import (
    CLASS_NAME,
    EIA_PANEL_WIDTH_MM,
    PRESET_RACKS_U,
    PX_PER_MM_RECTIFIED,
    UNIT_HEIGHT_MM,
    normalize_device_type,
)
from .geometry import estimate_true_rect_aspect, points_to_array
from .schemas import Point2D

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_WEIGHTS_PATH = PROJECT_ROOT / "ml" / "weights" / "best.pt"
DEFAULT_ENSEMBLE_PATH = PROJECT_ROOT / "ml" / "weights" / "rackscan_yolo26n_v4_960_best.pt"
DEFAULT_RECALL_AUX_PATH = PROJECT_ROOT / "ml" / "weights" / "aux_recall.pt"


def fuse_hybrid_mc_recall(
    b_mc: np.ndarray,
    c_mc: np.ndarray,
    cl_mc: np.ndarray,
    b_n: np.ndarray,
    c_n: np.ndarray,
    mc_thr: float = 0.12,
    n_thr: float = 0.22,
    mc_solo_thr: float = 0.50,
    n_solo_thr: float = 0.55,
    w_mc: float = 2.2,
    iou_thr: float = 0.45,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Гибрид многоклассовой YOLO26s-mc и 1-классовой YOLO26n-v3.

    Подтверждённые обеими моделями устройства получают точные рамки (с весом w_mc)
    и реальный класс оборудования от YOLO26s-mc; уверенные одиночные срабатывания
    1-классовой модели добираются с классом -1 (`device`).
    """
    m1 = c_mc >= mc_thr
    b1, c1, cl1 = b_mc[m1], c_mc[m1], cl_mc[m1]
    m2 = c_n >= n_thr
    b2, c2 = b_n[m2], c_n[m2]

    used_n: set[int] = set()
    out_b: list[np.ndarray] = []
    out_c: list[float] = []
    out_cl: list[int] = []

    for i in range(len(b1)):
        best_j, best_iou = -1, iou_thr
        for j in range(len(b2)):
            if j in used_n:
                continue
            ix1 = max(float(b1[i, 0]), float(b2[j, 0]))
            iy1 = max(float(b1[i, 1]), float(b2[j, 1]))
            ix2 = min(float(b1[i, 2]), float(b2[j, 2]))
            iy2 = min(float(b1[i, 3]), float(b2[j, 3]))
            inter = max(0.0, ix2 - ix1) * max(0.0, iy2 - iy1)
            ua = max(1.0, float((b1[i, 2] - b1[i, 0]) * (b1[i, 3] - b1[i, 1])))
            ub = max(1.0, float((b2[j, 2] - b2[j, 0]) * (b2[j, 3] - b2[j, 1])))
            iou = inter / (ua + ub - inter)
            if iou >= best_iou:
                best_iou, best_j = iou, j
        if best_j >= 0:
            used_n.add(best_j)
            wm = float(c1[i]) * w_mc
            wn = float(c2[best_j])
            out_b.append((b1[i] * wm + b2[best_j] * wn) / max(wm + wn, 1e-6))
            out_c.append(max(float(c1[i]), float(c2[best_j])))
            out_cl.append(int(cl1[i]))
        elif float(c1[i]) >= mc_solo_thr:
            out_b.append(b1[i])
            out_c.append(float(c1[i]))
            out_cl.append(int(cl1[i]))

    for j in range(len(b2)):
        if j not in used_n and float(c2[j]) >= n_solo_thr:
            out_b.append(b2[j])
            out_c.append(float(c2[j]))
            out_cl.append(-1)

    if not out_b:
        return (
            np.zeros((0, 4), dtype=np.float32),
            np.zeros((0,), dtype=np.float32),
            np.zeros((0,), dtype=np.int32),
        )
    ab = np.stack(out_b).astype(np.float32)
    ac = np.array(out_c, dtype=np.float32)
    acl = np.array(out_cl, dtype=np.int32)
    order = np.argsort(-ac)
    return ab[order], ac[order], acl[order]


def wbf_fuse_boxes(
    box_lists: list[np.ndarray],
    conf_lists: list[np.ndarray],
    weights: Optional[list[float]] = None,
    iou_thr: float = 0.52,
    cls_lists: Optional[list[np.ndarray]] = None,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Weighted Boxes Fusion (координаты в px). При передаче cls_lists сохраняет лучший класс."""
    if weights is None:
        weights = [1.0] * len(box_lists)
    w_sum_total = float(sum(weights))
    items: list[tuple[float, float, float, np.ndarray, int]] = []
    for li, (boxes, confs, wt) in enumerate(zip(box_lists, conf_lists, weights)):
        clss = cls_lists[li] if cls_lists is not None else np.zeros((len(boxes),), dtype=np.int32)
        for b, c, cl in zip(boxes, confs, clss):
            items.append((float(c) * wt, float(c), float(wt), b, int(cl)))
    if not items:
        return (
            np.zeros((0, 4), dtype=np.float32),
            np.zeros((0,), dtype=np.float32),
            np.zeros((0,), dtype=np.int32),
        )
    items.sort(key=lambda t: t[0], reverse=True)

    clusters: list[list] = []  # [weighted_sum, weight_sum, conf_sum, avg_box, cls_votes]
    for _, raw_c, wt, b, cl_id in items:
        best_ci = -1
        best_iou = iou_thr
        for ci, cl in enumerate(clusters):
            cb = cl[3]
            ix1 = max(float(b[0]), float(cb[0]))
            iy1 = max(float(b[1]), float(cb[1]))
            ix2 = min(float(b[2]), float(cb[2]))
            iy2 = min(float(b[3]), float(cb[3]))
            inter = max(0.0, ix2 - ix1) * max(0.0, iy2 - iy1)
            ua = max(1.0, float((b[2] - b[0]) * (b[3] - b[1])))
            ub = max(1.0, float((cb[2] - cb[0]) * (cb[3] - cb[1])))
            iou = inter / (ua + ub - inter)
            if iou >= best_iou:
                best_iou = iou
                best_ci = ci
        if best_ci >= 0:
            cl = clusters[best_ci]
            w_val = raw_c * wt
            cl[0] = cl[0] + b * w_val
            cl[1] += w_val
            cl[2] += w_val
            cl[3] = cl[0] / max(cl[1], 1e-6)
            cl[4][cl_id] = cl[4].get(cl_id, 0.0) + w_val
        else:
            w_val = raw_c * wt
            clusters.append([b * w_val, w_val, w_val, b.copy(), {cl_id: w_val}])

    out_b = np.stack([cl[3] for cl in clusters]).astype(np.float32)
    out_c = np.array([min(1.0, cl[2] / max(w_sum_total, 1e-6)) for cl in clusters], dtype=np.float32)
    out_cls = np.array([max(cl[4].items(), key=lambda kv: kv[1])[0] for cl in clusters], dtype=np.int32)
    order = np.argsort(-out_c)
    return out_b[order], out_c[order], out_cls[order]


def suppress_container_boxes(
    boxes: np.ndarray,
    min_children: int = 2,
    inside_thr: float = 0.72,
    child_ov_thr: float = 0.35,
) -> list[int]:
    """Удаляет «контейнерные» и гигантские ложные рамки, перекрывающие стек устройств по вертикали.

    Два консервативных правила (0 ложных удалений на реальных вертикальных блейдах/NAS):
      1. Классический контейнер: рамка целиком охватывает >= 2 вертикально отдельных блоков
         (inside >= 0.72), суммарно покрывающих >= 50% её высоты.
      2. Частично смещённый ложный мега-бокс (например, боковая стенка/дверь шкафа):
         перекрывает >= 3 вертикально отдельных значительно более мелких устройств
         (ov_y >= 0.55 * h_child, ov_x >= 0.45 * min(w_parent, w_child), area_child <= 0.45 * area_parent).
    """
    n = len(boxes)
    if n < 3:
        return list(range(n))
    areas = np.maximum(1.0, (boxes[:, 2] - boxes[:, 0]) * (boxes[:, 3] - boxes[:, 1]))
    drop: set[int] = set()

    def _select_distinct_y(cands: list[int]) -> list[int]:
        cands.sort(key=lambda k: float(boxes[k, 1]))
        distinct: list[int] = []
        for k in cands:
            ok = True
            for d in distinct:
                ov_y = max(0.0, min(float(boxes[k, 3]), float(boxes[d, 3])) - max(float(boxes[k, 1]), float(boxes[d, 1])))
                min_h = max(1.0, min(float(boxes[k, 3] - boxes[k, 1]), float(boxes[d, 3] - boxes[d, 1])))
                if ov_y / min_h > child_ov_thr:
                    ok = False
                    break
            if ok:
                distinct.append(k)
        return distinct

    for i in range(n):
        px1, py1, px2, py2 = [float(v) for v in boxes[i]]
        pw = max(1.0, px2 - px1)
        ph = max(1.0, py2 - py1)
        children: list[int] = []
        span_children: list[int] = []
        for j in range(n):
            if i == j:
                continue
            cx1, cy1, cx2, cy2 = [float(v) for v in boxes[j]]
            cw = max(1.0, cx2 - cx1)
            ch = max(1.0, cy2 - cy1)
            ix = max(0.0, min(px2, cx2) - max(px1, cx1))
            iy = max(0.0, min(py2, cy2) - max(py1, cy1))
            if areas[j] < areas[i] * 0.72 and (ix * iy) / areas[j] >= inside_thr:
                children.append(j)
            if (
                areas[j] <= areas[i] * 0.45
                and ph >= ch * 2.5
                and iy >= 0.55 * ch
                and ix >= 0.45 * min(pw, cw)
            ):
                span_children.append(j)

        if len(children) >= min_children:
            distinct = _select_distinct_y(children)
            if len(distinct) >= min_children:
                cov_h = sum(float(boxes[k, 3] - boxes[k, 1]) for k in distinct)
                if cov_h >= 0.50 * ph:
                    drop.add(i)
                    continue

        if len(span_children) >= 3:
            distinct_span = _select_distinct_y(span_children)
            if len(distinct_span) >= 3:
                drop.add(i)
    return [i for i in range(n) if i not in drop]


def _resolve_weights_path() -> Path:
    env_path = os.getenv("RACKSCAN_WEIGHTS")
    if env_path:
        return Path(env_path)
    return DEFAULT_WEIGHTS_PATH


class RackDetector:
    """Единая обёртка над YOLO26n и превью-детектором OpenCV."""

    def __init__(self) -> None:
        self._model = None
        self._aux_model = None
        self._fusion_mode = "single"
        self._model_path: Optional[Path] = None
        self._aux_model_path: Optional[Path] = None
        self._init_error: Optional[str] = None
        self.try_load_yolo()

    def try_load_yolo(self) -> bool:
        weights_path = _resolve_weights_path()
        if not weights_path.is_file():
            self._model = None
            self._aux_model = None
            self._fusion_mode = "single"
            self._model_path = None
            self._aux_model_path = None
            self._init_error = f"Файл весов не найден: {weights_path}"
            return False
        try:
            from ultralytics import YOLO  # type: ignore

            self._model = YOLO(str(weights_path))
            self._model_path = weights_path
            self._aux_model = None
            self._aux_model_path = None
            self._fusion_mode = "single"

            primary_nc = len(getattr(self._model, "names", {}) or {0: CLASS_NAME})
            use_hybrid = os.getenv("RACKSCAN_ENABLE_HYBRID", "1").lower() not in ("0", "false", "no")
            use_wbf = os.getenv("RACKSCAN_ENABLE_WBF", "1").lower() not in ("0", "false", "no")
            aux_env = os.getenv("RACKSCAN_AUX_WEIGHTS")

            if primary_nc > 1 and use_hybrid:
                aux_path = Path(aux_env) if aux_env else DEFAULT_RECALL_AUX_PATH
                if aux_path.is_file() and aux_path.resolve() != weights_path.resolve():
                    cand_aux = YOLO(str(aux_path))
                    aux_nc = len(getattr(cand_aux, "names", {}) or {0: CLASS_NAME})
                    if aux_nc == 1:
                        self._aux_model = cand_aux
                        self._aux_model_path = aux_path
                        self._fusion_mode = "hybrid_mc_recall"
                    elif aux_nc == primary_nc and use_wbf:
                        self._aux_model = cand_aux
                        self._aux_model_path = aux_path
                        self._fusion_mode = "wbf"
            elif primary_nc == 1 and use_wbf:
                aux_path = Path(aux_env) if aux_env else DEFAULT_ENSEMBLE_PATH
                if aux_path.is_file() and aux_path.resolve() != weights_path.resolve():
                    cand_aux = YOLO(str(aux_path))
                    aux_nc = len(getattr(cand_aux, "names", {}) or {0: CLASS_NAME})
                    if aux_nc == 1:
                        self._aux_model = cand_aux
                        self._aux_model_path = aux_path
                        self._fusion_mode = "wbf"

            self._init_error = None
            return True
        except Exception as exc:
            self._model = None
            self._aux_model = None
            self._fusion_mode = "single"
            self._model_path = None
            self._aux_model_path = None
            self._init_error = str(exc)
            return False

    @property
    def _model_arch_tag(self) -> str:
        name = (self._model_path.name.lower() if self._model_path else "")
        env_tag = os.getenv("RACKSCAN_ARCH", "").strip().lower()
        if env_tag in ("yolo26s", "yolo26m", "yolo26n"):
            return env_tag
        if "yolo26m" in name or "26m" in name:
            return "yolo26m"
        if "yolo26s" in name or "26s" in name:
            return "yolo26s"
        if self._model is not None:
            try:
                raw_m = getattr(self._model, "model", None)
                if raw_m is not None and hasattr(raw_m, "parameters"):
                    n_params = sum(p.numel() for p in raw_m.parameters())
                    if n_params >= 14_000_000:
                        return "yolo26m"
                    if n_params >= 5_000_000:
                        return "yolo26s"
            except Exception:
                pass
            if len(getattr(self._model, "names", {}) or {}) > 1:
                return "yolo26s"
        return "yolo26n"

    @property
    def mode(self) -> str:
        return self._model_arch_tag if self._model is not None else "heuristic_preview"

    @property
    def label(self) -> str:
        if self._model is not None:
            tag = self._model_arch_tag.upper()
            nc = len(getattr(self._model, "names", {}) or {0: CLASS_NAME})
            cls_tag = f", {nc} кл." if nc > 1 else ""
            if self._aux_model is not None and self._fusion_mode == "hybrid_mc_recall":
                return f"{tag}{cls_tag} + {self._aux_model_path.name} (Hybrid)"
            if self._aux_model is not None:
                return f"{tag}{cls_tag} ({self._model_path.name} + {self._aux_model_path.name} WBF)"
            return f"{tag}{cls_tag} ({self._model_path.name})"
        return "Превью-детектор OpenCV (веса YOLO26 ещё не добавлены)"

    @property
    def model_path(self) -> Optional[str]:
        return str(self._model_path) if self._model_path else None

    @property
    def status_note(self) -> Optional[str]:
        return self._init_error

    def detect(
        self,
        img_bgr: np.ndarray,
        corners: list[Point2D],
        rack_height_u: Optional[int],
        conf: float = 0.25,
    ) -> list[dict]:
        """Возвращает список словарей {id, label, confidence, bbox_px: [x1,y1,x2,y2]}."""
        if self._model is not None:
            return self._detect_yolo(img_bgr, conf=conf)
        return self._detect_heuristic_preview(img_bgr, corners, rack_height_u, conf=conf)

    def _detect_yolo(self, img_bgr: np.ndarray, conf: float) -> list[dict]:
        imgsz = int(os.getenv("RACKSCAN_IMGSZ", "960"))
        nms_iou = float(os.getenv("RACKSCAN_NMS_IOU", "0.45"))
        agnostic_nms = os.getenv("RACKSCAN_AGNOSTIC_NMS", "1").lower() not in ("0", "false", "no")

        names = getattr(self._model, "names", None) or {0: CLASS_NAME}
        if isinstance(names, list):
            names = {i: n for i, n in enumerate(names)}

        if self._aux_model is not None and self._fusion_mode == "hybrid_mc_recall":
            mc_thr = max(0.06, min(0.60, conf * 0.34))
            n_thr = max(0.12, min(0.65, conf * 0.63))
            mc_solo_thr = max(0.20, min(0.85, conf + 0.15))
            n_solo_thr = max(0.25, min(0.90, conf + 0.20))
            r1 = self._model.predict(source=img_bgr, imgsz=imgsz, conf=mc_thr, iou=nms_iou, agnostic_nms=agnostic_nms, verbose=False)[0]
            r2 = self._aux_model.predict(source=img_bgr, imgsz=imgsz, conf=n_thr, iou=nms_iou, verbose=False)[0]
            b1 = r1.boxes.xyxy.cpu().numpy() if r1.boxes is not None and len(r1.boxes) else np.zeros((0, 4), dtype=np.float32)
            c1 = r1.boxes.conf.cpu().numpy() if r1.boxes is not None and len(r1.boxes) else np.zeros((0,), dtype=np.float32)
            cl1 = r1.boxes.cls.cpu().numpy().astype(np.int32) if r1.boxes is not None and len(r1.boxes) else np.zeros((0,), dtype=np.int32)
            b2 = r2.boxes.xyxy.cpu().numpy() if r2.boxes is not None and len(r2.boxes) else np.zeros((0, 4), dtype=np.float32)
            c2 = r2.boxes.conf.cpu().numpy() if r2.boxes is not None and len(r2.boxes) else np.zeros((0,), dtype=np.float32)
            xyxy, confs, clss = fuse_hybrid_mc_recall(
                b1, c1, cl1, b2, c2,
                mc_thr=mc_thr,
                n_thr=n_thr,
                mc_solo_thr=mc_solo_thr,
                n_solo_thr=n_solo_thr,
                w_mc=2.2,
                iou_thr=0.45,
            )
        elif self._aux_model is not None:
            pre_conf = min(0.20, max(0.08, conf * 0.6))
            r1 = self._model.predict(source=img_bgr, imgsz=imgsz, conf=pre_conf, iou=nms_iou, agnostic_nms=agnostic_nms, verbose=False)[0]
            r2 = self._aux_model.predict(source=img_bgr, imgsz=imgsz, conf=pre_conf, iou=nms_iou, agnostic_nms=agnostic_nms, verbose=False)[0]
            b1 = r1.boxes.xyxy.cpu().numpy() if r1.boxes is not None and len(r1.boxes) else np.zeros((0, 4), dtype=np.float32)
            c1 = r1.boxes.conf.cpu().numpy() if r1.boxes is not None and len(r1.boxes) else np.zeros((0,), dtype=np.float32)
            cl1 = r1.boxes.cls.cpu().numpy().astype(np.int32) if r1.boxes is not None and len(r1.boxes) else np.zeros((0,), dtype=np.int32)
            b2 = r2.boxes.xyxy.cpu().numpy() if r2.boxes is not None and len(r2.boxes) else np.zeros((0, 4), dtype=np.float32)
            c2 = r2.boxes.conf.cpu().numpy() if r2.boxes is not None and len(r2.boxes) else np.zeros((0,), dtype=np.float32)
            cl2 = r2.boxes.cls.cpu().numpy().astype(np.int32) if r2.boxes is not None and len(r2.boxes) else np.zeros((0,), dtype=np.int32)
            xyxy, confs, clss = wbf_fuse_boxes([b1, b2], [c1, c2], weights=[1.0, 1.0], iou_thr=0.52, cls_lists=[cl1, cl2])
            mask = confs >= conf
            xyxy = xyxy[mask]
            confs = confs[mask]
            clss = clss[mask]
        else:
            results = self._model.predict(
                source=img_bgr,
                imgsz=imgsz,
                conf=conf,
                iou=nms_iou,
                agnostic_nms=agnostic_nms,
                verbose=False,
            )
            if not results:
                return []
            boxes = results[0].boxes
            if boxes is None or len(boxes) == 0:
                return []
            xyxy = boxes.xyxy.cpu().numpy()
            confs = boxes.conf.cpu().numpy()
            clss = boxes.cls.cpu().numpy().astype(np.int32) if boxes.cls is not None else np.zeros((len(xyxy),), dtype=np.int32)

        out: list[dict] = []
        if len(xyxy) == 0:
            return out
        keep = suppress_container_boxes(xyxy)
        for idx, k in enumerate(keep, start=1):
            x1, y1, x2, y2 = [float(v) for v in xyxy[k]]
            score = float(confs[k])
            cid = int(clss[k])
            raw_cls_name = CLASS_NAME if cid < 0 else str(names.get(cid, CLASS_NAME))
            dev_type = normalize_device_type(raw_cls_name)
            out.append(
                {
                    "id": f"D{idx}",
                    "label": raw_cls_name,
                    "device_type": dev_type,
                    "confidence": float(score),
                    "bbox_px": [x1, y1, x2, y2],
                    "manual": False,
                }
            )
        return out

    def _detect_heuristic_preview(
        self,
        img_bgr: np.ndarray,
        corners: list[Point2D],
        rack_height_u: Optional[int],
        conf: float,
    ) -> list[dict]:
        """Оценивает занятые горизонтальные полосы внутри распрямлённой рамы стойки.

        Используется только как демонстрационный превью-режим до обучения YOLO26n.
        """
        quad = points_to_array(corners)
        ih, iw = img_bgr.shape[:2]
        if rack_height_u and rack_height_u > 0:
            n_u = int(rack_height_u)
        else:
            ratio_hw, _ = estimate_true_rect_aspect(quad, iw, ih)
            est_u = ratio_hw * (EIA_PANEL_WIDTH_MM / UNIT_HEIGHT_MM)
            nearest = min(PRESET_RACKS_U, key=lambda p: abs(p - est_u))
            n_u = nearest if abs(nearest - est_u) <= 1.25 else max(4, min(60, int(round(est_u))))

        scale = PX_PER_MM_RECTIFIED
        dst_w = int(round(EIA_PANEL_WIDTH_MM * scale))
        dst_h = int(round(n_u * UNIT_HEIGHT_MM * scale))
        dst = np.array([[0, 0], [dst_w, 0], [dst_w, dst_h], [0, dst_h]], dtype=np.float32)

        H = cv2.getPerspectiveTransform(quad, dst)
        H_inv = np.linalg.inv(H)
        rect = cv2.warpPerspective(img_bgr, H, (dst_w, dst_h))

        gray = cv2.cvtColor(rect, cv2.COLOR_BGR2GRAY).astype(np.float32)
        # Исключаем узкие боковые края направляющих (6% слева и справа)
        x_pad = int(dst_w * 0.06)
        inner = gray[:, x_pad : dst_w - x_pad]
        unit_px = UNIT_HEIGHT_MM * scale

        # Построчный профиль текстуры и градиента (пустой проём заметно ровнее лицевой панели)
        row_std = np.std(inner, axis=1)
        sobel_x = np.abs(cv2.Sobel(inner, cv2.CV_32F, 1, 0, ksize=3))
        sobel_y = np.abs(cv2.Sobel(inner, cv2.CV_32F, 0, 1, ksize=3))
        row_gx = np.mean(sobel_x, axis=1)
        row_gy = np.mean(sobel_y, axis=1)
        row_mean = np.mean(inner, axis=1)

        # Нормализованный признак «наличия панели оборудования» в каждом юните
        unit_scores = np.zeros(n_u, dtype=np.float32)
        unit_bright = np.zeros(n_u, dtype=np.float32)
        for idx in range(n_u):
            y0 = int(round(idx * unit_px + unit_px * 0.14))
            y1 = int(round((idx + 1) * unit_px - unit_px * 0.14))
            if y1 <= y0:
                continue
            unit_scores[idx] = (
                float(np.mean(row_std[y0:y1])) * 0.7
                + float(np.mean(row_gx[y0:y1])) * 0.45
                + float(np.mean(row_gy[y0:y1])) * 0.2
            )
            unit_bright[idx] = float(np.mean(row_mean[y0:y1]))

        low_ref = float(np.percentile(unit_scores, 12))
        high_ref = float(np.percentile(unit_scores, 88))
        span = max(high_ref - low_ref, 1.0)
        norm_score = np.clip((unit_scores - low_ref) / span, 0.0, 1.0)

        # Для очень контрастных (чистых) стоек пустые проёмы сильно темнее и гладкие
        bright_low = float(np.percentile(unit_bright, 12))
        bright_high = float(np.percentile(unit_bright, 88))
        bright_span = max(bright_high - bright_low, 1.0)
        norm_bright = np.clip((unit_bright - bright_low) / bright_span, 0.0, 1.0)

        combined = 0.65 * norm_score + 0.35 * norm_bright
        # Порог учитывает ползунок confidence, но остаётся стабильным на демо-фото
        thresh = 0.28 + 0.18 * max(0.0, min(0.8, conf - 0.15))

        occupied_mask = np.zeros(n_u, dtype=bool)
        for idx in range(n_u):
            if unit_scores[idx] > 14.0 or combined[idx] >= thresh:
                # Отсеиваем явно пустую тёмную гладкую нишу
                if unit_scores[idx] > 8.5 and (combined[idx] >= thresh or unit_scores[idx] > 18.0):
                    occupied_mask[idx] = True

        # Группируем соседние занятые юниты, разрезая по чётким горизонтальным швам
        # (так 2 отдельных 1U-устройства рядом не сливаются в один 2U-блок)
        groups: list[tuple[int, int]] = []
        i = 0
        while i < n_u:
            if not occupied_mask[i]:
                i += 1
                continue
            start = i
            while i + 1 < n_u and occupied_mask[i + 1]:
                seam_y = int(round((i + 1) * unit_px))
                band = slice(max(0, seam_y - 5), min(dst_h, seam_y + 5))
                seam_gy = float(np.max(row_gy[band])) if band.stop > band.start else 0.0
                # Проверяем и разницу яркости / текстуры между соседними юнитами
                color_prev = np.mean(rect[int(round(i * unit_px + unit_px * 0.2)) : int(round((i + 1) * unit_px - unit_px * 0.2)), x_pad : dst_w - x_pad], axis=(0, 1))
                color_next = np.mean(rect[int(round((i + 1) * unit_px + unit_px * 0.2)) : int(round((i + 2) * unit_px - unit_px * 0.2)), x_pad : dst_w - x_pad], axis=(0, 1))
                color_diff = float(np.linalg.norm(color_prev - color_next))

                if seam_gy > 26.0 or color_diff > 10.5:
                    break
                i += 1
            groups.append((start, i))
            i += 1

        def _inv_pt(x: float, y: float) -> tuple[float, float]:
            vec = np.array([[[x, y]]], dtype=np.float32)
            p = cv2.perspectiveTransform(vec, H_inv)[0, 0]
            return float(p[0]), float(p[1])

        detections: list[dict] = []
        for idx, (top_idx, bot_idx) in enumerate(groups, start=1):
            y1_r = top_idx * unit_px + 2.0
            y2_r = (bot_idx + 1) * unit_px - 2.0
            x1_r = 1.0
            x2_r = float(dst_w - 1)
            pts = [_inv_pt(x1_r, y1_r), _inv_pt(x2_r, y1_r), _inv_pt(x2_r, y2_r), _inv_pt(x1_r, y2_r)]
            xs = [p[0] for p in pts]
            ys = [p[1] for p in pts]
            score = float(np.clip(0.62 + 0.33 * float(np.mean(combined[top_idx : bot_idx + 1])), 0.50, 0.96))
            detections.append(
                {
                    "id": f"D{idx}",
                    "label": CLASS_NAME,
                    "confidence": round(score, 3),
                    "bbox_px": [round(min(xs), 1), round(min(ys), 1), round(max(xs), 1), round(max(ys), 1)],
                    "manual": False,
                }
            )

        return detections

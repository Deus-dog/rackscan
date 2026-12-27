"""Pydantic-схемы запросов и ответов REST API «СтойкаСкан»."""

from __future__ import annotations

from typing import Literal, Optional
from pydantic import BaseModel, Field


class Point2D(BaseModel):
    x: float
    y: float


class BBoxPx(BaseModel):
    x1: float
    y1: float
    x2: float
    y2: float


class DeviceDetection(BaseModel):
    id: str
    label: str = "device"
    device_type: str = "device"
    device_type_ru: str = "Устройство"
    confidence: float = Field(ge=0.0, le=1.0)
    bbox_px: BBoxPx
    width_px: float
    height_px: float
    width_mm: float
    height_mm: float
    nominal_height_mm: float
    u_raw: float
    u_height: int
    u_start: int
    u_end: int
    occupied_slots: list[int]
    uncertain: bool = False
    is_blank: bool = False
    manual: bool = False
    manual_u_start: Optional[int] = None
    manual_u_end: Optional[int] = None
    note: str = ""
    power_w: Optional[float] = None
    weight_kg: Optional[float] = None
    estimated_power_w: Optional[float] = None
    estimated_weight_kg: Optional[float] = None


class SlotState(BaseModel):
    u: int
    status: Literal["occupied", "free", "conflict", "suspect"]
    device_ids: list[str] = Field(default_factory=list)
    reason: str = ""


class FreeWindow(BaseModel):
    u_start: int
    u_end: int
    length_u: int
    fit_1u: int
    fit_2u: int
    fit_3u: int
    fit_4u: int
    fit_target_u: int


class SuggestedPlacement(BaseModel):
    size_u: int
    u_start: int
    u_end: int


class PackingSummary(BaseModel):
    max_1u: int
    max_2u: int
    max_3u: int
    max_4u: int
    target_u: int
    target_fits: bool
    target_max_count: int
    target_windows: list[FreeWindow]
    suggested_1u_slots: list[int]
    suggested_2u_blocks: list[SuggestedPlacement]
    mixed_optimal_2u: list[SuggestedPlacement]
    mixed_optimal_1u: list[int]


class MixCheckResult(BaseModel):
    requested_1u: int
    requested_2u: int
    fits: bool
    placements: list[SuggestedPlacement]
    leftover_free_u: int
    message: str


class CapacitySummary(BaseModel):
    max_power_w: Optional[float] = None
    estimated_power_w: float
    remaining_power_w: Optional[float] = None
    power_utilization_pct: Optional[float] = None
    estimated_heat_btu_hr: float
    max_weight_kg: Optional[float] = None
    estimated_weight_kg: float
    remaining_weight_kg: Optional[float] = None
    weight_utilization_pct: Optional[float] = None
    power_per_u_default_w: float
    weight_per_u_default_kg: float


class HeightCandidate(BaseModel):
    rack_height_u: int
    score: float
    grid_residual_u: float


class AutoHeightEstimate(BaseModel):
    estimated_u: int
    raw_estimate_u: float
    confidence: float = Field(ge=0.0, le=1.0)
    method: str
    aspect_estimate_u: Optional[float] = None
    device_width_estimate_u: Optional[float] = None
    rail_fft_estimate_u: Optional[float] = None
    explanation: str
    candidates: list[HeightCandidate] = Field(default_factory=list)


class RackSummary(BaseModel):
    rack_height_u: int
    rack_height_mm: float
    rack_width_mm: float
    occupied_u: int
    free_u: int
    blank_u: int = 0
    suspect_u: int = 0
    conflict_u: int
    fill_percent: float
    device_count: int
    uncertain_count: int
    largest_free_window_u: int
    scale_mm_per_px: float
    scale_mode: Literal[
        "homography_preset",
        "auto_ai_combined",
        "auto_device_median",
        "auto_contour",
    ]


class AnalyzeResponse(BaseModel):
    rack_id: str
    filename: str
    image_width_px: int
    image_height_px: int
    detector_mode: Literal["yolo26s", "yolo26m", "yolo26n", "heuristic_preview"]
    detector_label: str
    model_path: Optional[str] = None
    corners: list[Point2D]
    corners_source: str
    image_data_url: Optional[str] = None
    devices: list[DeviceDetection]
    slots: list[SlotState]
    free_windows: list[FreeWindow]
    packing: PackingSummary
    mix_check: Optional[MixCheckResult] = None
    capacity: CapacitySummary
    auto_height: Optional[AutoHeightEstimate] = None
    summary: RackSummary
    warnings: list[str] = Field(default_factory=list)


class RecalculateDeviceInput(BaseModel):
    id: str
    label: str = "device"
    device_type: Optional[str] = None
    confidence: float = 1.0
    bbox_px: BBoxPx
    is_blank: bool = False
    manual: bool = False
    manual_u_start: Optional[int] = None
    manual_u_end: Optional[int] = None
    note: str = ""
    power_w: Optional[float] = None
    weight_kg: Optional[float] = None


class RecalculateRequest(BaseModel):
    rack_id: str
    filename: str
    image_width_px: int
    image_height_px: int
    detector_mode: Literal["yolo26s", "yolo26m", "yolo26n", "heuristic_preview"] = "heuristic_preview"
    detector_label: str = ""
    model_path: Optional[str] = None
    corners: list[Point2D]
    corners_source: str = "manual"
    rack_height_u: Optional[int] = None
    target_u: int = 2
    req_1u: int = 0
    req_2u: int = 0
    max_power_w: Optional[float] = None
    max_weight_kg: Optional[float] = None
    power_per_u_w: float = 120.0
    weight_per_u_kg: float = 6.5
    treat_blanks_as_free: bool = True
    suspect_slots: Optional[list[int]] = None
    devices: list[RecalculateDeviceInput]


class PresetInfo(BaseModel):
    eia_panel_width_mm: float
    eia_hole_pitch_mm: float
    eia_inner_opening_mm: float
    unit_height_mm: float
    preset_racks_u: list[int]
    standard_target_u: list[int]
    default_power_per_u_w: float
    default_weight_per_u_kg: float


class SampleInfo(BaseModel):
    id: str
    title: str
    description: str
    rack_height_u: int
    expected_occupied_u: int
    expected_free_u: int
    expected_max_1u: int
    expected_max_2u: int
    is_synthetic: bool = True
    filename: str

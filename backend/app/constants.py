EIA_PANEL_WIDTH_MM = 482.6
EIA_HOLE_PITCH_MM = 465.1
EIA_INNER_OPENING_MM = 450.0
UNIT_HEIGHT_MM = 44.45

PRESET_RACKS_U = [6, 8, 9, 10, 12, 14, 15, 16, 18, 20, 22, 24, 27, 28, 32, 36, 42, 45, 47]
STANDARD_TARGET_U = [1, 2, 3, 4, 6, 8]

UNCERTAIN_U_DELTA = 0.28
SLOT_OVERLAP_RATIO = 0.45
PX_PER_MM_RECTIFIED = 2.0

DEFAULT_POWER_PER_U_W = 120.0
DEFAULT_WEIGHT_PER_U_KG = 6.5
DEFAULT_MAX_POWER_W = 7000.0
DEFAULT_MAX_WEIGHT_KG = 1000.0
WATTS_TO_BTU_HR = 3.412141633

CLASS_NAME = "device"
CLASS_ID = 0

DEVICE_TYPE_META: dict[str, dict[str, object]] = {
    "closed_unit": {"ru": "Панель / заглушка", "power_w_per_u": 0.0, "weight_kg_per_u": 0.8},
    "firewall": {"ru": "Межсетевой экран", "power_w_per_u": 95.0, "weight_kg_per_u": 4.0},
    "gateway": {"ru": "Шлюз", "power_w_per_u": 65.0, "weight_kg_per_u": 3.5},
    "pdu": {"ru": "PDU / питание", "power_w_per_u": 20.0, "weight_kg_per_u": 3.5},
    "psu": {"ru": "Блок питания", "power_w_per_u": 120.0, "weight_kg_per_u": 4.0},
    "patch_panel": {"ru": "Патч-панель", "power_w_per_u": 0.0, "weight_kg_per_u": 1.5},
    "router": {"ru": "Маршрутизатор", "power_w_per_u": 110.0, "weight_kg_per_u": 5.0},
    "server": {"ru": "Сервер", "power_w_per_u": 220.0, "weight_kg_per_u": 9.0},
    "storage_unit": {"ru": "СХД / NAS", "power_w_per_u": 140.0, "weight_kg_per_u": 11.0},
    "switch": {"ru": "Коммутатор", "power_w_per_u": 90.0, "weight_kg_per_u": 4.5},
    "ups": {"ru": "ИБП", "power_w_per_u": 80.0, "weight_kg_per_u": 18.0},
    "device": {"ru": "Устройство", "power_w_per_u": DEFAULT_POWER_PER_U_W, "weight_kg_per_u": DEFAULT_WEIGHT_PER_U_KG},
}


def normalize_device_type(label: str | None) -> str:
    if not label:
        return "device"
    key = label.strip().lower().replace("-", "_").replace(" ", "_")
    return key if key in DEVICE_TYPE_META else "device"


def get_device_type_meta(label: str | None) -> dict[str, object]:
    return DEVICE_TYPE_META[normalize_device_type(label)]

import math
from dataclasses import dataclass
from pathlib import Path


APP_NAME = "Prox Local"
APP_VERSION = (Path(__file__).resolve().parents[1] / "VERSION").read_text(encoding="utf-8").strip()

MM_PER_INCH = 25.4

PREVIEW_DPI = 96

MAX_CARD_COPIES = 60

CARD_PRESETS = {
    "Poker / Standard (63 x 88 mm)": (63.0, 88.0),
    "Bridge (57 x 89 mm)": (57.0, 89.0),
    "Mini (44 x 67 mm)": (44.0, 67.0),
    "Tarot (70 x 120 mm)": (70.0, 120.0),
    "Custom": (63.0, 88.0),
}

PAPER_SIZES = {
    "A4": (210.0, 297.0),
    "Letter": (215.9, 279.4),
    "A3": (297.0, 420.0),
    "Legal": (215.9, 355.6),
}

IMAGE_TYPES = (".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff")

DEFAULTS = {
    "card_width": 63.0,
    "card_height": 88.0,
    "paper": "A4",
    "orientation": "Portrait",
    "margin": 0.0,
    "gap": 0.0,
    "column_offsets": [],
    "row_offsets": [],
    "bleed": 1.0,
    "dpi": 1200,
    "rounded": False,
    "round_radius": 3.0,
    "cut_lines": True,
    "cut_line_width": 10,
    "partial_cut_marks": True,
    "all_card_cut_marks": False,
    "sort_by_name": False,
    "debug_mode": False,
    "card_positions": {},
}


@dataclass
class Card:
    path: str
    count: int = 1
    upscaled_path: str | None = None


def page_dimensions(settings):
    width, height = PAPER_SIZES.get(settings["paper"], PAPER_SIZES["A4"])
    if settings["orientation"] == "Landscape":
        return height, width
    return width, height


def _axis_offsets(settings, key, count, axis):
    values = settings.get(key, [])
    if not isinstance(values, (list, tuple)):
        raise ValueError("{} offsets must be a list.".format(axis))
    offsets = []
    for index in range(count):
        value = values[index] if index < len(values) else 0.0
        if isinstance(value, bool):
            raise ValueError("{} {} offset must be a finite number.".format(axis, index + 1))
        try:
            offset = float(value)
        except (OverflowError, TypeError, ValueError):
            raise ValueError("{} {} offset must be a finite number.".format(axis, index + 1))
        if not math.isfinite(offset):
            raise ValueError("{} {} offset must be a finite number.".format(axis, index + 1))
        offsets.append(offset)
    return offsets


def layout_for(settings, item_count):
    page_width, page_height = page_dimensions(settings)
    margin = max(0.0, float(settings["margin"]))
    gap = max(0.0, float(settings["gap"]))
    bleed = max(0.0, float(settings["bleed"]))
    card_width = float(settings["card_width"])
    card_height = float(settings["card_height"])
    slot_width = card_width + 2 * bleed
    slot_height = card_height + 2 * bleed
    usable_width = page_width - 2 * margin
    usable_height = page_height - 2 * margin
    if usable_width < slot_width or usable_height < slot_height:
        raise ValueError("The card, bleed, and margins do not fit on the selected paper.")
    columns = max(1, int((usable_width + gap) // (slot_width + gap)))
    rows = max(1, int((usable_height + gap) // (slot_height + gap)))
    capacity = columns * rows
    column_offsets = _axis_offsets(settings, "column_offsets", columns, "Column")
    row_offsets = _axis_offsets(settings, "row_offsets", rows, "Row")
    start_x = margin + max(
        0.0,
        (usable_width - (columns * slot_width + (columns - 1) * gap)) / 2,
    )
    start_y = margin + max(
        0.0,
        (usable_height - (rows * slot_height + (rows - 1) * gap)) / 2,
    )
    column_positions = [
        start_x + index * (slot_width + gap) + offset
        for index, offset in enumerate(column_offsets)
    ]
    row_positions = [
        start_y + index * (slot_height + gap) + offset
        for index, offset in enumerate(row_offsets)
    ]
    for index, position in enumerate(column_positions):
        if position < margin or position + slot_width > page_width - margin:
            raise ValueError("Column {} offset moves cards outside the paper margins.".format(index + 1))
        if index and column_positions[index - 1] + slot_width > position:
            raise ValueError("Column offsets make columns overlap.")
    for index, position in enumerate(row_positions):
        if position < margin or position + slot_height > page_height - margin:
            raise ValueError("Row {} offset moves cards outside the paper margins.".format(index + 1))
        if index and row_positions[index - 1] + slot_height > position:
            raise ValueError("Row offsets make rows overlap.")
    return {
        "page_width": page_width,
        "page_height": page_height,
        "columns": columns,
        "rows": rows,
        "capacity": capacity,
        "pages": max(1, math.ceil(item_count / capacity)),
        "start_x": start_x,
        "start_y": start_y,
        "column_positions": column_positions,
        "row_positions": row_positions,
        "bleed": bleed,
    }


def card_slot(settings, absolute_index, default_slot, capacity):
    slot = settings.get("card_positions", {}).get(str(absolute_index), default_slot)
    if isinstance(slot, bool) or not isinstance(slot, int) or not 0 <= slot < capacity:
        raise ValueError("Card position must be a valid sheet slot.")
    return slot

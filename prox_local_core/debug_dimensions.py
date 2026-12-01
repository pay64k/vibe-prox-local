import math

from PIL import Image, ImageDraw

from .config import MM_PER_INCH


def _dimension_label(page, draw, center, label, font, color, line_length, vertical=False):
    bbox = draw.textbbox((0, 0), label, font=font)
    text_width = bbox[2] - bbox[0]
    text_height = bbox[3] - bbox[1]
    padding = 2
    if vertical:
        label_image = Image.new("RGBA", (text_width + padding * 2, text_height + padding * 2), "white")
        label_draw = ImageDraw.Draw(label_image)
        label_draw.text(
            (padding - bbox[0], padding - bbox[1]),
            label,
            font=font,
            fill=color,
        )
        label_image = label_image.rotate(90, expand=True)
        page.paste(
            label_image,
            (
                min(
                    max(0, round(center[0] - label_image.width / 2)),
                    page.width - label_image.width,
                ),
                min(
                    max(0, round(center[1] - label_image.height / 2)),
                    page.height - label_image.height,
                ),
            ),
            label_image,
        )
        return

    text_width = min(text_width, max(1, line_length - padding * 2))
    box_width = text_width + padding * 2
    box_height = text_height + padding * 2
    left = min(
        max(0, round(center[0] - box_width / 2)),
        page.width - box_width,
    )
    top = min(
        max(0, round(center[1] - box_height / 2)),
        page.height - box_height,
    )
    draw.rectangle(
        (left, top, left + box_width, top + box_height),
        fill="white",
    )
    draw.text(
        (left + padding - bbox[0], top + padding - bbox[1]),
        label,
        font=font,
        fill=color,
    )


def _draw_dimension_arrow(
    page,
    draw,
    start,
    end,
    label,
    font,
    dpi,
    vertical=False,
    label_center=None,
):
    color = "#176b7a"
    line_width = max(1, round(dpi / 300))
    arrow_size = max(2, round(dpi / MM_PER_INCH * 0.7))
    if vertical:
        x = round(start[0])
        y1, y2 = sorted((round(start[1]), round(end[1])))
        draw.line((x, y1, x, y2), fill=color, width=line_width)
        draw.polygon(
            ((x, y1), (x - arrow_size // 2, y1 + arrow_size), (x + arrow_size // 2, y1 + arrow_size)),
            fill=color,
        )
        draw.polygon(
            ((x, y2), (x - arrow_size // 2, y2 - arrow_size), (x + arrow_size // 2, y2 - arrow_size)),
            fill=color,
        )
        _dimension_label(
            page,
            draw,
            label_center or (x, (y1 + y2) / 2),
            label,
            font,
            color,
            y2 - y1,
            vertical=True,
        )
        return

    x1, x2 = sorted((round(start[0]), round(end[0])))
    y = round(start[1])
    draw.line((x1, y, x2, y), fill=color, width=line_width)
    draw.polygon(
        ((x1, y), (x1 + arrow_size, y - arrow_size // 2), (x1 + arrow_size, y + arrow_size // 2)),
        fill=color,
    )
    draw.polygon(
        ((x2, y), (x2 - arrow_size, y - arrow_size // 2), (x2 - arrow_size, y + arrow_size // 2)),
        fill=color,
    )
    _dimension_label(
        page,
        draw,
        ((x1 + x2) / 2, y),
        label,
        font,
        color,
        x2 - x1,
    )


def _draw_horizontal_callout(page, draw, measured, center_x, y, label, font, dpi):
    color = "#5b9aa5"
    box = draw.textbbox((0, 0), label, font=font)
    label_width = box[2] - box[0]
    arrow_size = max(2, round(dpi / MM_PER_INCH * 0.7))
    # Enlarged callout arrows keep tiny bleed and gap labels readable.
    callout_width = max(
        round(12 * dpi / MM_PER_INCH),
        label_width + 2 * arrow_size + 8,
    )
    callout_start = center_x - callout_width / 2
    callout_end = center_x + callout_width / 2
    actual_start, actual_end, actual_y = measured
    draw.line(
        (actual_start, actual_y, callout_start, y),
        fill=color,
        width=max(1, round(dpi / 600)),
    )
    draw.line(
        (actual_end, actual_y, callout_end, y),
        fill=color,
        width=max(1, round(dpi / 600)),
    )
    _draw_dimension_arrow(
        page,
        draw,
        (callout_start, y),
        (callout_end, y),
        label,
        font,
        dpi,
    )


def _draw_vertical_callout(page, draw, measured, x, center_y, label, font, dpi):
    color = "#5b9aa5"
    box = draw.textbbox((0, 0), label, font=font)
    label_width = box[2] - box[0]
    arrow_size = max(2, round(dpi / MM_PER_INCH * 0.7))
    callout_height = max(
        round(12 * dpi / MM_PER_INCH),
        label_width + 2 * arrow_size + 8,
    )
    callout_start = center_y - callout_height / 2
    callout_end = center_y + callout_height / 2
    actual_start, actual_end, actual_x = measured
    draw.line(
        (actual_x, actual_start, x, callout_start),
        fill=color,
        width=max(1, round(dpi / 600)),
    )
    draw.line(
        (actual_x, actual_end, x, callout_end),
        fill=color,
        width=max(1, round(dpi / 600)),
    )
    _draw_dimension_arrow(
        page,
        draw,
        (x, callout_start),
        (x, callout_end),
        label,
        font,
        dpi,
        vertical=True,
    )


def draw_debug_dimensions(page, settings, layout, item_count, dpi, font_factory):
    if item_count <= 0:
        return

    scale = dpi / MM_PER_INCH
    card_width = float(settings["card_width"])
    card_height = float(settings["card_height"])
    bleed = float(layout["bleed"])
    slot_width = card_width + 2 * bleed
    slot_height = card_height + 2 * bleed
    columns = min(layout["columns"], item_count)
    rows = math.ceil(item_count / layout["columns"])
    first_x = layout["column_positions"][0]
    first_y = layout["row_positions"][0]
    last_x = layout["column_positions"][columns - 1]
    last_y = layout["row_positions"][rows - 1]
    total_width = last_x + slot_width - first_x
    total_height = last_y + slot_height - first_y

    draw = ImageDraw.Draw(page)
    top_space = max(0, round(first_y * scale))
    font_size = min(
        max(5, round(dpi * 5 / 72)),
        max(4, round(top_space / 7)),
    )
    font = font_factory(font_size)
    font_bbox = draw.textbbox((0, 0), "Hg", font=font)
    font_height = max(1, font_bbox[3] - font_bbox[1])
    line_spacing = max(font_height + 2, round(2.5 * scale))
    x_start = round(first_x * scale)
    x_end = round((last_x + slot_width) * scale)
    y_start = round(first_y * scale)
    top_total_y = max(0, y_start - line_spacing * 4)
    top_overall_y = max(0, y_start - line_spacing * 3)
    top_card_y = max(0, y_start - line_spacing * 2)
    top_bleed_y = max(0, y_start - line_spacing)
    line_width = max(1, round(dpi / 300))

    draw.line((x_start, y_start, x_start, top_total_y), fill="#5b9aa5", width=line_width)
    draw.line((x_end, y_start, x_end, top_total_y), fill="#5b9aa5", width=line_width)
    _draw_dimension_arrow(
        page,
        draw,
        (x_start, top_total_y),
        (x_end, top_total_y),
        "Total length {} mm".format(format_mm(total_width)),
        font,
        dpi,
    )

    first_slot_end = round((first_x + slot_width) * scale)
    draw.line((x_start, y_start, x_start, top_overall_y), fill="#5b9aa5", width=line_width)
    draw.line((first_slot_end, y_start, first_slot_end, top_overall_y), fill="#5b9aa5", width=line_width)
    _draw_dimension_arrow(
        page,
        draw,
        (x_start, top_overall_y),
        (first_slot_end, top_overall_y),
        "Overall width {} mm".format(format_mm(slot_width)),
        font,
        dpi,
    )

    trim_start = round((first_x + bleed) * scale)
    trim_end = round((first_x + bleed + card_width) * scale)
    draw.line((trim_start, y_start, trim_start, top_card_y), fill="#5b9aa5", width=line_width)
    draw.line((trim_end, y_start, trim_end, top_card_y), fill="#5b9aa5", width=line_width)
    _draw_dimension_arrow(
        page,
        draw,
        (trim_start, top_card_y),
        (trim_end, top_card_y),
        "Card width {} mm".format(format_mm(card_width)),
        font,
        dpi,
    )

    for column in range(columns):
        slot_x = layout["column_positions"][column]
        center_x = round((slot_x + slot_width / 2) * scale)
        actual_start = round(slot_x * scale)
        actual_end = round((slot_x + bleed) * scale)
        _draw_horizontal_callout(
            page,
            draw,
            (actual_start, actual_end, y_start),
            center_x,
            top_bleed_y,
            "{} mm each side".format(format_mm(bleed)),
            font,
            dpi,
        )

    if columns > 1:
        gap_start = layout["column_positions"][0] + slot_width
        gap_end = layout["column_positions"][1]
        _draw_horizontal_callout(
            page,
            draw,
            (
                round(gap_start * scale),
                round(gap_end * scale),
                y_start,
            ),
            round((gap_start + gap_end) * scale / 2),
            top_bleed_y,
            "Gap {} mm".format(format_mm(settings["gap"])),
            font,
            dpi,
        )

    first_trim_y = round((first_y + bleed) * scale)
    first_trim_end_y = round((first_y + bleed + card_height) * scale)
    left_space = round(first_x * scale)
    card_height_x = max(0, left_space - round(2 * scale))
    overall_height_x = max(0, left_space - round(6 * scale))
    total_height_x = max(0, left_space - round(10 * scale))
    draw.line((left_space, first_trim_y, card_height_x, first_trim_y), fill="#5b9aa5", width=line_width)
    draw.line(
        (left_space, first_trim_end_y, card_height_x, first_trim_end_y),
        fill="#5b9aa5",
        width=line_width,
    )
    _draw_dimension_arrow(
        page,
        draw,
        (card_height_x, first_trim_y),
        (card_height_x, first_trim_end_y),
        "{} mm".format(format_mm(card_height)),
        font,
        dpi,
        vertical=True,
    )

    overall_start_y = round(first_y * scale)
    overall_end_y = round((first_y + slot_height) * scale)
    draw.line(
        (left_space, overall_start_y, overall_height_x, overall_start_y),
        fill="#5b9aa5",
        width=line_width,
    )
    draw.line(
        (left_space, overall_end_y, overall_height_x, overall_end_y),
        fill="#5b9aa5",
        width=line_width,
    )
    _draw_dimension_arrow(
        page,
        draw,
        (overall_height_x, overall_start_y),
        (overall_height_x, overall_end_y),
        "Overall height {} mm".format(format_mm(slot_height)),
        font,
        dpi,
        vertical=True,
    )

    total_start_y = round(first_y * scale)
    total_end_y = round((last_y + slot_height) * scale)
    draw.line((left_space, total_start_y, total_height_x, total_start_y), fill="#5b9aa5", width=line_width)
    draw.line((left_space, total_end_y, total_height_x, total_end_y), fill="#5b9aa5", width=line_width)
    _draw_dimension_arrow(
        page,
        draw,
        (total_height_x, total_start_y),
        (total_height_x, total_end_y),
        "Total height {} mm".format(format_mm(total_height)),
        font,
        dpi,
        vertical=True,
        label_center=(
            total_height_x,
            total_start_y + (total_end_y - total_start_y) * (1 - 0.25 / rows),
        ),
    )

    if rows > 1:
        row_gap_start = layout["row_positions"][0] + slot_height
        row_gap_end = layout["row_positions"][1]
        gap_x = max(0, left_space - round(14 * scale))
        _draw_vertical_callout(
            page,
            draw,
            (
                round(row_gap_start * scale),
                round(row_gap_end * scale),
                left_space,
            ),
            gap_x,
            round((row_gap_start + row_gap_end) * scale / 2),
            "Gap {} mm".format(format_mm(settings["gap"])),
            font,
            dpi,
        )


def format_mm(value):
    value = float(value)
    if value.is_integer():
        return str(int(value))
    return "{:.1f}".format(value).rstrip("0").rstrip(".")

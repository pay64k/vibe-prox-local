import os
from concurrent.futures import ThreadPoolExecutor, as_completed

from PIL import Image, ImageDraw, ImageFont, ImageOps

from .config import MM_PER_INCH, card_slot, Card
from .debug_dimensions import draw_debug_dimensions


def card_image_path(card):
    upscaled_path = getattr(card, "upscaled_path", None)
    if upscaled_path and os.path.isfile(upscaled_path):
        return upscaled_path
    return card.path


def _card_image_cache_key(card, settings, size_px, is_preview):
    path = card_image_path(card)
    stat = os.stat(path)
    return (
        os.path.normcase(os.path.abspath(path)),
        stat.st_mtime_ns,
        stat.st_size,
        size_px,
        is_preview,
    )


def load_card_image(card, settings, size_px, image_cache=None, is_preview=False):
    cache_key = _card_image_cache_key(card, settings, size_px, is_preview)
    if image_cache is not None and cache_key in image_cache:
        image_cache.move_to_end(cache_key)
        return image_cache[cache_key]

    with Image.open(card_image_path(card)) as source:
        if is_preview:
            orientation = source.getexif().get(274)
            oriented_width, oriented_height = source.size
            transposed = orientation in (5, 6, 7, 8)
            if transposed:
                oriented_width, oriented_height = oriented_height, oriented_width
            scale = 2 * min(size_px[0] / oriented_width, size_px[1] / oriented_height)
            thumbnail_size = (
                max(1, round(oriented_width * scale)),
                max(1, round(oriented_height * scale)),
            )
            if transposed:
                thumbnail_size = thumbnail_size[::-1]
            source.draft("RGB", thumbnail_size)
            if source.format == "PNG":
                source.thumbnail(thumbnail_size, Image.Resampling.LANCZOS)
        image = ImageOps.exif_transpose(source).convert("RGB")
    image = ImageOps.fit(image, size_px, method=Image.Resampling.LANCZOS)
    if image_cache is not None:
        image_cache[cache_key] = image
        while len(image_cache) > 48:
            image_cache.popitem(last=False)
    return image

def extend_image_edges(image, amount):
    if amount <= 0:
        return image
    width, height = image.size
    extended = Image.new("RGB", (width + 2 * amount, height + 2 * amount))
    extended.paste(image, (amount, amount))
    extended.paste(
        image.crop((0, 0, width, 1)).resize((width, amount), Image.Resampling.NEAREST),
        (amount, 0),
    )
    extended.paste(
        image.crop((0, height - 1, width, height)).resize((width, amount), Image.Resampling.NEAREST),
        (amount, amount + height),
    )
    extended.paste(
        image.crop((0, 0, 1, height)).resize((amount, height), Image.Resampling.NEAREST),
        (0, amount),
    )
    extended.paste(
        image.crop((width - 1, 0, width, height)).resize((amount, height), Image.Resampling.NEAREST),
        (amount + width, amount),
    )
    for x, y, color in (
        (0, 0, image.getpixel((0, 0))),
        (amount + width, 0, image.getpixel((width - 1, 0))),
        (0, amount + height, image.getpixel((0, height - 1))),
        (amount + width, amount + height, image.getpixel((width - 1, height - 1))),
    ):
        extended.paste(color, (x, y, x + amount, y + amount))
    return extended

def font_at_size(size):
    for candidate in ("arial.ttf", "Arial.ttf", "DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(candidate, size)
        except OSError:
            pass
    return ImageFont.load_default()


def _cut_mark_width(settings, dpi, is_preview):
    mark_width = int(settings["cut_line_width"])
    if is_preview:
        mark_width = max(
            1,
            round(mark_width * dpi / float(settings["dpi"])),
        )
    return mark_width


def _draw_partial_corner_marks(draw, bounds, corner_marks, mark_width, dpi):
    x1, y1, x2, y2 = bounds
    length = max(1, round(5 * dpi / MM_PER_INCH))
    top_left, top_right, bottom_right, bottom_left = corner_marks
    if top_left:
        draw.line(
            (x1, y1 + 1, x1, y1 + length + 1),
            fill="#00ff00",
            width=mark_width,
        )
        draw.line(
            (x1 + 1, y1, x1 + length + 1, y1),
            fill="#00ff00",
            width=mark_width,
        )
    if top_right:
        draw.line(
            (x2, y1 + 1, x2, y1 + length + 1),
            fill="#00ff00",
            width=mark_width,
        )
        draw.line(
            (x2 - length - 1, y1, x2 - 1, y1),
            fill="#00ff00",
            width=mark_width,
        )
    if bottom_right:
        draw.line(
            (x2, y2 - length - 1, x2, y2 - 1),
            fill="#00ff00",
            width=mark_width,
        )
        draw.line(
            (x2 - length - 1, y2, x2 - 1, y2),
            fill="#00ff00",
            width=mark_width,
        )
    if bottom_left:
        draw.line(
            (x1, y2 - length - 1, x1, y2 - 1),
            fill="#00ff00",
            width=mark_width,
        )
        draw.line(
            (x1 + 1, y2, x1 + length + 1, y2),
            fill="#00ff00",
            width=mark_width,
        )


def draw_card(
    page,
    card,
    x,
    y,
    card_w_px,
    card_h_px,
    settings,
    dpi,
    trim_sides=(True, True, True, True),
    image_cache=None,
    is_preview=False,
    card_content=None,
    corner_marks=(False, False, False, False),
):
    bleed_px = round(float(settings["bleed"]) * dpi / MM_PER_INCH)
    full_w = card_w_px + 2 * bleed_px
    full_h = card_h_px + 2 * bleed_px
    if card_content is None:
        card_content = load_card_image(
            card,
            settings,
            (card_w_px, card_h_px),
            image_cache,
            is_preview,
        )
    content = extend_image_edges(card_content, bleed_px)

    if settings["rounded"]:
        radius = round(float(settings["round_radius"]) * dpi / MM_PER_INCH)
        mask = Image.new("L", (full_w, full_h), 0)
        ImageDraw.Draw(mask).rounded_rectangle(
            (0, 0, full_w - 1, full_h - 1),
            radius=max(1, radius + bleed_px),
            fill=255,
        )
        page.paste(content, (x - bleed_px, y - bleed_px), mask)
    else:
        page.paste(content, (x - bleed_px, y - bleed_px))

    if settings["cut_lines"] or settings.get("partial_cut_marks", False):
        draw = ImageDraw.Draw(page)
        mark_width = _cut_mark_width(settings, dpi, is_preview)
        offset = max(1, (mark_width + 1) // 2)
        x1, y1 = x - offset, y - offset
        x2, y2 = x + card_w_px + offset, y + card_h_px + offset
        if settings["cut_lines"]:
            top, right, bottom, left = trim_sides
            if top:
                for px in (x1, x2):
                    draw.line((px, 0, px, y1), fill="black", width=mark_width)
            if right:
                for py in (y1, y2):
                    draw.line((x2, py, page.width - 1, py), fill="black", width=mark_width)
            if bottom:
                for px in (x1, x2):
                    draw.line((px, y2, px, page.height - 1), fill="black", width=mark_width)
            if left:
                for py in (y1, y2):
                    draw.line((0, py, x1, py), fill="black", width=mark_width)
        if settings.get("partial_cut_marks", False):
            _draw_partial_corner_marks(
                draw,
                (x1, y1, x2, y2),
                corner_marks,
                mark_width,
                dpi,
            )


def _preload_preview_images(page_items, settings, size_px, image_cache):
    images = {}
    failures = {}
    pending = {}
    for index, (card, _copy_number) in enumerate(page_items):
        try:
            cache_key = _card_image_cache_key(card, settings, size_px, True)
        except OSError as error:
            failures[index] = error
            continue
        if image_cache is not None and cache_key in image_cache:
            image_cache.move_to_end(cache_key)
            images[index] = image_cache[cache_key]
        else:
            pending.setdefault(cache_key, []).append((index, card))

    if not pending:
        return images, failures

    with ThreadPoolExecutor(max_workers=min(8, len(pending))) as executor:
        futures = {
            executor.submit(load_card_image, cards[0][1], settings, size_px, None, True): (
                cache_key,
                cards,
            )
            for cache_key, cards in pending.items()
        }
        for future in as_completed(futures):
            cache_key, cards = futures[future]
            try:
                image = future.result()
            except OSError as error:
                for index, _card in cards:
                    failures[index] = error
            else:
                for index, _card in cards:
                    images[index] = image
                if image_cache is not None:
                    image_cache[cache_key] = image
                    image_cache.move_to_end(cache_key)
                    while len(image_cache) > 48:
                        image_cache.popitem(last=False)
    return images, failures


def render_page(settings, layout, page_items, dpi=96, is_preview=False, image_cache=None):
    page_w = round(layout["page_width"] * dpi / MM_PER_INCH)
    page_h = round(layout["page_height"] * dpi / MM_PER_INCH)
    page = Image.new("RGB", (page_w, page_h), "white")
    card_w = round(float(settings["card_width"]) * dpi / MM_PER_INCH)
    card_h = round(float(settings["card_height"]) * dpi / MM_PER_INCH)
    bleed_px = round(layout["bleed"] * dpi / MM_PER_INCH)
    page_index = layout.get("_page_index", 0)
    item_slots = [
        card_slot(
            settings,
            page_index * layout["capacity"] + index,
            index,
            layout["capacity"],
        )
        for index in range(len(page_items))
    ]
    if len(set(item_slots)) != len(item_slots):
        raise ValueError("Multiple cards cannot occupy the same sheet slot.")
    occupied_cells = {
        divmod(slot, layout["columns"])
        for slot in item_slots
    }
    row_count = max((row for row, _column in occupied_cells), default=-1) + 1
    preview_images = {}
    preview_failures = {}
    if is_preview:
        preview_images, preview_failures = _preload_preview_images(
            page_items,
            settings,
            (card_w, card_h),
            image_cache,
        )
    partial_marks = []
    for index, (card, _copy_number) in enumerate(page_items):
        row, column = divmod(item_slots[index], layout["columns"])
        x = round(layout["column_positions"][column] * dpi / MM_PER_INCH) + bleed_px
        y = round(layout["row_positions"][row] * dpi / MM_PER_INCH) + bleed_px
        trim_sides = (
            (row - 1, column) not in occupied_cells,
            (row, column + 1) not in occupied_cells,
            (row + 1, column) not in occupied_cells,
            (row, column - 1) not in occupied_cells,
        )
        corner_marks = (
            trim_sides[0] and trim_sides[3],
            trim_sides[0] and trim_sides[1],
            trim_sides[2] and trim_sides[1],
            trim_sides[2] and trim_sides[3],
        )
        if (
            settings.get("partial_cut_marks", False)
            or settings.get("all_card_cut_marks", False)
        ):
            mark_width = _cut_mark_width(settings, dpi, is_preview)
            offset = max(1, (mark_width + 1) // 2)
            if settings.get("all_card_cut_marks", False):
                corner_marks = (True, True, True, True)
            partial_marks.append(
                (
                    (x - offset, y - offset, x + card_w + offset, y + card_h + offset),
                    corner_marks,
                    mark_width,
                )
            )
        try:
            if index in preview_failures:
                raise preview_failures[index]
            draw_card(
                page,
                card,
                x,
                y,
                card_w,
                card_h,
                settings,
                dpi,
                trim_sides,
                image_cache,
                is_preview,
                preview_images.get(index),
                (False, False, False, False),
            )
        except OSError:
            if not is_preview:
                raise
            draw = ImageDraw.Draw(page)
            draw.rectangle((x, y, x + card_w, y + card_h), fill="#ffe5e5", outline="#cc2222", width=2)
            draw.text((x + card_w // 2, y + card_h // 2), "IMAGE MISSING", fill="#aa0000", font=font_at_size(max(8, dpi // 20)), anchor="mm")
    if settings["cut_lines"] and row_count:
        mark_width = _cut_mark_width(settings, dpi, is_preview)
        offset = max(1, (mark_width + 1) // 2)
        last_row = row_count - 1
        start_y = round(layout["row_positions"][last_row] * dpi / MM_PER_INCH) + bleed_px - offset
        draw = ImageDraw.Draw(page)
        for column, column_position in enumerate(layout["column_positions"]):
            if (last_row, column) in occupied_cells:
                continue
            x = round(column_position * dpi / MM_PER_INCH) + bleed_px
            x2 = x + card_w + offset
            draw.line((x2, start_y, x2, page.height - 1), fill="black", width=mark_width)
    if partial_marks:
        draw = ImageDraw.Draw(page)
        for bounds, corner_marks, mark_width in partial_marks:
            _draw_partial_corner_marks(
                draw,
                bounds,
                corner_marks,
                mark_width,
                dpi,
            )
    if settings.get("debug_mode", False) and not is_preview:
        draw_debug_dimensions(page, settings, layout, len(page_items), dpi, font_at_size)
    return page

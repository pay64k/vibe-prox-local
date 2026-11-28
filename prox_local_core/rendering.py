import math
import os
from concurrent.futures import ThreadPoolExecutor, as_completed

from PIL import Image, ImageDraw, ImageFont, ImageOps

from .config import MM_PER_INCH, Card


def _card_image_cache_key(card, settings, size_px, is_preview):
    stat = os.stat(card.path)
    return (
        os.path.normcase(os.path.abspath(card.path)),
        stat.st_mtime_ns,
        stat.st_size,
        tuple(card.crop) if card.crop else None,
        card.rotation,
        settings["fit_mode"],
        size_px,
        is_preview,
    )


def load_card_image(card, settings, size_px, image_cache=None, is_preview=False):
    cache_key = _card_image_cache_key(card, settings, size_px, is_preview)
    if image_cache is not None and cache_key in image_cache:
        image_cache.move_to_end(cache_key)
        return image_cache[cache_key]

    with Image.open(card.path) as source:
        if is_preview:
            orientation = source.getexif().get(274)
            oriented_width, oriented_height = source.size
            transposed = orientation in (5, 6, 7, 8)
            if transposed:
                oriented_width, oriented_height = oriented_height, oriented_width
            left, top, right, bottom = card.crop or (0, 0, 1, 1)
            crop_width = oriented_width * (right - left)
            crop_height = oriented_height * (bottom - top)
            target_width, target_height = size_px
            if card.rotation in (90, 270):
                target_width, target_height = target_height, target_width
            scale = 2 * max(target_width / crop_width, target_height / crop_height)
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
    if card.crop:
        left, top, right, bottom = card.crop
        image = image.crop(
            (
                round(left * image.width),
                round(top * image.height),
                round(right * image.width),
                round(bottom * image.height),
            )
        )
    if card.rotation:
        image = image.rotate(-card.rotation, expand=True)
    if settings["fit_mode"] == "Fit (contain)":
        image.thumbnail(size_px, Image.Resampling.LANCZOS)
        fitted = Image.new("RGB", size_px, "white")
        fitted.paste(image, ((size_px[0] - image.width) // 2, (size_px[1] - image.height) // 2))
        image = fitted
    else:
        image = ImageOps.fit(image, size_px, method=Image.Resampling.LANCZOS, centering=(0.5, 0.5))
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

def draw_card(
    page,
    card,
    x,
    y,
    card_w_px,
    card_h_px,
    settings,
    dpi,
    label=None,
    back_path=None,
    trim_sides=(True, True, True, True),
    image_cache=None,
    is_preview=False,
    card_content=None,
):
    bleed_px = round(float(settings["bleed"]) * dpi / MM_PER_INCH)
    full_w = card_w_px + 2 * bleed_px
    full_h = card_h_px + 2 * bleed_px
    if card_content is None:
        if back_path:
            card_content = load_card_image(
                Card(back_path),
                {"fit_mode": "Fill (crop)"},
                (card_w_px, card_h_px),
                image_cache,
                is_preview,
            )
        else:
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

    if settings["trim_marks"]:
        draw = ImageDraw.Draw(page)
        mark_width = int(settings["trim_mark_width"])
        if is_preview:
            mark_width = max(
                1,
                round(mark_width * dpi / float(settings["dpi"])),
            )
        offset = max(1, (mark_width + 1) // 2)
        x1, y1 = x - offset, y - offset
        x2, y2 = x + card_w_px + offset, y + card_h_px + offset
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

    if label and settings["show_labels"] and not back_path:
        font = font_at_size(max(8, round(2.6 * dpi / MM_PER_INCH)))
        text_y = y + card_h_px + bleed_px + round(0.5 * dpi / MM_PER_INCH)
        draw = ImageDraw.Draw(page)
        draw.text((x + card_w_px // 2, text_y), label, fill="black", font=font, anchor="mt")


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


def render_page(settings, layout, page_items, dpi=96, back_path=None, is_preview=False, image_cache=None):
    page_w = round(layout["page_width"] * dpi / MM_PER_INCH)
    page_h = round(layout["page_height"] * dpi / MM_PER_INCH)
    page = Image.new("RGB", (page_w, page_h), "white")
    card_w = round(float(settings["card_width"]) * dpi / MM_PER_INCH)
    card_h = round(float(settings["card_height"]) * dpi / MM_PER_INCH)
    label_h = round(layout["label_height"] * dpi / MM_PER_INCH)
    bleed_px = round(layout["bleed"] * dpi / MM_PER_INCH)
    row_count = math.ceil(len(page_items) / layout["columns"]) if page_items else 0
    preview_images = {}
    preview_failures = {}
    if is_preview and not back_path:
        preview_images, preview_failures = _preload_preview_images(
            page_items,
            settings,
            (card_w, card_h),
            image_cache,
        )
    for index, (card, copy_number) in enumerate(page_items):
        row, column = divmod(index, layout["columns"])
        x = round(layout["column_positions"][column] * dpi / MM_PER_INCH) + bleed_px
        y = round(layout["row_positions"][row] * dpi / MM_PER_INCH) + bleed_px
        cards_in_row = min(layout["columns"], len(page_items) - row * layout["columns"])
        trim_sides = (
            row == 0,
            column == cards_in_row - 1,
            row == row_count - 1,
            column == 0,
        )
        label = os.path.splitext(os.path.basename(card.path))[0]
        if card.count > 1:
            label += " ({}/{})".format(copy_number, card.count)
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
                label,
                back_path,
                trim_sides,
                image_cache,
                is_preview,
                preview_images.get(index),
            )
        except OSError:
            if not is_preview:
                raise
            draw = ImageDraw.Draw(page)
            draw.rectangle((x, y, x + card_w, y + card_h), fill="#ffe5e5", outline="#cc2222", width=2)
            draw.text((x + card_w // 2, y + card_h // 2), "IMAGE MISSING", fill="#aa0000", font=font_at_size(max(8, dpi // 20)), anchor="mm")
    return page

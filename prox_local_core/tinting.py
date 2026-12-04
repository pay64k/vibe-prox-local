import math
from pathlib import Path

import pymupdf
from PIL import Image, ImageDraw, ImageFont


DEFAULT_PRESET_NAME = "Pokemon TCG tint 1"
DEFAULT_PRESET = {
    "Cyan": 19,
    "Magenta": 29,
    "Yellow": 53,
    "Black": 13,
    "Opacity": 19,
}


def cmyk_to_rgb(cyan, magenta, yellow, black):
    return (
        round(255 * (1 - cyan / 100) * (1 - black / 100)),
        round(255 * (1 - magenta / 100) * (1 - black / 100)),
        round(255 * (1 - yellow / 100) * (1 - black / 100)),
    )


def tint_image(image, cyan, magenta, yellow, black, opacity):
    if opacity == 0:
        return image
    tint = Image.new("RGB", image.size, cmyk_to_rgb(cyan, magenta, yellow, black))
    return Image.blend(image, tint, opacity)


def slider_values_text(cyan, magenta, yellow, black, opacity):
    return (
        f"Cyan: {cyan:g}% | Magenta: {magenta:g}% | Yellow: {yellow:g}% | "
        f"Black: {black:g}% | Opacity: {opacity * 100:g}%"
    )


def _validate_tint_values(cyan, magenta, yellow, black, opacity):
    values = (cyan, magenta, yellow, black)
    if any(
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not math.isfinite(value)
        or not 0 <= value <= 100
        for value in values
    ):
        raise ValueError("CMYK values must be between 0 and 100.")
    if (
        isinstance(opacity, bool)
        or not isinstance(opacity, (int, float))
        or not math.isfinite(opacity)
        or not 0 <= opacity <= 1
    ):
        raise ValueError("Opacity must be between 0 and 1.")


def add_slider_values_footer_to_image(image, cyan, magenta, yellow, black, opacity, dpi):
    if not isinstance(dpi, (int, float)) or not math.isfinite(dpi) or dpi <= 0:
        raise ValueError("Preview DPI must be positive.")
    text = slider_values_text(cyan, magenta, yellow, black, opacity)
    margin_points = 5 * 72 / 25.4
    available_width = max(image.width * 72 / dpi - 2 * margin_points, 1)
    font_size = min(
        8,
        available_width
        * 8
        / pymupdf.get_text_length(text, fontname="helv", fontsize=8),
    )
    font_size_pixels = max(1, round(font_size * dpi / 72))
    font = None
    for candidate in ("arial.ttf", "Arial.ttf", "DejaVuSans.ttf"):
        try:
            font = ImageFont.truetype(candidate, font_size_pixels)
            break
        except OSError:
            pass
    if font is None:
        font = ImageFont.load_default(size=font_size_pixels)

    draw = ImageDraw.Draw(image)
    bounds = draw.textbbox((0, 0), text, font=font)
    text_width = bounds[2] - bounds[0]
    text_height = bounds[3] - bounds[1]
    margin_pixels = round(margin_points * dpi / 72)
    footer_height = max(1, round(font_size * 1.75 * dpi / 72))
    x = (image.width - text_width) // 2 - bounds[0]
    y = image.height - margin_pixels - footer_height + (footer_height - text_height) // 2 - bounds[1]
    draw.text((x, y), text, font=font, fill=(0, 0, 0))
    return image


def tint_preview_image(image, cyan, magenta, yellow, black, opacity, dpi, print_values):
    _validate_tint_values(cyan, magenta, yellow, black, opacity)
    tinted = tint_image(image, cyan, magenta, yellow, black, opacity)
    if tinted is image:
        tinted = image.copy()
    if print_values:
        add_slider_values_footer_to_image(
            tinted, cyan, magenta, yellow, black, opacity, dpi
        )
    return tinted


def tinted_pdf_filename(input_pdf, cyan, magenta, yellow, black, opacity):
    return (
        f"{Path(input_pdf).stem}_C{cyan}_M{magenta}_Y{yellow}_K{black}_"
        f"Opacity{opacity}pct.pdf"
    )


def add_slider_values_footer(page, cyan, magenta, yellow, black, opacity):
    text = slider_values_text(cyan, magenta, yellow, black, opacity)
    margin = 5 * 72 / 25.4
    available_width = max(page.rect.width - 2 * margin, 1)
    font_size = min(
        8,
        available_width
        * 8
        / pymupdf.get_text_length(text, fontname="helv", fontsize=8),
    )
    bottom = page.rect.y1 - margin
    footer_rect = pymupdf.Rect(
        page.rect.x0 + margin,
        bottom - font_size * 1.75,
        page.rect.x1 - margin,
        bottom,
    )
    remaining_space = page.insert_textbox(
        footer_rect,
        text,
        fontname="helv",
        fontsize=font_size,
        color=(0, 0, 0),
        align=pymupdf.TEXT_ALIGN_CENTER,
        overlay=True,
    )
    if remaining_space < 0:
        raise ValueError("The page is too small to print the slider values.")


def apply_tint_to_pdf(
    input_pdf,
    output_pdf,
    cyan=0,
    magenta=0,
    yellow=0,
    black=0,
    opacity=0.25,
    print_values=True,
):
    _validate_tint_values(cyan, magenta, yellow, black, opacity)

    document = pymupdf.open(input_pdf)
    try:
        if opacity > 0:
            tint_rgb = cmyk_to_rgb(cyan, magenta, yellow, black)
            tint_color = tuple(channel / 255 for channel in tint_rgb)
            for page in document:
                page_rect = page.mediabox
                margin = max(page_rect.width, page_rect.height)
                overlay_rect = pymupdf.Rect(
                    page_rect.x0 - margin,
                    page_rect.y0 - margin,
                    page_rect.x1 + margin,
                    page_rect.y1 + margin,
                )
                page.draw_rect(
                    overlay_rect,
                    color=None,
                    fill=tint_color,
                    fill_opacity=opacity,
                    overlay=True,
                )

        if print_values:
            for page in document:
                add_slider_values_footer(
                    page, cyan, magenta, yellow, black, opacity
                )

        document.save(output_pdf, garbage=4, deflate=True)
    finally:
        document.close()

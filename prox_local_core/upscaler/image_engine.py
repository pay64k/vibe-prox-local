"""Traditional and AI-powered fixed-scale image processing."""

from __future__ import annotations

from enum import Enum
from pathlib import Path
from threading import Event
from typing import TYPE_CHECKING

from PIL import Image, ImageFilter, ImageOps
from PIL.PngImagePlugin import PngInfo

if TYPE_CHECKING:
    from .cpu_runtime import AIInferenceSession


SCALE_FACTOR = 4
UPSCALE_ENGINE_METADATA_KEY = "CardSharp Upscaling Engine"
SUPPORTED_SUFFIXES = {".bmp", ".gif", ".jpeg", ".jpg", ".png", ".tif", ".tiff", ".webp"}


class Engine(str, Enum):
    DETAIL = "Detail (Lanczos + sharpening)"
    SMOOTH = "Smooth (Bicubic + sharpening)"
    PIXEL_ART = "Pixel art (Nearest neighbor)"
    AI_GENERAL = "AI (Real-ESRGAN · General)"
    AI_ANIME = "AI (Real-ESRGAN · Anime)"
    AI_ULTRASHARP = "AI (UltraSharp · 4×)"
    AI_SPAN = "AI (SPAN · 4× Nomos Uni)"
    AI_SPAN_HFA2K_2X = "AI (SPAN · 2× HFA2k LUDVAE)"
    CUGAN_CONSERVATIVE_2X = "AI (Real-CUGAN · Conservative · 2×)"
    CUGAN_NO_DENOISE_2X = "AI (Real-CUGAN · No denoise · 2×)"
    CUGAN_CONSERVATIVE_4X = "AI (Real-CUGAN · Conservative · 4×)"
    CUGAN_NO_DENOISE_4X = "AI (Real-CUGAN · No denoise · 4×)"


_RESAMPLING = {
    Engine.DETAIL: Image.Resampling.LANCZOS,
    Engine.SMOOTH: Image.Resampling.BICUBIC,
    Engine.PIXEL_ART: Image.Resampling.NEAREST,
}
TRADITIONAL_ENGINES = tuple(_RESAMPLING)
AI_MODELS = {
    Engine.AI_GENERAL: "realesrgan-x4plus",
    Engine.AI_ANIME: "realesrgan-x4plus-anime",
}
SPANDREL_MODELS = {
    Engine.AI_ULTRASHARP: "ultrasharp-4x",
    Engine.AI_SPAN: "nomosuni-span-4x",
    Engine.AI_SPAN_HFA2K_2X: "hfa2k-ludvae-span-2x",
}
SPANDREL_SCALES = {Engine.AI_SPAN_HFA2K_2X: 2}
REAL_CUGAN_MODELS = {
    Engine.CUGAN_CONSERVATIVE_2X: (2, -1),
    Engine.CUGAN_NO_DENOISE_2X: (2, 0),
    Engine.CUGAN_CONSERVATIVE_4X: (4, -1),
    Engine.CUGAN_NO_DENOISE_4X: (4, 0),
}
REAL_CUGAN_OUTPUT_VARIANTS = {
    Engine.CUGAN_CONSERVATIVE_2X: "real-cugan-conservative",
    Engine.CUGAN_NO_DENOISE_2X: "real-cugan-no-denoise",
    Engine.CUGAN_CONSERVATIVE_4X: "real-cugan-conservative",
    Engine.CUGAN_NO_DENOISE_4X: "real-cugan-no-denoise",
}
SPANDREL_OUTPUT_VARIANTS = {
    Engine.AI_ULTRASHARP: "ultrasharp",
    Engine.AI_SPAN: "nomosuni-span",
    Engine.AI_SPAN_HFA2K_2X: "hfa2k-ludvae-span",
}


def scale_factor_for_engine(engine: Engine) -> int:
    if engine in REAL_CUGAN_MODELS:
        return REAL_CUGAN_MODELS[engine][0]
    return SPANDREL_SCALES.get(engine, SCALE_FACTOR)


def upscale_image(source: Image.Image, engine: Engine) -> Image.Image:
    """Return a four-times-larger copy using the selected traditional filter."""
    if engine not in _RESAMPLING:
        raise ValueError(f"{engine.value} requires an AI inference runtime.")
    oriented = ImageOps.exif_transpose(source)
    width, height = oriented.size
    has_alpha = "A" in oriented.getbands() or "transparency" in oriented.info
    image = oriented.convert("RGBA" if has_alpha else "RGB")

    upscaled = image.resize(
        (width * SCALE_FACTOR, height * SCALE_FACTOR),
        resample=_RESAMPLING[engine],
    )

    if engine is Engine.DETAIL:
        upscaled = upscaled.filter(ImageFilter.UnsharpMask(radius=1.0, percent=120, threshold=2))
    elif engine is Engine.SMOOTH:
        upscaled = upscaled.filter(ImageFilter.UnsharpMask(radius=1.0, percent=75, threshold=3))

    return upscaled


def choose_output_path(output_dir: Path, source_path: Path) -> Path:
    """Choose a PNG output path without overwriting existing files."""
    base = output_dir / f"{source_path.stem}_4x.png"
    if not base.exists():
        return base

    counter = 2
    while True:
        candidate = output_dir / f"{source_path.stem}_4x_{counter}.png"
        if not candidate.exists():
            return candidate
        counter += 1


def upscale_file(
    source_path: Path,
    output_path: Path,
    engine: Engine,
    cancel_event: Event | None = None,
    ai_session: AIInferenceSession | None = None,
) -> tuple[int, int]:
    """Upscale one image and save it as PNG, preserving its profile when present."""
    with Image.open(source_path) as source:
        source.load()
        oriented = ImageOps.exif_transpose(source)
        original_size = oriented.size
        icc_profile = source.info.get("icc_profile")
        dpi = source.info.get("dpi")
        if engine in AI_MODELS:
            if ai_session is None:
                from .cpu_runtime import AIInferenceSession

                with AIInferenceSession(AI_MODELS[engine], cancel_event=cancel_event) as session:
                    result = session.upscale(oriented)
            else:
                result = ai_session.upscale(oriented)
        elif engine in REAL_CUGAN_MODELS:
            from .cpu_runtime import upscale_with_real_cugan

            scale_factor, noise_level = REAL_CUGAN_MODELS[engine]
            result = upscale_with_real_cugan(
                oriented,
                scale_factor,
                noise_level,
                cancel_event=cancel_event,
            )
        elif engine in SPANDREL_MODELS:
            from .cpu_runtime import AIInferenceSession

            model_name = SPANDREL_MODELS[engine]
            if ai_session is None:
                with AIInferenceSession(model_name, cancel_event=cancel_event) as session:
                    result = session.upscale(oriented)
            else:
                result = ai_session.upscale(oriented)
        else:
            result = upscale_image(oriented, engine)
        save_options: dict[str, object] = {}
        png_metadata = PngInfo()
        png_metadata.add_text(UPSCALE_ENGINE_METADATA_KEY, engine.value)
        save_options["pnginfo"] = png_metadata
        if icc_profile:
            save_options["icc_profile"] = icc_profile
        if dpi:
            save_options["dpi"] = dpi
        created_output = False
        try:
            output = output_path.open("xb")
            created_output = True
            with output:
                result.save(output, format="PNG", **save_options)
        except Exception:
            if created_output:
                try:
                    output_path.unlink()
                except FileNotFoundError:
                    pass
            raise

    return original_size

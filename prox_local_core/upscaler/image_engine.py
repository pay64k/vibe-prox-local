"""AI-powered fixed-scale image processing."""

from __future__ import annotations

from enum import Enum
from pathlib import Path
from threading import Event
from typing import TYPE_CHECKING

from PIL import Image, ImageOps
from PIL.PngImagePlugin import PngInfo

if TYPE_CHECKING:
    from .cpu_runtime import AIInferenceSession
    from .vulkan_runtime import VulkanInferenceSession


SCALE_FACTOR = 4
UPSCALE_ENGINE_METADATA_KEY = "CardSharp Upscaling Engine"
SUPPORTED_SUFFIXES = {".bmp", ".gif", ".jpeg", ".jpg", ".png", ".tif", ".tiff", ".webp"}


class Engine(str, Enum):
    AI_GENERAL = "AI (Real-ESRGAN · General)"
    AI_ANIME = "AI (Real-ESRGAN · Anime)"
    AI_ULTRASHARP = "AI (UltraSharp · 4×)"
    AI_SPAN = "AI (SPAN · 4× Nomos Uni)"
    AI_SPAN_HFA2K_2X = "AI (SPAN · 2× HFA2k LUDVAE)"
    AI_VULKAN_GENERAL = "AI (Vulkan · RealESRGAN General v3)"
    AI_VULKAN_ANIME = "AI (Vulkan · AnimeVideo v3 · 4×)"
    AI_VULKAN_NOMOS = "AI (Vulkan · Nomos8kSC · 4×)"
    AI_VULKAN_HFA2K = "AI (Vulkan · HFA2k · 4×)"

    @property
    def display_name(self) -> str:
        return self.value.removeprefix("AI (").removesuffix(")")


DEFAULT_UPSCALE_ENGINE = Engine.AI_SPAN

AI_MODELS = {
    Engine.AI_GENERAL: "realesrgan-x4plus",
    Engine.AI_ANIME: "realesrgan-x4plus-anime",
}
AI_OUTPUT_VARIANTS = {
    Engine.AI_GENERAL: "realesrgan-general",
    Engine.AI_ANIME: "realesrgan-anime",
}
SPANDREL_MODELS = {
    Engine.AI_ULTRASHARP: "ultrasharp-4x",
    Engine.AI_SPAN: "nomosuni-span-4x",
    Engine.AI_SPAN_HFA2K_2X: "hfa2k-ludvae-span-2x",
}
SPANDREL_SCALES = {Engine.AI_SPAN_HFA2K_2X: 2}
SPANDREL_OUTPUT_VARIANTS = {
    Engine.AI_ULTRASHARP: "ultrasharp",
    Engine.AI_SPAN: "nomosuni-span",
    Engine.AI_SPAN_HFA2K_2X: "hfa2k-ludvae-span",
}
VULKAN_MODELS = {
    Engine.AI_VULKAN_GENERAL: "RealESRGAN_General_x4_v3",
    Engine.AI_VULKAN_ANIME: "realesr-animevideov3-x4",
    Engine.AI_VULKAN_NOMOS: "4xNomos8kSC",
    Engine.AI_VULKAN_HFA2K: "4xHFA2k",
}
VULKAN_OUTPUT_VARIANTS = {
    Engine.AI_VULKAN_GENERAL: "vulkan-realesrgan-general-v3",
    Engine.AI_VULKAN_ANIME: "vulkan-animevideov3",
    Engine.AI_VULKAN_NOMOS: "vulkan-nomos8ksc",
    Engine.AI_VULKAN_HFA2K: "vulkan-hfa2k",
}


def output_variant_for_engine(engine: Engine) -> str | None:
    return (
        AI_OUTPUT_VARIANTS.get(engine)
        or SPANDREL_OUTPUT_VARIANTS.get(engine)
        or VULKAN_OUTPUT_VARIANTS.get(engine)
    )


def scale_factor_for_engine(engine: Engine) -> int:
    return SPANDREL_SCALES.get(engine, SCALE_FACTOR)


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
    ai_session: AIInferenceSession | VulkanInferenceSession | None = None,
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
        elif engine in SPANDREL_MODELS:
            from .cpu_runtime import AIInferenceSession

            model_name = SPANDREL_MODELS[engine]
            if ai_session is None:
                with AIInferenceSession(model_name, cancel_event=cancel_event) as session:
                    result = session.upscale(oriented)
            else:
                result = ai_session.upscale(oriented)
        elif engine in VULKAN_MODELS:
            from .vulkan_runtime import VulkanInferenceSession

            model_name = VULKAN_MODELS[engine]
            if ai_session is None:
                with VulkanInferenceSession(model_name, cancel_event=cancel_event) as session:
                    result = session.upscale(oriented)
            else:
                result = ai_session.upscale(oriented)
        else:
            raise ValueError(f"Unsupported AI upscaling engine: {engine.value}")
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

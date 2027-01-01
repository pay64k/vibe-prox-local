"""Local card-library storage and folder selection persistence."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import shutil

from PIL import Image

from .decklist import DeckCard, normalize_set_code
from .image_engine import DEFAULT_UPSCALE_ENGINE, Engine, UPSCALE_ENGINE_METADATA_KEY
from .limitless_import import fetch_card_image


def _library_config_path() -> Path:
    local_app_data = os.environ.get("LOCALAPPDATA")
    root = Path(local_app_data) if local_app_data else Path.home()
    return root / "ProxLocal" / "library.json"


LIBRARY_CONFIG = _library_config_path()
LIBRARY_CATEGORIES = ("Limitless", "Other")
UPSCALED_OUTPUTS = (
    (4, None),
    (4, "realesrgan-general"),
    (4, "realesrgan-anime"),
    (4, "ultrasharp"),
    (4, "nomosuni-span"),
    (2, "hfa2k-ludvae-span"),
    (4, "vulkan-realesrgan-general-v3"),
    (4, "vulkan-animevideov3"),
    (4, "vulkan-nomos8ksc"),
    (4, "vulkan-hfa2k"),
    (2, None),
)


class UnsupportedUpscaleEngineError(OSError):
    def __init__(self, value: object) -> None:
        self.value = value
        super().__init__(f"The saved upscale engine {value!r} is no longer supported.")


class CardLibrary:
    def __init__(self, root: Path) -> None:
        self.root = root.expanduser().resolve()

    def initialize(self) -> None:
        for category in LIBRARY_CATEGORIES:
            (self.root / category / "originals").mkdir(parents=True, exist_ok=True)
            (self.root / category / "upscaled").mkdir(parents=True, exist_ok=True)

    def add_manual_images(self, paths: tuple[Path, ...] | list[Path]) -> tuple[Path, ...]:
        originals = self.root / "Other" / "originals"
        originals.mkdir(parents=True, exist_ok=True)
        known_paths = {
            _file_hash(path): path
            for path in originals.iterdir()
            if path.is_file() and path.suffix.lower() in _IMAGE_SUFFIXES
        }
        added: list[Path] = []
        for source in paths:
            source = source.expanduser()
            if not source.is_file() or source.suffix.lower() not in _IMAGE_SUFFIXES:
                continue
            digest = _file_hash(source)
            if digest in known_paths:
                added.append(known_paths[digest])
                continue
            destination = _unique_path(originals, source.name)
            shutil.copy2(source, destination)
            known_paths[digest] = destination
            added.append(destination)
        return tuple(added)

    def add_limitless_card(self, card: DeckCard) -> Path:
        originals = self.root / "Limitless" / "originals"
        originals.mkdir(parents=True, exist_ok=True)
        number = card.number.zfill(3)
        set_code = normalize_set_code(card.set_code)
        pattern = re.compile(
            rf"_{re.escape(set_code)}_{re.escape(number)}"
            rf"(?:_x\d+)?(?:_\d+)?\.png$",
            re.IGNORECASE,
        )
        for path in originals.iterdir():
            if path.is_file() and pattern.search(path.name) and _is_valid_image(path):
                return path
        return fetch_card_image(card, originals)

    def category_for_source(self, source: Path) -> str:
        resolved_source = source.resolve()
        for category in LIBRARY_CATEGORIES:
            originals = (self.root / category / "originals").resolve()
            if resolved_source.parent == originals:
                return category
        raise ValueError(f"Image is not an original in this card library: {source}")

    def output_directory_for(self, source: Path) -> Path:
        category = self.category_for_source(source)
        return self.root / category / "upscaled"

    def output_path_for(
        self,
        source: Path,
        scale_factor: int = 4,
        variant: str | None = None,
    ) -> Path:
        if scale_factor not in (2, 4):
            raise ValueError(f"Unsupported upscale scale: {scale_factor}x")
        suffix = f"_{scale_factor}x"
        if variant:
            suffix += f"_{variant}"
        return self.output_directory_for(source) / f"{source.stem}{suffix}.png"

    def _upscaled_output_paths(self, source: Path) -> tuple[tuple[int, Path], ...]:
        directory = self.output_directory_for(source)
        paths = []
        for scale_factor, variant in UPSCALED_OUTPUTS:
            suffix = f"_{scale_factor}x"
            if variant:
                suffix += f"_{variant}"
            paths.append((scale_factor, directory / f"{source.stem}{suffix}.png"))
        return tuple(paths)

    def upscaled_paths_for(self, source: Path) -> tuple[Path, ...]:
        return tuple(
            output
            for _scale_factor, output in self._upscaled_output_paths(source)
            if output.is_file()
        )

    def existing_upscaled_path_for(self, source: Path) -> Path | None:
        candidates = self._upscaled_output_paths(source)
        for scale_factor in (4, 2):
            outputs = []
            for output_scale, output in candidates:
                if output_scale == scale_factor and output.is_file():
                    outputs.append(output)
            if outputs:
                return max(outputs, key=lambda output: output.stat().st_mtime_ns)
        return None

    def contains_upscaled(
        self,
        source: Path,
        scale_factor: int | None = None,
        variant: str | None = None,
    ) -> bool:
        if scale_factor is not None:
            return self.output_path_for(source, scale_factor, variant).is_file()
        return bool(self.upscaled_paths_for(source))

    def remove_upscaled(self, source: Path) -> bool:
        removed = False
        for _scale_factor, output in self._upscaled_output_paths(source):
            if output.exists() or output.is_symlink():
                output.unlink()
                removed = True
        return removed

    def remove_image(self, source: Path) -> None:
        self.category_for_source(source)
        self.remove_upscaled(source)
        source.unlink()

    def upscale_mode(self, source: Path) -> str:
        output = self.existing_upscaled_path_for(source)
        if output is None:
            return "—"
        try:
            with Image.open(output) as image:
                return image.info.get(UPSCALE_ENGINE_METADATA_KEY, "Unknown")
        except OSError:
            return "Unreadable"


_IMAGE_SUFFIXES = {".bmp", ".gif", ".jpeg", ".jpg", ".png", ".tif", ".tiff", ".webp"}


def load_library_root(config_path: Path | None = None) -> Path | None:
    config_path = config_path or _library_config_path()
    if not config_path.is_file():
        return None
    try:
        data = _read_library_config(config_path)
        root = data["library_root"]
    except (OSError, KeyError, TypeError) as error:
        raise OSError(f"Could not read the saved card-library folder: {error}") from error
    if not isinstance(root, str) or not root.strip():
        raise OSError("The saved card-library folder is invalid.")
    return Path(root)


def save_library_root(root: Path, config_path: Path | None = None) -> None:
    config_path = config_path or _library_config_path()
    try:
        data = _read_library_config(config_path)
        data["library_root"] = str(root)
        _write_library_config(data, config_path)
    except OSError as error:
        raise OSError(f"Could not save the card-library folder: {error}") from error


def load_default_upscale_engine(config_path: Path | None = None) -> Engine:
    config_path = config_path or _library_config_path()
    if not config_path.is_file():
        return DEFAULT_UPSCALE_ENGINE
    try:
        value = _read_library_config(config_path).get(
            "default_upscale_engine", DEFAULT_UPSCALE_ENGINE.value
        )
        try:
            return Engine(value)
        except (TypeError, ValueError) as error:
            raise UnsupportedUpscaleEngineError(value) from error
    except UnsupportedUpscaleEngineError:
        raise
    except OSError as error:
        raise OSError(f"Could not read the default upscale engine: {error}") from error


def save_default_upscale_engine(
    engine: Engine | str,
    config_path: Path | None = None,
) -> None:
    config_path = config_path or _library_config_path()
    try:
        value = Engine(engine).value
        data = _read_library_config(config_path)
        data["default_upscale_engine"] = value
        _write_library_config(data, config_path)
    except (OSError, TypeError, ValueError) as error:
        raise OSError(f"Could not save the default upscale engine: {error}") from error


def _read_library_config(config_path: Path) -> dict:
    if not config_path.is_file():
        return {}
    try:
        data = json.loads(config_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as error:
        raise OSError(f"Could not read settings: {error}") from error
    if not isinstance(data, dict):
        raise OSError("The saved settings must be a JSON object.")
    return data


def _write_library_config(data: dict, config_path: Path) -> None:
    config_path.parent.mkdir(parents=True, exist_ok=True)
    temporary = config_path.with_suffix(".tmp")
    temporary.write_text(json.dumps(data, indent=2), encoding="utf-8")
    temporary.replace(config_path)


def _file_hash(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _unique_path(directory: Path, filename: str) -> Path:
    candidate = directory / filename
    stem, suffix = candidate.stem, candidate.suffix
    counter = 2
    while any(
        existing.is_file() and existing.stem.casefold() == candidate.stem.casefold()
        for existing in directory.iterdir()
    ):
        candidate = directory / f"{stem}_{counter}{suffix}"
        counter += 1
    return candidate


def _is_valid_image(path: Path) -> bool:
    try:
        with Image.open(path) as image:
            image.verify()
        return True
    except OSError:
        return False

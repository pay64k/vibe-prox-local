"""Vulkan GPU runtime and model lifecycle for local image upscaling."""

from __future__ import annotations

import hashlib
import os
import subprocess
import tempfile
import threading
import time
import urllib.request
import zipfile
from pathlib import Path
from typing import Callable

from PIL import Image, ImageOps

from .cpu_runtime import (
    AIEngineError,
    AIInstallError,
    OperationCancelled,
    _subprocess_creation_flags,
)


VULKAN_RUNTIME_VERSION = "20251207-174704"
RUNTIME_ARCHIVE_URL = (
    "https://github.com/upscayl/upscayl-ncnn/releases/download/"
    f"{VULKAN_RUNTIME_VERSION}/upscayl-bin-{VULKAN_RUNTIME_VERSION}-windows.zip"
)
RUNTIME_ARCHIVE_SIZE = 2_421_760
RUNTIME_ARCHIVE_SHA256 = "1f0f65c5d2ade866555e2ac467d35952c35a47080a4060fe56a1ab028f67258a"
RUNTIME_ARCHIVE_ROOT = f"upscayl-bin-{VULKAN_RUNTIME_VERSION}-windows"
RUNTIME_FILES = {
    "upscayl-bin.exe": 7_763_968,
    "LICENSE": 34_554,
}

MODEL_REVISION = "4b6d2cfa59c7442af115dfc6e50fd8d7d40b96ef"
MODEL_BASE_URL = (
    "https://raw.githubusercontent.com/upscayl/custom-models/"
    f"{MODEL_REVISION}/models"
)
MODEL_WEIGHTS = {
    "RealESRGAN_General_x4_v3": (
        ("RealESRGAN_General_x4_v3.param", 5_019, "221234ab0dc2641a11038f3682669ded6ba9e6d6"),
        ("RealESRGAN_General_x4_v3.bin", 2_435_272, "e0a8b6ca061931284832a67cdd4112d94a7c98a0"),
    ),
    "realesr-animevideov3-x4": (
        ("realesr-animevideov3-x4.param", 3_077, "5b922cc388374b1152e01fa633bcab80b2448dae"),
        ("realesr-animevideov3-x4.bin", 1_247_368, "20691050e279557160fbef5fa3f45fafeeac5402"),
    ),
    "4xNomos8kSC": (
        ("4xNomos8kSC.param", 108_039, "aafe22d603d714ff07f3b1b24f5f0149c9767911"),
        ("4xNomos8kSC.bin", 33_424_520, "ce5cfda16b37a9808d956b748e52564f6e978fd5"),
    ),
    "4xHFA2k": (
        ("4xHFA2k.param", 108_039, "aafe22d603d714ff07f3b1b24f5f0149c9767911"),
        ("4xHFA2k.bin", 33_424_520, "80d7a5d56afaf06ddb2770c022d44c3677a4d37c"),
    ),
}
TOTAL_DOWNLOAD_BYTES = RUNTIME_ARCHIVE_SIZE + sum(
    item[1] for model_files in MODEL_WEIGHTS.values() for item in model_files
)
MAX_DOWNLOAD_BYTES = 100 * 1024 * 1024
ProgressCallback = Callable[[int], None]


def runtime_directory() -> Path:
    local_app_data = os.environ.get("LOCALAPPDATA")
    root = Path(local_app_data) if local_app_data else Path.home() / "AppData" / "Local"
    return root / "ProxLocal" / "ai" / f"vulkan-upscayl-{VULKAN_RUNTIME_VERSION}"


def _weight_paths(root: Path) -> tuple[Path, ...]:
    return tuple(
        root / "models" / filename
        for model_files in MODEL_WEIGHTS.values()
        for filename, _size, _digest in model_files
    )


def is_runtime_installed(directory: Path | None = None) -> bool:
    root = directory or runtime_directory()
    marker = root / "runtime.ready"
    try:
        marker_text = marker.read_text(encoding="ascii")
    except (OSError, UnicodeError):
        return False
    return (
        f"version={VULKAN_RUNTIME_VERSION}" in marker_text
        and (root / "upscayl-bin.exe").is_file()
        and (root / "LICENSE").is_file()
        and all(path.is_file() for path in _weight_paths(root))
    )


def _github_blob_sha1_header(size: int) -> bytes:
    return f"blob {size}\0".encode("ascii")


def _file_matches(path: Path, expected_size: int, expected_git_sha: str) -> bool:
    if not path.is_file() or path.stat().st_size != expected_size:
        return False
    digest = hashlib.sha1()
    digest.update(_github_blob_sha1_header(expected_size))
    with path.open("rb") as file:
        for chunk in iter(lambda: file.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest() == expected_git_sha


def _download_file(
    url: str,
    output_path: Path,
    expected_size: int,
    expected_digest: str,
    digest_algorithm: str,
    cancel_event: threading.Event | None,
    progress: Callable[[int], None] | None = None,
) -> None:
    digest = hashlib.new(digest_algorithm)
    if digest_algorithm == "sha1":
        digest.update(_github_blob_sha1_header(expected_size))
    downloaded = 0
    temporary_path = output_path.with_suffix(output_path.suffix + ".part")
    request = urllib.request.Request(
        url,
        headers={"User-Agent": "ProxLocal/1.0", "Accept": "application/octet-stream"},
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            with temporary_path.open("wb") as file:
                while True:
                    if cancel_event and cancel_event.is_set():
                        raise OperationCancelled()
                    chunk = response.read(64 * 1024)
                    if not chunk:
                        break
                    downloaded += len(chunk)
                    if downloaded > MAX_DOWNLOAD_BYTES or downloaded > expected_size:
                        raise AIInstallError("The Vulkan AI download exceeded its expected size.")
                    file.write(chunk)
                    digest.update(chunk)
                    if progress:
                        progress(downloaded)
    except OperationCancelled:
        temporary_path.unlink(missing_ok=True)
        raise
    except (AIInstallError, OSError, ValueError) as error:
        temporary_path.unlink(missing_ok=True)
        if isinstance(error, AIInstallError):
            raise
        raise AIInstallError(f"Could not download the Vulkan AI files: {error}") from error

    if downloaded != expected_size or digest.hexdigest() != expected_digest:
        temporary_path.unlink(missing_ok=True)
        raise AIInstallError("A Vulkan AI download failed its size or integrity verification.")
    temporary_path.replace(output_path)


def _extract_runtime(archive_path: Path, target: Path) -> None:
    expected_entries = {
        f"{RUNTIME_ARCHIVE_ROOT}/{name}": (name, expected_size)
        for name, expected_size in RUNTIME_FILES.items()
    }
    found: set[str] = set()
    try:
        with zipfile.ZipFile(archive_path) as archive:
            for entry in archive.infolist():
                expected = expected_entries.get(entry.filename)
                if expected is None:
                    continue
                name, expected_size = expected
                if entry.file_size != expected_size:
                    raise AIInstallError(f"The Vulkan runtime package has an invalid {name} file.")
                destination = target / name
                temporary_path = destination.with_suffix(destination.suffix + ".part")
                with archive.open(entry) as source, temporary_path.open("wb") as output:
                    while True:
                        chunk = source.read(64 * 1024)
                        if not chunk:
                            break
                        output.write(chunk)
                temporary_path.replace(destination)
                found.add(name)
    except (OSError, zipfile.BadZipFile) as error:
        raise AIInstallError(f"Could not extract the Vulkan runtime: {error}") from error

    if found != set(RUNTIME_FILES):
        raise AIInstallError("The Vulkan runtime package is missing required files.")


def install_runtime(
    progress: ProgressCallback | None = None,
    cancel_event: threading.Event | None = None,
    directory: Path | None = None,
) -> Path:
    """Download the Vulkan executable and four pinned model packs."""
    target = directory or runtime_directory()
    if is_runtime_installed(target):
        return target

    try:
        target.mkdir(parents=True, exist_ok=True)
        model_directory = target / "models"
        model_directory.mkdir(parents=True, exist_ok=True)
    except OSError as error:
        raise AIInstallError(f"Could not prepare the Vulkan AI installation: {error}") from error

    completed_bytes = 0

    def report_progress(current_bytes: int = 0) -> None:
        if progress:
            progress(min(99, (completed_bytes + current_bytes) * 100 // TOTAL_DOWNLOAD_BYTES))

    if cancel_event and cancel_event.is_set():
        raise OperationCancelled()

    archive_path = target / "vulkan-runtime.zip"
    try:
        _download_file(
            RUNTIME_ARCHIVE_URL,
            archive_path,
            RUNTIME_ARCHIVE_SIZE,
            RUNTIME_ARCHIVE_SHA256,
            "sha256",
            cancel_event,
            report_progress,
        )
        _extract_runtime(archive_path, target)
    except (AIInstallError, OSError) as error:
        raise AIInstallError(f"Could not install the Vulkan runtime: {error}") from error
    finally:
        archive_path.unlink(missing_ok=True)
    completed_bytes += RUNTIME_ARCHIVE_SIZE
    report_progress()

    for model_name, model_files in MODEL_WEIGHTS.items():
        for filename, expected_size, expected_git_sha in model_files:
            if cancel_event and cancel_event.is_set():
                raise OperationCancelled()
            path = model_directory / filename
            if _file_matches(path, expected_size, expected_git_sha):
                completed_bytes += expected_size
                report_progress()
                continue
            try:
                _download_file(
                    f"{MODEL_BASE_URL}/{filename}",
                    path,
                    expected_size,
                    expected_git_sha,
                    "sha1",
                    cancel_event,
                    report_progress,
                )
            except OperationCancelled:
                raise
            except (AIInstallError, OSError) as error:
                raise AIInstallError(
                    f"Could not install the {model_name} Vulkan model: {error}"
                ) from error
            completed_bytes += expected_size
            report_progress()

    if cancel_event and cancel_event.is_set():
        raise OperationCancelled()
    try:
        (target / "runtime.ready").write_text(
            f"backend=vulkan\nversion={VULKAN_RUNTIME_VERSION}\n",
            encoding="ascii",
        )
    except OSError as error:
        raise AIInstallError(f"Could not mark the Vulkan runtime as installed: {error}") from error
    if progress:
        progress(100)
    return target


class VulkanInferenceSession:
    """Run one image at a time through the local ncnn Vulkan executable."""

    def __init__(
        self,
        model_name: str,
        cancel_event: threading.Event | None = None,
        directory: Path | None = None,
    ) -> None:
        if model_name not in MODEL_WEIGHTS:
            raise AIEngineError(f"Unsupported Vulkan AI model: {model_name}")
        self.root = directory or runtime_directory()
        if not is_runtime_installed(self.root):
            raise AIEngineError(
                "The Vulkan GPU runtime and models are not installed. "
                "Use “Install Vulkan GPU AI” in settings."
            )
        self.model_name = model_name
        self.cancel_event = cancel_event
        self.scale_factor = 4
        try:
            self._temporary_directory = tempfile.TemporaryDirectory(
                prefix="prox-local-vulkan-"
            )
        except OSError as error:
            raise AIEngineError(f"Could not prepare Vulkan inference files: {error}") from error
        temp_dir = Path(self._temporary_directory.name)
        self.input_path = temp_dir / "input.png"
        self.output_path = temp_dir / "output.png"
        self._log_path = temp_dir / "upscaler.log"

    def upscale(self, source: Image.Image) -> Image.Image:
        if self.cancel_event and self.cancel_event.is_set():
            raise OperationCancelled()

        oriented = ImageOps.exif_transpose(source)
        original_size = oriented.size
        expected_size = (
            original_size[0] * self.scale_factor,
            original_size[1] * self.scale_factor,
        )
        has_alpha = "A" in oriented.getbands() or "transparency" in oriented.info
        rgba = oriented.convert("RGBA") if has_alpha else None
        icc_profile = source.info.get("icc_profile")
        save_options = {"icc_profile": icc_profile} if icc_profile else {}
        oriented.convert("RGB").save(self.input_path, format="PNG", **save_options)
        self.output_path.unlink(missing_ok=True)
        command = [
            str(self.root / "upscayl-bin.exe"),
            "-i",
            str(self.input_path),
            "-o",
            str(self.output_path),
            "-m",
            str(self.root / "models"),
            "-n",
            self.model_name,
            "-z",
            str(self.scale_factor),
            "-t",
            "0",
        ]
        try:
            with self._log_path.open("wb") as log_file:
                process = subprocess.Popen(
                    command,
                    cwd=self.root,
                    stdout=log_file,
                    stderr=subprocess.STDOUT,
                    shell=False,
                    creationflags=_subprocess_creation_flags(),
                )
                deadline = time.monotonic() + 3600
                while process.poll() is None:
                    if self.cancel_event and self.cancel_event.is_set():
                        process.terminate()
                        try:
                            process.wait(timeout=5)
                        except subprocess.TimeoutExpired:
                            process.kill()
                            process.wait()
                        self.output_path.unlink(missing_ok=True)
                        raise OperationCancelled()
                    if time.monotonic() >= deadline:
                        process.kill()
                        process.wait()
                        raise AIEngineError("Vulkan GPU inference timed out.")
                    time.sleep(0.1)
        except OperationCancelled:
            raise
        except (AIEngineError, OSError) as error:
            if isinstance(error, AIEngineError):
                raise
            raise AIEngineError(f"Could not start Vulkan GPU inference: {error}") from error

        if process.returncode:
            details = self._log_path.read_text(encoding="utf-8", errors="replace").strip()
            message = details[-2000:] if details else "The Vulkan process exited unexpectedly."
            raise AIEngineError(
                "Vulkan GPU inference failed. Check that a Vulkan-compatible GPU and "
                f"current driver are available. {message}"
            )
        if not self.output_path.is_file():
            raise AIEngineError("The Vulkan upscaler finished without creating an output image.")
        try:
            with Image.open(self.output_path) as output:
                output.load()
                result = output.convert("RGB")
        except OSError as error:
            raise AIEngineError(f"The Vulkan upscaler returned an unreadable image: {error}") from error
        if result.size != expected_size:
            raise AIEngineError(
                f"The Vulkan upscaler returned {result.width} × {result.height}; "
                f"expected {expected_size[0]} × {expected_size[1]}."
            )
        if rgba is not None:
            result.putalpha(
                rgba.getchannel("A").resize(expected_size, Image.Resampling.LANCZOS)
            )
        if icc_profile:
            result.info["icc_profile"] = icc_profile
        return result

    def close(self) -> None:
        self._temporary_directory.cleanup()

    def __enter__(self) -> VulkanInferenceSession:
        return self

    def __exit__(self, _exc_type: object, _exc: object, _traceback: object) -> None:
        self.close()

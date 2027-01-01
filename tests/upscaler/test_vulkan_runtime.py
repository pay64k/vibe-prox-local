import hashlib
import io
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from prox_local_core.upscaler.cpu_runtime import AIEngineError, AIInstallError
from prox_local_core.upscaler.image_engine import (
    Engine,
    UPSCALE_ENGINE_METADATA_KEY,
    upscale_file,
)
from prox_local_core.upscaler import vulkan_runtime


class FakeVulkanProcess:
    def __init__(self, command, **_kwargs):
        self.command = command
        input_path = Path(command[command.index("-i") + 1])
        output_path = Path(command[command.index("-o") + 1])
        scale = int(command[command.index("-z") + 1])
        with Image.open(input_path) as source:
            source.resize(
                (source.width * scale, source.height * scale),
                Image.Resampling.NEAREST,
            ).save(output_path)
        self.returncode = 0

    def poll(self):
        return self.returncode


class VulkanRuntimeTests(unittest.TestCase):
    def _create_runtime(self, root: Path) -> None:
        (root / "runtime.ready").write_text(
            f"backend=vulkan\nversion={vulkan_runtime.VULKAN_RUNTIME_VERSION}\n",
            encoding="ascii",
        )
        (root / "upscayl-bin.exe").touch()
        (root / "LICENSE").touch()
        for model_files in vulkan_runtime.MODEL_WEIGHTS.values():
            for filename, _size, _digest in model_files:
                path = root / "models" / filename
                path.parent.mkdir(parents=True, exist_ok=True)
                path.touch()

    def test_vulkan_upscale_runs_selected_model_and_preserves_alpha(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self._create_runtime(root)
            source_path = root / "card.png"
            output_path = root / "card_4x_vulkan-hfa2k.png"
            Image.new("RGBA", (3, 2), (80, 120, 200, 96)).save(source_path)

            with patch(
                "prox_local_core.upscaler.vulkan_runtime.runtime_directory",
                return_value=root,
            ), patch(
                "prox_local_core.upscaler.vulkan_runtime.subprocess.Popen",
                side_effect=FakeVulkanProcess,
            ) as popen:
                original_size = upscale_file(
                    source_path,
                    output_path,
                    Engine.AI_VULKAN_HFA2K,
                )

            command = popen.call_args.args[0]
            self.assertEqual(original_size, (3, 2))
            self.assertEqual(command[command.index("-n") + 1], "4xHFA2k")
            self.assertEqual(command[command.index("-z") + 1], "4")
            self.assertEqual(command[-4:], ["-z", "4", "-t", "0"])
            with Image.open(output_path) as result:
                self.assertEqual(result.size, (12, 8))
                self.assertEqual(result.mode, "RGBA")
                self.assertEqual(result.getpixel((0, 0))[3], 96)
                self.assertEqual(
                    result.info[UPSCALE_ENGINE_METADATA_KEY],
                    Engine.AI_VULKAN_HFA2K.value,
                )

    def test_vulkan_upscale_reports_missing_install(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source_path = root / "card.png"
            Image.new("RGB", (3, 2), "white").save(source_path)

            with patch(
                "prox_local_core.upscaler.vulkan_runtime.runtime_directory",
                return_value=root / "missing",
            ):
                with self.assertRaisesRegex(AIEngineError, "Install Vulkan GPU AI"):
                    upscale_file(
                        source_path,
                        root / "output.png",
                        Engine.AI_VULKAN_GENERAL,
                    )

    @staticmethod
    def _git_blob_sha1(content: bytes) -> str:
        digest = hashlib.sha1(f"blob {len(content)}\0".encode("ascii"))
        digest.update(content)
        return digest.hexdigest()

    def test_installer_verifies_and_extracts_runtime_and_model_weights(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "runtime"
            target.mkdir()
            (target / "upscayl-bin.exe").write_bytes(b"stale executable")
            (target / "LICENSE").write_bytes(b"stale license")
            runtime_files = {
                "upscayl-bin.exe": b"exe",
                "LICENSE": b"license",
            }
            archive_buffer = io.BytesIO()
            with zipfile.ZipFile(archive_buffer, "w") as archive:
                for name, content in runtime_files.items():
                    archive.writestr(
                        f"test-runtime/{name}",
                        content,
                    )
            archive_content = archive_buffer.getvalue()
            model_files = {
                "sample.param": b"ncnn param",
                "sample.bin": b"ncnn weights",
            }
            weights = {
                "sample-model": tuple(
                    (name, len(content), self._git_blob_sha1(content))
                    for name, content in model_files.items()
                )
            }
            responses = {
                "https://example.test/runtime.zip": archive_content,
                **{
                    f"https://example.test/models/{name}": content
                    for name, content in model_files.items()
                },
            }
            progress = []

            def open_url(request, timeout):
                self.assertEqual(timeout, 30)
                return io.BytesIO(responses[request.full_url])

            with patch.multiple(
                vulkan_runtime,
                RUNTIME_ARCHIVE_URL="https://example.test/runtime.zip",
                RUNTIME_ARCHIVE_SIZE=len(archive_content),
                RUNTIME_ARCHIVE_SHA256=hashlib.sha256(archive_content).hexdigest(),
                RUNTIME_ARCHIVE_ROOT="test-runtime",
                RUNTIME_FILES={
                    name: len(content) for name, content in runtime_files.items()
                },
                MODEL_BASE_URL="https://example.test/models",
                MODEL_WEIGHTS=weights,
                TOTAL_DOWNLOAD_BYTES=len(archive_content)
                + sum(len(content) for content in model_files.values()),
            ), patch(
                "prox_local_core.upscaler.vulkan_runtime.urllib.request.urlopen",
                side_effect=open_url,
            ):
                destination = vulkan_runtime.install_runtime(
                    progress=progress.append,
                    directory=target,
                )
                self.assertTrue(vulkan_runtime.is_runtime_installed(destination))

            self.assertEqual((destination / "upscayl-bin.exe").read_bytes(), b"exe")
            self.assertEqual(
                (destination / "models" / "sample.bin").read_bytes(),
                model_files["sample.bin"],
            )
            self.assertEqual(progress[-1], 100)

    def test_installer_rejects_a_model_with_the_wrong_git_hash(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "model.bin"
            content = b"unexpected"

            with patch(
                "prox_local_core.upscaler.vulkan_runtime.urllib.request.urlopen",
                return_value=io.BytesIO(content),
            ):
                with self.assertRaisesRegex(AIInstallError, "integrity verification"):
                    vulkan_runtime._download_file(
                        "https://example.test/model.bin",
                        path,
                        len(content),
                        "0" * 40,
                        "sha1",
                        None,
                    )

            self.assertFalse(path.exists())
            self.assertFalse(path.with_suffix(".bin.part").exists())

    def test_downloader_removes_partial_file_when_response_is_oversized(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "model.bin"

            with patch(
                "prox_local_core.upscaler.vulkan_runtime.urllib.request.urlopen",
                return_value=io.BytesIO(b"too large"),
            ):
                with self.assertRaisesRegex(AIInstallError, "exceeded its expected size"):
                    vulkan_runtime._download_file(
                        "https://example.test/model.bin",
                        path,
                        3,
                        "0" * 64,
                        "sha256",
                        None,
                    )

            self.assertFalse(path.exists())
            self.assertFalse(path.with_suffix(".bin.part").exists())


if __name__ == "__main__":
    unittest.main()

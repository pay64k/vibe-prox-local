import json
import os
import queue
import subprocess
import tempfile
import threading
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from prox_local_core.upscaler.cpu_runtime import (
    AIEngineError,
    AIInferenceSession,
    OperationCancelled,
    REAL_CUGAN_FILES,
    SPANDREL_WEIGHTS,
    TORCH_VERSION,
    WEIGHTS,
    _extract_realcugan_bundle,
    runtime_directory,
    upscale_with_real_cugan,
)
from prox_local_core.upscaler.image_engine import (
    Engine,
    REAL_CUGAN_MODELS,
    REAL_CUGAN_OUTPUT_VARIANTS,
    SCALE_FACTOR,
    UPSCALE_ENGINE_METADATA_KEY,
    upscale_file,
)


class FakeStdout:
    def __init__(self) -> None:
        self.lines: queue.Queue[str | None] = queue.Queue()
        self.lines.put('{"ready":true,"device":"CPU"}\n')

    def __iter__(self):
        while True:
            line = self.lines.get()
            if line is None:
                return
            yield line


class FakeStdin:
    def __init__(self, process: "FakeProcess") -> None:
        self.process = process

    def write(self, line: str) -> int:
        request = json.loads(line)
        if request.get("command") == "stop":
            self.process.returncode = 0
            self.process.stdout.lines.put(None)
        else:
            model_name = self.process.command[-3]
            scale = (
                int(self.process.command[-1])
                if model_name in SPANDREL_WEIGHTS
                else SCALE_FACTOR
            )
            with Image.open(request["input"]) as source:
                source.resize(
                    (source.width * scale, source.height * scale),
                    Image.Resampling.NEAREST,
                ).save(request["output"])
            self.process.stdout.lines.put('{"ok":true}\n')
        return len(line)

    @staticmethod
    def flush() -> None:
        return None


class FakeProcess:
    def __init__(self, command: list[str], **_kwargs: object) -> None:
        self.command = command
        self.stdout = FakeStdout()
        self.stdin = FakeStdin(self)
        self.returncode: int | None = None

    def poll(self) -> int | None:
        return self.returncode

    def wait(self, timeout: int | None = None) -> int:
        return self.returncode or 0

    def terminate(self) -> None:
        self.returncode = -1
        self.stdout.lines.put(None)

    def kill(self) -> None:
        self.terminate()


class FakeRealCUGANProcess:
    def __init__(self, command: list[str], **_kwargs: object) -> None:
        self.command = command
        input_path = Path(command[command.index("-i") + 1])
        output_path = Path(command[command.index("-o") + 1])
        scale = int(command[command.index("-s") + 1])
        with Image.open(input_path) as source:
            source.resize(
                (source.width * scale, source.height * scale),
                Image.Resampling.NEAREST,
            ).save(output_path)
        self.returncode = 0

    def poll(self) -> int:
        return self.returncode

    def wait(self, timeout: int | None = None) -> int:
        return self.returncode


class AIUpscaleTests(unittest.TestCase):
    def test_runtime_directory_ignores_legacy_cardsharp_install(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            legacy = root / "CardSharp" / "ai" / f"torch-cpu-{TORCH_VERSION}"
            (legacy / "runtime.ready").parent.mkdir(parents=True)
            (legacy / "runtime.ready").touch()
            legacy_python = legacy / "venv" / "Scripts" / "python.exe"
            legacy_python.parent.mkdir(parents=True)
            legacy_python.touch()

            with patch.dict(os.environ, {"LOCALAPPDATA": str(root)}):
                self.assertEqual(
                    runtime_directory(),
                    root / "ProxLocal" / "ai" / f"torch-cpu-{TORCH_VERSION}",
                )

    def _create_runtime(self, root: Path) -> None:
        (root / "runtime.ready").write_text(
            "backend=cpu\nspandrel=0.4.2\n",
            encoding="ascii",
        )
        python = root / "venv" / "Scripts" / "python.exe"
        python.parent.mkdir(parents=True)
        python.touch()
        for filename, _url, _size, _digest, _blocks in WEIGHTS.values():
            path = root / "models" / filename
            path.parent.mkdir(parents=True, exist_ok=True)
            path.touch()
        for filename, _url, _size, _digest, _scale in SPANDREL_WEIGHTS.values():
            path = root / "models" / filename
            path.parent.mkdir(parents=True, exist_ok=True)
            path.touch()
        (root / "realcugan").mkdir()
        for filename in REAL_CUGAN_FILES:
            path = root / "realcugan" / filename
            path.parent.mkdir(parents=True, exist_ok=True)
            path.touch()

    def test_cpu_session_runs_selected_model_and_preserves_alpha(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self._create_runtime(root)
            source_path = root / "card.png"
            output_path = root / "card_4x.png"
            Image.new("RGBA", (7, 5), (80, 120, 200, 96)).save(source_path)

            with patch("prox_local_core.upscaler.cpu_runtime.subprocess.Popen", side_effect=FakeProcess) as popen:
                with AIInferenceSession(
                    "realesrgan-x4plus",
                    directory=root,
                ) as session:
                    original_size = upscale_file(
                        source_path,
                        output_path,
                        Engine.AI_GENERAL,
                        ai_session=session,
                    )

            self.assertEqual(original_size, (7, 5))
            self.assertEqual(popen.call_count, 1)
            command = popen.call_args.args[0]
            self.assertEqual(command[-3:], ["realesrgan-x4plus", str(root / "models" / "RealESRGAN_x4plus.pth"), "23"])
            self.assertEqual(popen.call_args.kwargs["shell"], False)
            self.assertEqual(
                popen.call_args.kwargs["creationflags"],
                subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
            )
            with Image.open(output_path) as result:
                self.assertEqual(result.size, (28, 20))
                self.assertEqual(result.mode, "RGBA")
                self.assertEqual(result.getpixel((0, 0))[3], 96)

    def test_missing_runtime_reports_installation_requirement(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source_path = root / "card.png"
            Image.new("RGB", (4, 3), "white").save(source_path)

            with patch(
                "prox_local_core.upscaler.cpu_runtime.runtime_directory",
                return_value=root / "missing-runtime",
            ):
                with self.assertRaisesRegex(AIEngineError, "Install CPU AI"):
                    upscale_file(source_path, root / "out.png", Engine.AI_ANIME)

    def test_spandrel_model_runs_through_persistent_worker(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self._create_runtime(root)
            source_path = root / "card.png"
            output_path = root / "card_4x_nomosuni-span.png"
            Image.new("RGBA", (7, 5), (80, 120, 200, 96)).save(source_path)
            with patch(
                "prox_local_core.upscaler.cpu_runtime.subprocess.Popen",
                side_effect=FakeProcess,
            ) as popen, patch(
                "prox_local_core.upscaler.cpu_runtime.runtime_directory",
                return_value=root,
            ):
                original_size = upscale_file(source_path, output_path, Engine.AI_SPAN)

            self.assertEqual(popen.call_count, 1)
            command = popen.call_args.args[0]
            self.assertEqual(
                command[-3:],
                [
                    "nomosuni-span-4x",
                    str(root / "models" / SPANDREL_WEIGHTS["nomosuni-span-4x"][0]),
                    "4",
                ],
            )
            self.assertEqual(original_size, (7, 5))
            with Image.open(output_path) as result:
                self.assertEqual(result.size, (28, 20))
                self.assertEqual(result.getpixel((0, 0))[3], 96)
                self.assertEqual(
                    result.info[UPSCALE_ENGINE_METADATA_KEY],
                    Engine.AI_SPAN.value,
                )

    def test_hfa2k_span_uses_native_two_x_scale(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self._create_runtime(root)
            source_path = root / "anime.png"
            output_path = root / "anime_2x_hfa2k-ludvae-span.png"
            Image.new("RGB", (7, 5), (80, 120, 200)).save(source_path)
            with patch(
                "prox_local_core.upscaler.cpu_runtime.subprocess.Popen",
                side_effect=FakeProcess,
            ) as popen, patch(
                "prox_local_core.upscaler.cpu_runtime.runtime_directory",
                return_value=root,
            ):
                original_size = upscale_file(
                    source_path,
                    output_path,
                    Engine.AI_SPAN_HFA2K_2X,
                )

            command = popen.call_args.args[0]
            self.assertEqual(
                command[-3:],
                [
                    "hfa2k-ludvae-span-2x",
                    str(root / "models" / SPANDREL_WEIGHTS["hfa2k-ludvae-span-2x"][0]),
                    "2",
                ],
            )
            self.assertEqual(original_size, (7, 5))
            with Image.open(output_path) as result:
                self.assertEqual(result.size, (14, 10))
                self.assertEqual(
                    result.info[UPSCALE_ENGINE_METADATA_KEY],
                    Engine.AI_SPAN_HFA2K_2X.value,
                )

    def test_real_cugan_engine_options_use_native_scale_and_weights(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self._create_runtime(root)
            source_path = root / "card.png"
            Image.new("RGBA", (7, 5), (80, 120, 200, 96)).save(source_path)
            commands = []

            def fake_process(command: list[str], **kwargs: object) -> FakeRealCUGANProcess:
                process = FakeRealCUGANProcess(command, **kwargs)
                commands.append(command)
                return process

            with patch(
                "prox_local_core.upscaler.cpu_runtime.subprocess.Popen",
                side_effect=fake_process,
            ), patch(
                "prox_local_core.upscaler.cpu_runtime.runtime_directory",
                return_value=root,
            ):
                for engine, (scale, noise) in REAL_CUGAN_MODELS.items():
                    variant = REAL_CUGAN_OUTPUT_VARIANTS[engine]
                    output_path = root / f"card_{scale}x_{variant}.png"
                    upscale_file(source_path, output_path, engine)
                    with Image.open(output_path) as result:
                        self.assertEqual(result.size, (7 * scale, 5 * scale))
                        self.assertEqual(result.mode, "RGBA")
                        self.assertEqual(result.getpixel((0, 0))[3], 96)
                        self.assertEqual(
                            result.info[UPSCALE_ENGINE_METADATA_KEY],
                            engine.value,
                        )

            self.assertEqual(len(commands), 4)
            for command, (engine, (scale, noise)) in zip(
                commands,
                REAL_CUGAN_MODELS.items(),
                strict=True,
            ):
                with self.subTest(engine=engine):
                    self.assertEqual(command[command.index("-n") + 1], str(noise))
                    self.assertEqual(command[command.index("-s") + 1], str(scale))
                    self.assertEqual(command[command.index("-g") + 1], "-1")

    def test_real_cugan_install_extracts_required_files(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            archive_path = root / "bundle.zip"
            prefix = "realcugan-ncnn-vulkan-20220728-windows"
            with zipfile.ZipFile(archive_path, "w") as archive:
                for filename in REAL_CUGAN_FILES:
                    archive.writestr(f"{prefix}/{filename}", b"verified bundle file")

            _extract_realcugan_bundle(archive_path, root, None)

            for filename in REAL_CUGAN_FILES:
                self.assertEqual(
                    (root / "realcugan" / filename).read_bytes(),
                    b"verified bundle file",
                )

    def test_cancelled_cpu_inference_stops_worker(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self._create_runtime(root)
            cancel_event = threading.Event()

            class BlockingStdin(FakeStdin):
                def write(self, line: str) -> int:
                    request = json.loads(line)
                    if "input" in request:
                        cancel_event.set()
                    return len(line)

            class BlockingProcess(FakeProcess):
                def __init__(self, command: list[str], **kwargs: object) -> None:
                    super().__init__(command, **kwargs)
                    self.stdin = BlockingStdin(self)

            with patch("prox_local_core.upscaler.cpu_runtime.subprocess.Popen", side_effect=BlockingProcess) as popen:
                with self.assertRaises(OperationCancelled):
                    with AIInferenceSession(
                        "realesrgan-x4plus-anime",
                        cancel_event=cancel_event,
                        directory=root,
                    ) as session:
                        session.upscale(Image.new("RGB", (4, 3), "white"))

            self.assertEqual(popen.call_count, 1)


if __name__ == "__main__":
    unittest.main()

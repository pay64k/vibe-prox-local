import tempfile
import unittest
from pathlib import Path

from PIL import Image

from prox_local_core.upscaler.image_engine import (
    Engine,
    SCALE_FACTOR,
    UPSCALE_ENGINE_METADATA_KEY,
    choose_output_path,
    scale_factor_for_engine,
    upscale_file,
)


class FakeAIInferenceSession:
    def upscale(self, source: Image.Image) -> Image.Image:
        return source.resize(
            (source.width * SCALE_FACTOR, source.height * SCALE_FACTOR)
        )


class UpscaleImageTests(unittest.TestCase):
    def test_all_upscale_engine_options_are_ai_models(self) -> None:
        for engine in Engine:
            with self.subTest(engine=engine):
                self.assertTrue(engine.value.startswith("AI ("))

    def test_real_cugan_engines_report_native_scales(self) -> None:
        self.assertEqual(scale_factor_for_engine(Engine.CUGAN_CONSERVATIVE_2X), 2)
        self.assertEqual(scale_factor_for_engine(Engine.CUGAN_NO_DENOISE_2X), 2)
        self.assertEqual(scale_factor_for_engine(Engine.CUGAN_CONSERVATIVE_4X), 4)
        self.assertEqual(scale_factor_for_engine(Engine.CUGAN_NO_DENOISE_4X), 4)
        self.assertEqual(scale_factor_for_engine(Engine.AI_ULTRASHARP), 4)
        self.assertEqual(scale_factor_for_engine(Engine.AI_SPAN), 4)
        self.assertEqual(scale_factor_for_engine(Engine.AI_SPAN_HFA2K_2X), 2)

    def test_file_export_is_png_and_uses_collision_safe_name(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source_path = root / "card.jpg"
            output_dir = root / "output"
            output_dir.mkdir()
            Image.new("RGB", (8, 6), "white").save(source_path)
            first_output = choose_output_path(output_dir, source_path)
            first_output.write_bytes(b"keep existing output")

            second_output = choose_output_path(output_dir, source_path)
            original_size = upscale_file(
                source_path,
                second_output,
                Engine.AI_GENERAL,
                ai_session=FakeAIInferenceSession(),
            )

            self.assertEqual(first_output.name, "card_4x.png")
            self.assertEqual(second_output.name, "card_4x_2.png")
            self.assertEqual(first_output.read_bytes(), b"keep existing output")
            self.assertEqual(original_size, (8, 6))
            with Image.open(second_output) as result:
                self.assertEqual(result.format, "PNG")
                self.assertEqual(result.size, (32, 24))

    def test_file_export_uses_exif_oriented_dimensions(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source_path = root / "rotated.jpg"
            output_path = root / "rotated_4x.png"
            image = Image.new("RGB", (8, 6), "white")
            exif = image.getexif()
            exif[274] = 6
            image.save(source_path, exif=exif)

            original_size = upscale_file(
                source_path,
                output_path,
                Engine.AI_GENERAL,
                ai_session=FakeAIInferenceSession(),
            )

            self.assertEqual(original_size, (6, 8))
            with Image.open(output_path) as result:
                self.assertEqual(result.size, (24, 32))

    def test_file_export_records_upscaling_engine_in_png_metadata(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source_path = root / "card.png"
            output_path = root / "card_4x.png"
            Image.new("RGB", (4, 3), "white").save(source_path)

            upscale_file(
                source_path,
                output_path,
                Engine.AI_GENERAL,
                ai_session=FakeAIInferenceSession(),
            )

            with Image.open(output_path) as result:
                self.assertEqual(
                    result.info[UPSCALE_ENGINE_METADATA_KEY],
                    Engine.AI_GENERAL.value,
                )


if __name__ == "__main__":
    unittest.main()

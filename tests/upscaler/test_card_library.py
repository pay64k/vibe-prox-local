import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from prox_local_core.upscaler.card_library import (
    CardLibrary,
    load_default_upscale_engine,
    load_library_root,
    save_default_upscale_engine,
    save_library_root,
)
from prox_local_core.upscaler.decklist import DeckCard
from prox_local_core.upscaler.image_engine import Engine


def png_bytes() -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (4, 6), "white").save(buffer, format="PNG")
    return buffer.getvalue()


class FakeResponse(io.BytesIO):
    def __enter__(self) -> "FakeResponse":
        return self

    def __exit__(self, *_args: object) -> None:
        self.close()


class CardLibraryTests(unittest.TestCase):
    def test_limitless_card_is_downloaded_once_and_upscaled_path_is_stable(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            library = CardLibrary(Path(directory) / "library")
            library.initialize()
            with patch(
                "prox_local_core.upscaler.limitless_import.urllib.request.urlopen",
                return_value=FakeResponse(png_bytes()),
            ) as urlopen:
                first = library.add_limitless_card(DeckCard(4, "Duskull", "PRE", "35"))
                second = library.add_limitless_card(DeckCard(2, "Duskull", "PRE", "035"))

            self.assertEqual(first, second)
            self.assertEqual(urlopen.call_count, 1)
            output = library.output_path_for(first)
            self.assertEqual(
                output.parent,
                (Path(directory) / "library" / "Limitless" / "upscaled").resolve(),
            )
            self.assertFalse(library.contains_upscaled(first))
            self.assertEqual(library.upscale_mode(first), "—")
            output.write_bytes(png_bytes())
            self.assertTrue(library.contains_upscaled(first))
            self.assertEqual(library.upscale_mode(first), "Unknown")
            self.assertTrue(library.remove_upscaled(first))
            self.assertFalse(library.contains_upscaled(first))
            self.assertEqual(library.upscale_mode(first), "—")
            self.assertFalse(library.remove_upscaled(first))

    def test_manual_images_are_copied_and_identical_files_are_not_repeated(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "input.png"
            source.write_bytes(png_bytes())
            library = CardLibrary(root / "library")
            library.initialize()

            first = library.add_manual_images([source])
            repeated = library.add_manual_images([source])

            self.assertEqual(len(first), 1)
            self.assertEqual(
                first[0].parent,
                (root / "library" / "Other" / "originals").resolve(),
            )
            self.assertEqual(repeated, first)
            self.assertEqual(first[0].read_bytes(), source.read_bytes())

    def test_remove_image_deletes_original_and_upscaled_version(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            library = CardLibrary(root / "library")
            library.initialize()
            source = root / "source.png"
            source.write_bytes(png_bytes())
            original = library.add_manual_images([source])[0]
            output = library.output_path_for(original)
            output.write_bytes(png_bytes())

            library.remove_image(original)

            self.assertFalse(original.exists())
            self.assertFalse(output.exists())

    def test_library_tracks_and_removes_both_upscale_scales(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            library = CardLibrary(Path(directory) / "library")
            library.initialize()
            source = Path(directory) / "source.png"
            source.write_bytes(png_bytes())
            original = library.add_manual_images([source])[0]
            output_2x = library.output_path_for(original, 2, "real-cugan-conservative")
            output_4x = library.output_path_for(original, 4, "real-cugan-conservative")
            output_2x.write_bytes(png_bytes())

            self.assertTrue(library.contains_upscaled(original))
            self.assertTrue(library.contains_upscaled(original, 2, "real-cugan-conservative"))
            self.assertFalse(library.contains_upscaled(original, 4))
            self.assertEqual(library.existing_upscaled_path_for(original), output_2x)

            output_4x.write_bytes(png_bytes())
            self.assertEqual(library.existing_upscaled_path_for(original), output_4x)
            self.assertTrue(library.remove_upscaled(original))
            self.assertFalse(output_2x.exists())
            self.assertFalse(output_4x.exists())
            span_output = library.output_path_for(original, 4, "nomosuni-span")
            span_output.write_bytes(png_bytes())
            self.assertTrue(library.contains_upscaled(original, 4, "nomosuni-span"))
            self.assertEqual(library.existing_upscaled_path_for(original), span_output)
            self.assertTrue(library.remove_upscaled(original))
            anime_span_output = library.output_path_for(original, 2, "hfa2k-ludvae-span")
            anime_span_output.write_bytes(png_bytes())
            self.assertTrue(
                library.contains_upscaled(original, 2, "hfa2k-ludvae-span")
            )
            self.assertEqual(library.existing_upscaled_path_for(original), anime_span_output)
            self.assertTrue(library.remove_upscaled(original))
            self.assertFalse(anime_span_output.exists())

    def test_upscale_lookup_is_variant_specific_and_displays_latest_output(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            library = CardLibrary(Path(directory) / "library")
            library.initialize()
            source = Path(directory) / "source.png"
            source.write_bytes(png_bytes())
            original = library.add_manual_images([source])[0]
            legacy_output = library.output_path_for(original)
            ultrasharp_output = library.output_path_for(original, 4, "ultrasharp")
            ultrasharp_output.write_bytes(png_bytes())

            self.assertFalse(library.contains_upscaled(original, 4))
            self.assertTrue(library.contains_upscaled(original, 4, "ultrasharp"))

            legacy_output.write_bytes(png_bytes())
            timestamp = legacy_output.stat().st_mtime_ns
            os.utime(
                ultrasharp_output,
                ns=(timestamp + 1_000_000_000, timestamp + 1_000_000_000),
            )
            self.assertEqual(library.existing_upscaled_path_for(original), ultrasharp_output)

    def test_remove_image_rejects_files_outside_the_library(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            library = CardLibrary(root / "library")
            library.initialize()
            external = root / "external.png"
            external.write_bytes(png_bytes())

            with self.assertRaises(ValueError):
                library.remove_image(external)

            self.assertTrue(external.exists())

    def test_limitless_import_reuses_previous_quantity_named_file(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            library = CardLibrary(Path(directory) / "library")
            originals = library.root / "Limitless" / "originals"
            originals.mkdir(parents=True)
            legacy = originals / "Duskull_PRE_035_x4.png"
            legacy.write_bytes(png_bytes())

            with patch("prox_local_core.upscaler.limitless_import.urllib.request.urlopen") as urlopen:
                result = library.add_limitless_card(DeckCard(2, "Duskull", "PRE", "35"))

            self.assertEqual(result, legacy)
            urlopen.assert_not_called()

    def test_library_root_is_persisted(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            config = Path(directory) / "settings" / "library.json"
            root = Path(directory) / "Cards"

            self.assertIsNone(load_library_root(config))
            self.assertEqual(load_default_upscale_engine(config), Engine.AI_SPAN)
            save_library_root(root, config)
            self.assertEqual(load_default_upscale_engine(config), Engine.AI_SPAN)
            save_default_upscale_engine(Engine.AI_ULTRASHARP, config)

            self.assertEqual(load_library_root(config), root)
            self.assertEqual(
                load_default_upscale_engine(config), Engine.AI_ULTRASHARP
            )
            save_library_root(root / "Updated", config)
            self.assertEqual(
                load_default_upscale_engine(config), Engine.AI_ULTRASHARP
            )

    def test_library_root_ignores_legacy_cardsharp_config(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            local_app_data = Path(directory)
            legacy_config = local_app_data / "CardSharp" / "library.json"
            legacy_config.parent.mkdir()
            legacy_config.write_text(
                json.dumps({"library_root": str(local_app_data / "Legacy Cards")}),
                encoding="utf-8",
            )

            with patch.dict(os.environ, {"LOCALAPPDATA": str(local_app_data)}):
                self.assertIsNone(load_library_root())

            self.assertTrue(legacy_config.is_file())


if __name__ == "__main__":
    unittest.main()

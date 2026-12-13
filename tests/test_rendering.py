import os
import re
import tempfile
import unittest
from collections import OrderedDict
from unittest.mock import patch

from PIL import Image, ImageChops
from PIL.JpegImagePlugin import JpegImageFile

from prox_local import (
    DEFAULTS,
    Card,
    draw_card,
    layout_for,
    load_card_image,
    render_page,
)


class RenderingTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.card_path = os.path.join(self.temp_dir.name, "card.png")
        Image.new("RGB", (800, 1100), (190, 40, 50)).save(self.card_path)

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_new_project_defaults_and_grid_capacity(self):
        self.assertEqual(DEFAULTS["margin"], 0.0)
        self.assertEqual(DEFAULTS["gap"], 0.0)
        self.assertFalse(DEFAULTS["debug_mode"])
        self.assertEqual(DEFAULTS["column_offsets"], [])
        self.assertEqual(DEFAULTS["row_offsets"], [])
        self.assertEqual(DEFAULTS["bleed"], 1.0)
        self.assertEqual(DEFAULTS["dpi"], 1200)
        self.assertTrue(DEFAULTS["partial_cut_marks"])
        self.assertFalse(DEFAULTS["all_card_cut_marks"])
        layout = layout_for(DEFAULTS, 20)
        self.assertEqual(layout["capacity"], 9)
        self.assertEqual(layout["pages"], 3)

    def test_debug_dimensions_are_export_only(self):
        settings = dict(DEFAULTS, cut_lines=False)
        layout = layout_for(settings, 6)
        cards = [(Card(self.card_path), index + 1) for index in range(6)]
        plain_page = render_page(settings, layout, cards, dpi=96)
        debug_settings = dict(settings, debug_mode=True)
        debug_page = render_page(debug_settings, layout, cards, dpi=96)

        difference = ImageChops.difference(plain_page, debug_page)
        bounds = difference.getbbox()
        self.assertIsNotNone(bounds)
        scale = 96 / 25.4
        self.assertLess(bounds[1], round(layout["row_positions"][0] * scale))
        self.assertLess(bounds[0], round(layout["column_positions"][0] * scale))

        plain_preview = render_page(settings, layout, cards, dpi=96, is_preview=True)
        debug_preview = render_page(debug_settings, layout, cards, dpi=96, is_preview=True)
        self.assertIsNone(ImageChops.difference(plain_preview, debug_preview).getbbox())

    def test_row_and_column_offsets_move_whole_grid_lines(self):
        settings = dict(
            DEFAULTS,
            bleed=0.0,
            column_offsets=[0.0, 2.0, 4.0],
            row_offsets=[0.0, 3.0, 6.0],
        )
        layout = layout_for(settings, 9)

        self.assertEqual(layout["column_positions"], [10.5, 75.5, 140.5])
        self.assertEqual(layout["row_positions"], [16.5, 107.5, 198.5])
        with self.assertRaisesRegex(ValueError, "columns overlap"):
            layout_for(
                dict(settings, column_offsets=[0.0, 2.0, -2.0]),
                9,
            )

    def test_render_page_uses_row_and_column_offsets(self):
        settings = dict(
            DEFAULTS,
            bleed=0.0,
            cut_lines=False,
            column_offsets=[0.0, 2.0, 4.0],
            row_offsets=[0.0, 3.0, 6.0],
        )
        layout = layout_for(settings, 4)
        cards = [(Card(self.card_path), 1)] * 4
        page = render_page(settings, layout, cards, dpi=25.4)

        second_column_x = round(layout["column_positions"][1])
        second_row_y = round(layout["row_positions"][1])
        self.assertEqual(page.getpixel((second_column_x + 20, 30)), (190, 40, 50))
        self.assertEqual(page.getpixel((20, second_row_y + 20)), (190, 40, 50))
        self.assertEqual(page.getpixel((73, 30)), (255, 255, 255))

    def test_card_must_fit_paper_and_margins(self):
        settings = dict(DEFAULTS, margin=120.0)
        with self.assertRaisesRegex(ValueError, "do not fit"):
            layout_for(settings, 1)

    def test_card_images_fill_card_bounds_with_centered_crop(self):
        image = load_card_image(Card(self.card_path), DEFAULTS, (100, 100))
        self.assertEqual(image.size, (100, 100))
        self.assertEqual(image.getpixel((0, 50)), (190, 40, 50))
        self.assertEqual(image.getpixel((50, 50)), (190, 40, 50))
        self.assertEqual(image.getpixel((50, 0)), (190, 40, 50))

    def test_arranger_prefers_upscaled_image_and_falls_back_to_original(self):
        upscaled_path = os.path.join(self.temp_dir.name, "card-upscaled.png")
        Image.new("RGB", (3200, 4400), "blue").save(upscaled_path)
        settings = dict(DEFAULTS, bleed=0.0, cut_lines=False)
        layout = layout_for(settings, 1)
        card = Card(self.card_path, upscaled_path=upscaled_path)

        upscaled_page = render_page(settings, layout, [(card, 1)], dpi=25.4)
        x = round(layout["column_positions"][0] + settings["card_width"] / 2)
        y = round(layout["row_positions"][0] + settings["card_height"] / 2)
        self.assertEqual(upscaled_page.getpixel((x, y)), (0, 0, 255))

        card.upscaled_path = os.path.join(self.temp_dir.name, "missing-upscale.png")
        original_page = render_page(settings, layout, [(card, 1)], dpi=25.4)
        self.assertEqual(original_page.getpixel((x, y)), (190, 40, 50))

    def test_low_resolution_card_images_fill_bounds_without_distorting_aspect_ratio(self):
        small_path = os.path.join(self.temp_dir.name, "small-card.png")
        source = Image.new("RGB", (40, 80), "white")
        source.paste((0, 0, 0), (15, 30, 25, 50))
        source.save(small_path)

        image = load_card_image(Card(small_path), DEFAULTS, (100, 100))

        self.assertEqual(image.size, (100, 100))
        self.assertEqual(image.getpixel((0, 50)), (255, 255, 255))
        self.assertLess(image.getpixel((50, 50))[0], 10)
        dark_pixels = image.getchannel("R").point(lambda pixel: 255 if pixel < 128 else 0)
        left, top, right, bottom = dark_pixels.getbbox()
        self.assertAlmostEqual((right - left) / (bottom - top), 0.5, delta=0.06)

    def test_bleed_preserves_trim_art_and_extends_edge_pixels(self):
        width, height, dpi, x, y = 100, 150, 100, 80, 80
        pattern_path = os.path.join(self.temp_dir.name, "pattern.png")
        pattern = Image.new("RGB", (width, height))
        for px in range(width):
            for py in range(height):
                pattern.putpixel((px, py), (px * 2, py, (px + py) % 256))
        pattern.save(pattern_path)
        card = Card(pattern_path)
        settings = {
            "bleed": 0.0,
            "rounded": False,
            "round_radius": 3.0,
            "cut_lines": False,
        }
        no_bleed = Image.new("RGB", (300, 300), "white")
        draw_card(no_bleed, card, x, y, width, height, settings, dpi)

        settings["bleed"] = 2.0
        with_bleed = Image.new("RGB", (300, 300), "white")
        draw_card(with_bleed, card, x, y, width, height, settings, dpi)
        trim_art = (x, y, x + width, y + height)
        self.assertIsNone(
            ImageChops.difference(no_bleed.crop(trim_art), with_bleed.crop(trim_art)).getbbox()
        )
        self.assertEqual(
            with_bleed.getpixel((x - 1, y + height // 2)),
            with_bleed.getpixel((x, y + height // 2)),
        )
        self.assertEqual(
            with_bleed.getpixel((x + width, y + height // 2)),
            with_bleed.getpixel((x + width - 1, y + height // 2)),
        )

    def test_cut_lines_avoid_interior_card_edges(self):
        settings = dict(DEFAULTS, gap=3.0)
        layout = layout_for(settings, 9)
        cards = [(Card(self.card_path), 1)] * 9
        page = render_page(settings, layout, cards, dpi=72)
        scale = 72 / 25.4
        trim_x = round(
            (
                layout["start_x"]
                + layout["bleed"]
                + settings["card_width"]
                + 2 * layout["bleed"]
                + settings["gap"]
            )
            * scale
        )
        trim_y = round(
            (
                layout["start_y"]
                + layout["bleed"]
                + settings["card_height"]
                + 2 * layout["bleed"]
                + settings["gap"]
            )
            * scale
        )
        card_width = round(settings["card_width"] * scale)
        card_height = round(settings["card_height"] * scale)
        center_region = (trim_x - 8, trim_y - 8, trim_x + card_width + 8, trim_y + card_height + 8)
        self.assertFalse(
            any(
                page.getpixel((x, y)) == (0, 0, 0)
                for x in range(center_region[0], center_region[2])
                for y in range(center_region[1], center_region[3])
            )
        )
        self.assertTrue(
            any(page.getpixel((x, y)) == (0, 0, 0) for x in range(60) for y in range(60))
        )

    def test_outer_cut_lines_extend_to_paper_edges(self):
        page = Image.new("RGB", (300, 300), "white")
        settings = dict(DEFAULTS, bleed=0.0, cut_lines=True)
        draw_card(
            page,
            Card(self.card_path),
            100,
            100,
            50,
            80,
            settings,
            100,
            trim_sides=(True, False, False, False),
        )
        mark_offset = max(1, (settings["cut_line_width"] + 1) // 2)
        top_left_x = 100 - mark_offset
        top_left_y = 100 - mark_offset
        self.assertEqual(page.getpixel((top_left_x, 0)), (0, 0, 0))
        self.assertEqual(page.getpixel((0, top_left_y)), (255, 255, 255))

    def test_outer_cut_lines_do_not_cross_card_artwork(self):
        settings = dict(DEFAULTS, bleed=1.0, cut_lines=True)
        layout = layout_for(settings, 3)
        cards = [(Card(self.card_path), 1)] * 3

        page = render_page(settings, layout, cards, dpi=25.4)
        first_card_x = round(layout["start_x"]) + 1
        top_mark_y = round(layout["start_y"]) + 1 - 1
        artwork_sample = (first_card_x + 31, top_mark_y)

        self.assertEqual(page.getpixel(artwork_sample), (190, 40, 50))
        self.assertEqual(page.getpixel((first_card_x - 1, 0)), (0, 0, 0))

    def test_last_row_cut_lines_continue_to_page_bottom_for_all_columns(self):
        settings = dict(DEFAULTS, bleed=0.0, cut_line_width=1, partial_cut_marks=False)
        layout = layout_for(settings, 4)
        cards = [(Card(self.card_path), 1)] * 4
        page = render_page(settings, layout, cards, dpi=25.4)
        card_height = round(settings["card_height"])
        start_y = round(layout["row_positions"][1]) - 1

        for column, column_position in enumerate(layout["column_positions"]):
            x = round(column_position) + round(settings["card_width"]) + 1
            sample = page.getpixel((x, start_y + card_height // 2))
            if column == 0:
                self.assertEqual(sample, (255, 255, 255))
            else:
                self.assertEqual(sample, (0, 0, 0))
            self.assertEqual(page.getpixel((x, page.height - 1)), (0, 0, 0))

    def test_sparse_card_slots_redraw_cut_marks_to_paper_edge(self):
        settings = dict(
                DEFAULTS,
                bleed=0.0,
                cut_line_width=1,
                partial_cut_marks=False,
                card_positions={"0": 8},
        )
        layout = layout_for(settings, 1)
        card = Card(self.card_path)
        page = render_page(settings, layout, [(card, 1)], dpi=25.4)

        moved_x = round(layout["column_positions"][2] + settings["card_width"] / 2)
        moved_y = round(layout["row_positions"][2] + settings["card_height"] / 2)
        self.assertEqual(page.getpixel((moved_x, moved_y)), (190, 40, 50))

        first_column_cut_x = (
                round(layout["column_positions"][0])
                + round(settings["card_width"])
                + 1
        )
        self.assertEqual(page.getpixel((first_column_cut_x, page.height - 1)), (0, 0, 0))

    def test_last_row_cut_lines_do_not_cross_card_bleed(self):
        settings = dict(
            DEFAULTS,
            bleed=1.5,
            cut_line_width=1,
            dpi=96,
            partial_cut_marks=False,
        )
        layout = layout_for(settings, 9)
        cards = [(Card(self.card_path), 1)] * 9
        page = render_page(settings, layout, cards, dpi=96)
        row = layout["rows"] - 1
        x = (
            round(layout["column_positions"][0] * 96 / 25.4)
            + round(layout["bleed"] * 96 / 25.4)
            + round(settings["card_width"] * 96 / 25.4)
            + 1
        )
        y = (
            round(layout["row_positions"][row] * 96 / 25.4)
            + round(layout["bleed"] * 96 / 25.4)
            + round(settings["card_height"] * 96 / 25.4) // 2
        )

        self.assertEqual(page.getpixel((x, y)), (190, 40, 50))

    def test_partial_corner_cut_marks_only_appear_at_sheet_corners(self):
        settings = dict(
            DEFAULTS,
            bleed=0.0,
            cut_lines=True,
            cut_line_width=1,
            partial_cut_marks=True,
        )
        layout = layout_for(settings, 9)
        cards = [(Card(self.card_path), 1)] * 9

        page = render_page(settings, layout, cards, dpi=25.4)
        first_x = round(layout["column_positions"][0])
        first_y = round(layout["row_positions"][0])
        second_x = round(layout["column_positions"][1])
        first_mark_x = first_x - 1
        first_mark_y = first_y - 1
        last_mark_x = (
            round(layout["column_positions"][2])
            + round(settings["card_width"])
            + 1
        )
        self.assertEqual(page.getpixel((first_mark_x, 0)), (0, 0, 0))
        self.assertEqual(page.getpixel((0, first_mark_y)), (0, 0, 0))
        self.assertEqual(page.getpixel((first_mark_x, first_mark_y)), (0, 0, 0))
        self.assertEqual(page.getpixel((first_mark_x, first_mark_y + 4)), (0, 255, 0))
        self.assertEqual(page.getpixel((first_mark_x, first_mark_y + 7)), (255, 255, 255))
        self.assertEqual(page.getpixel((first_mark_x + 4, first_mark_y)), (0, 255, 0))
        self.assertEqual(page.getpixel((first_mark_x + 7, first_mark_y)), (255, 255, 255))
        self.assertEqual(page.getpixel((last_mark_x, 0)), (0, 0, 0))
        self.assertEqual(page.getpixel((page.width - 1, first_mark_y)), (0, 0, 0))
        self.assertEqual(page.getpixel((second_x - 1, first_y + 3)), (255, 255, 255))
        self.assertEqual(page.getpixel((last_mark_x, first_mark_y + 4)), (0, 255, 0))
        self.assertEqual(page.getpixel((last_mark_x - 4, first_mark_y)), (0, 255, 0))
        bottom_y = round(
            layout["row_positions"][2] + settings["card_height"]
        )
        bottom_mark_y = bottom_y + 1
        self.assertEqual(page.getpixel((first_mark_x, page.height - 1)), (0, 0, 0))
        self.assertEqual(page.getpixel((0, bottom_mark_y)), (0, 0, 0))
        self.assertEqual(page.getpixel((last_mark_x, page.height - 1)), (0, 0, 0))
        self.assertEqual(page.getpixel((page.width - 1, bottom_mark_y)), (0, 0, 0))
        self.assertEqual(page.getpixel((first_mark_x, bottom_mark_y - 4)), (0, 255, 0))
        self.assertEqual(page.getpixel((first_mark_x + 4, bottom_mark_y)), (0, 255, 0))
        self.assertEqual(page.getpixel((last_mark_x, bottom_mark_y - 4)), (0, 255, 0))
        self.assertEqual(page.getpixel((last_mark_x - 4, bottom_mark_y)), (0, 255, 0))

        disabled_page = render_page(
            dict(settings, partial_cut_marks=False),
            layout,
            cards,
            dpi=25.4,
        )
        self.assertEqual(disabled_page.getpixel((first_x, first_y + 4)), (190, 40, 50))

    def test_partial_corner_marks_include_corner_above_incomplete_row(self):
        settings = dict(
            DEFAULTS,
            bleed=0.0,
            cut_lines=False,
            cut_line_width=1,
            partial_cut_marks=True,
        )
        layout = layout_for(settings, 7)
        cards = [(Card(self.card_path), 1)] * 7
        page = render_page(settings, layout, cards, dpi=25.4)

        row, column = 1, 2
        x = (
            round(layout["column_positions"][column])
            + round(settings["card_width"])
            + 1
        )
        y = (
            round(layout["row_positions"][row])
            + round(settings["card_height"])
            + 1
        )

        self.assertEqual(page.getpixel((x - 4, y)), (0, 255, 0))
        self.assertEqual(page.getpixel((x, y - 4)), (0, 255, 0))

    def test_all_card_cut_marks_add_green_marks_to_internal_corners(self):
        settings = dict(
            DEFAULTS,
            bleed=0.0,
            cut_lines=False,
            cut_line_width=1,
            partial_cut_marks=False,
            all_card_cut_marks=True,
        )
        layout = layout_for(settings, 9)
        cards = [(Card(self.card_path), 1)] * 9

        page = render_page(settings, layout, cards, dpi=25.4)
        x = round(layout["column_positions"][1]) - 1
        y = round(layout["row_positions"][0]) - 1

        self.assertEqual(page.getpixel((x, y + 4)), (0, 255, 0))
        self.assertEqual(page.getpixel((x + 4, y)), (0, 255, 0))

        disabled_page = render_page(
            dict(settings, all_card_cut_marks=False),
            layout,
            cards,
            dpi=25.4,
        )
        self.assertEqual(disabled_page.getpixel((x, y + 4)), (255, 255, 255))

    def test_cut_line_width_tracks_card_edge_in_output_pixels(self):
        page = Image.new("RGB", (300, 300), "white")
        settings = dict(
            DEFAULTS,
            bleed=0.0,
            cut_lines=True,
            cut_line_width=3,
        )
        draw_card(
            page,
            Card(self.card_path),
            100,
            100,
            50,
            80,
            settings,
            100,
            trim_sides=(False, False, False, True),
        )

        edge_pixels = [
            y for y in range(90, 106) if page.getpixel((0, y)) == (0, 0, 0)
        ]
        self.assertEqual(len(edge_pixels), 3)
        self.assertEqual(page.getpixel((98, 98)), (0, 0, 0))
        self.assertEqual(page.getpixel((125, 140)), (190, 40, 50))

    def test_preview_has_no_overlay_for_valid_card(self):
        settings = dict(DEFAULTS, dpi=72)
        layout = layout_for(settings, 1)
        card = [(Card(self.card_path), 1)]
        export_page = render_page(settings, layout, card, dpi=72)
        preview_page = render_page(settings, layout, card, dpi=72, is_preview=True)
        self.assertIsNone(ImageChops.difference(export_page, preview_page).getbbox())

    def test_missing_image_has_preview_placeholder_and_export_error(self):
        missing = Card(os.path.join(self.temp_dir.name, "missing.png"))
        settings = dict(DEFAULTS, cut_lines=False)
        layout = layout_for(settings, 1)
        preview = render_page(settings, layout, [(missing, 1)], dpi=72, is_preview=True)
        scale = 72 / 25.4
        x = round((layout["start_x"] + layout["bleed"]) * scale)
        y = round((layout["start_y"] + layout["bleed"]) * scale)
        self.assertEqual(preview.getpixel((x + 20, y + 20)), (255, 229, 229))
        with self.assertRaises(OSError):
            render_page(settings, layout, [(missing, 1)], dpi=72)

    def test_preview_image_cache_reuses_rendered_cards(self):
        settings = dict(DEFAULTS)
        layout = layout_for(settings, 3)
        items = [(Card(self.card_path), 1)] * 3
        cache = OrderedDict()
        first = render_page(settings, layout, items, dpi=96, image_cache=cache)
        self.assertEqual(len(cache), 1)
        second = render_page(settings, layout, items, dpi=96, image_cache=cache)
        self.assertEqual(len(cache), 1)
        self.assertEqual(first.size, second.size)

    def test_preview_downsamples_jpeg_decode_separately_from_export(self):
        jpeg_path = os.path.join(self.temp_dir.name, "large-card.jpg")
        Image.new("RGB", (1600, 2200), (190, 40, 50)).save(jpeg_path)
        card = Card(jpeg_path)
        cache = OrderedDict()
        draft_calls = []
        original_draft = JpegImageFile.draft

        def record_draft(image, mode, size):
            draft_calls.append(size)
            return original_draft(image, mode, size)

        with patch.object(JpegImageFile, "draft", record_draft):
            load_card_image(card, DEFAULTS, (120, 200), cache)
            self.assertEqual(draft_calls, [])
            load_card_image(card, DEFAULTS, (120, 200), cache, is_preview=True)

        self.assertEqual(draft_calls, [(240, 330)])
        self.assertEqual(len(cache), 2)

    def test_multipage_pdf_structure(self):
        settings = dict(DEFAULTS, dpi=72)
        items = [(Card(self.card_path), 1) for _ in range(20)]
        layout = layout_for(settings, len(items))

        def pages():
            for page_index in range(layout["pages"]):
                batch = items[
                    page_index * layout["capacity"] : (page_index + 1) * layout["capacity"]
                ]
                yield render_page(settings, layout, batch, dpi=72)

        page_iterator = pages()
        first_page = next(page_iterator)
        output = os.path.join(self.temp_dir.name, "cards.pdf")
        first_page.save(
            output,
            "PDF",
            resolution=72,
            save_all=True,
            append_images=page_iterator,
        )
        with open(output, "rb") as file:
            data = file.read()
        self.assertTrue(data.startswith(b"%PDF-"))
        self.assertTrue(data.rstrip().endswith(b"%%EOF"))
        self.assertEqual(len(re.findall(rb"/Type\s*/Page\b", data)), layout["pages"])


if __name__ == "__main__":
    unittest.main()

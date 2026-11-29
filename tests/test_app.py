import json
import os
import tempfile
import threading
import time
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from PIL import Image

import prox_local
from prox_local import Card, MAX_CARD_COPIES, ProxLocalApp, layout_for


class DesktopAppTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = prox_local.TkinterDnD.Tk()
        self.root.withdraw()
        self.app = ProxLocalApp(self.root)

    def tearDown(self):
        if self.app._redraw_after_id is not None:
            self.root.after_cancel(self.app._redraw_after_id)
        self.root.destroy()
        self.temp_dir.cleanup()

    def make_card(self, name, color="red"):
        path = os.path.join(self.temp_dir.name, name)
        Image.new("RGB", (500, 700), color).save(path)
        return Card(path)

    def wait_for_export(self, timeout=15):
        deadline = time.monotonic() + timeout
        while self.app.status.get() == "Exporting PDF":
            self.root.update()
            if time.monotonic() >= deadline:
                self.fail("PDF export did not finish in time")
            time.sleep(0.005)
        self.root.update()

    def test_project_save_reopen_and_undo_redo(self):
        card = self.make_card("front.png")
        card.count = 2
        card.crop = (0.1, 0.1, 0.9, 0.9)
        self.app.settings["column_offsets"] = [0.0, 1.0, 2.0]
        self.app.settings["row_offsets"] = [0.0, 1.0, 2.0]
        self.app.cards = [card]
        self.app.refresh_cards()
        project_path = os.path.join(self.temp_dir.name, "deck.proxlocal.json")
        self.app._save_to(project_path)

        with patch("prox_local.filedialog.askopenfilename", return_value=project_path):
            self.app.open_project()
        self.assertEqual(len(self.app.cards), 1)
        self.assertEqual(self.app.cards[0].count, 2)
        self.assertEqual(tuple(self.app.cards[0].crop), card.crop)
        self.assertEqual(self.app.settings["column_offsets"], [0.0, 1.0, 2.0])
        self.assertEqual(self.app.settings["row_offsets"], [0.0, 1.0, 2.0])

        self.app.duplicate_selected()
        self.assertEqual(len(self.app.cards), 2)
        self.app.undo()
        self.assertEqual(len(self.app.cards), 1)
        self.app.redo()
        self.assertEqual(len(self.app.cards), 2)

    def test_right_click_row_menu_has_quick_amounts_and_other_range(self):
        self.app.cards = [self.make_card("first.png"), self.make_card("second.png", "blue")]
        self.app.refresh_cards()
        self.assertTrue(self.app.card_tree.bind("<Button-3>"))
        labels = [
            self.app.card_menu.entrycget(index, "label")
            for index in range(self.app.card_menu.index("end") + 1)
        ]
        self.assertEqual(labels, ["1", "2", "3", "4", "Other"])

        with patch.object(
            self.app.card_tree, "identify_row", return_value="1"
        ), patch.object(self.app.card_menu, "tk_popup"):
            self.app.show_card_context_menu(
                SimpleNamespace(y=10, x_root=20, y_root=20)
            )
        self.assertEqual(self.app.selected_index(), 1)

        self.app.card_menu.invoke(2)
        self.assertEqual(self.app.cards[1].count, 3)

        with patch("prox_local.simpledialog.askinteger", return_value=MAX_CARD_COPIES) as ask:
            self.app.prompt_card_amount()
        self.assertEqual(ask.call_args.kwargs["minvalue"], 5)
        self.assertEqual(ask.call_args.kwargs["maxvalue"], 60)
        self.assertEqual(self.app.cards[1].count, 60)

        self.app.count_var.set("61")
        self.app.set_count()
        self.assertEqual(self.app.cards[1].count, 60)
        self.assertEqual(self.app.count_var.get(), "60")

    def test_clear_all_cards_confirms_and_can_be_undone(self):
        self.app.cards = [self.make_card("first.png"), self.make_card("second.png", "blue")]
        self.app.cards[0].count = 3
        self.app.refresh_cards()

        with patch("prox_local_core.library.messagebox.askyesno", return_value=False) as confirm:
            self.app.clear_all_cards()
        confirm.assert_called_once()
        self.assertEqual(len(self.app.cards), 2)

        with patch("prox_local_core.library.messagebox.askyesno", return_value=True):
            self.app.clear_all_cards()
        self.assertEqual(self.app.cards, [])
        self.assertEqual(self.app.page_index, 0)
        self.assertEqual(self.app.count_var.get(), "1")
        self.assertEqual(self.app.status.get(), "All cards cleared")

        self.app.undo()
        self.assertEqual([card.count for card in self.app.cards], [3, 1])
        self.app.redo()
        self.assertEqual(self.app.cards, [])

    def test_project_controls_and_preview_labels_are_clear(self):
        def all_widgets(widget):
            for child in widget.winfo_children():
                yield child
                yield from all_widgets(child)

        labels = {
            widget.cget("text")
            for widget in all_widgets(self.root)
            if "text" in widget.keys()
        }
        self.assertIn("Open project", labels)
        self.assertIn("Save project", labels)
        self.assertIn("Clear all cards", labels)
        self.assertIn("Print preview", labels)
        self.assertIn("PROX LOCAL v{}".format(prox_local.APP_VERSION), labels)
        self.assertEqual(self.root.title(), "Prox Local v{}".format(prox_local.APP_VERSION))
        self.assertNotIn("LIVE SHEET", labels)
        self.assertNotIn("WORKSPACE / 01", labels)

        card = self.make_card("summary.png")
        card.count = 2
        self.app.cards = [card]
        self.app.refresh_cards()
        self.assertIn("2 cards", self.app.layout_summary.get())

    def test_preview_drag_reorders_cards(self):
        first = self.make_card("first.png")
        second = self.make_card("second.png", "blue")
        self.app.cards = [first, second]
        self.app.refresh_cards()
        self.root.update_idletasks()
        page_x, page_y, width, height, layout, _ = self.app._preview_geometry
        scale_x = width / layout["page_width"]
        scale_y = height / layout["page_height"]
        start = SimpleNamespace(
            x=page_x
            + round(
                (
                    layout["start_x"]
                    + layout["bleed"]
                    + self.app.settings["card_width"] / 2
                )
                * scale_x
            ),
            y=page_y
            + round(
                (
                    layout["start_y"]
                    + layout["bleed"]
                    + self.app.settings["card_height"] / 2
                )
                * scale_y
            ),
        )
        target = SimpleNamespace(
            x=page_x
            + round(
                (
                    layout["start_x"]
                    + self.app.settings["card_width"]
                    + 2 * layout["bleed"]
                    + self.app.settings["gap"]
                    + self.app.settings["card_width"] / 2
                )
                * scale_x
            ),
            y=start.y,
        )
        self.app.drag_start(start)
        self.app.drag_end(target)
        self.assertIs(self.app.cards[0], second)
        self.assertIs(self.app.cards[1], first)

    def test_preview_right_click_opens_amount_menu_for_clicked_card(self):
        first = self.make_card("first.png")
        second = self.make_card("second.png", "blue")
        self.app.cards = [first, second]
        self.app.refresh_cards()
        self.root.update_idletasks()
        page_x, page_y, width, height, layout, _ = self.app._preview_geometry
        scale_x = width / layout["page_width"]
        scale_y = height / layout["page_height"]
        second_card_x = (
            layout["start_x"]
            + self.app.settings["card_width"]
            + 2 * layout["bleed"]
            + self.app.settings["gap"]
            + layout["bleed"]
            + self.app.settings["card_width"] / 2
        )
        card_y = (
            layout["start_y"]
            + layout["bleed"]
            + self.app.settings["card_height"] / 2
        )
        event = SimpleNamespace(
            x=page_x + round(second_card_x * scale_x),
            y=page_y + round(card_y * scale_y),
            x_root=20,
            y_root=20,
        )
        self.assertTrue(self.app.canvas.bind("<Button-3>"))
        with patch.object(self.app.card_menu, "tk_popup") as popup:
            self.app.show_preview_context_menu(event)
        popup.assert_called_once_with(20, 20)
        self.assertEqual(self.app.selected_index(), 1)

        self.app.card_menu.invoke(3)
        self.assertEqual(self.app.cards[0].count, 1)
        self.assertEqual(self.app.cards[1].count, 4)

    def test_preview_right_click_on_gap_does_not_open_menu(self):
        self.app.vars["gap"].set("6")
        self.app.settings_changed()
        self.app.cards = [self.make_card("first.png"), self.make_card("second.png", "blue")]
        self.app.refresh_cards()
        self.root.update_idletasks()
        page_x, page_y, width, height, layout, _ = self.app._preview_geometry
        gap_x = (
            layout["start_x"]
            + layout["bleed"]
            + self.app.settings["card_width"]
            + self.app.settings["gap"] / 2
        )
        card_y = (
            layout["start_y"]
            + layout["bleed"]
            + self.app.settings["card_height"] / 2
        )
        event = SimpleNamespace(
            x=page_x + round(gap_x * width / layout["page_width"]),
            y=page_y + round(card_y * height / layout["page_height"]),
            x_root=20,
            y_root=20,
        )
        with patch.object(self.app.card_menu, "tk_popup") as popup:
            self.app.show_preview_context_menu(event)
        popup.assert_not_called()

    def test_preview_hit_testing_uses_row_and_column_offsets(self):
        settings = dict(
            self.app.settings,
            column_offsets=[0.0, 2.0, 4.0],
            row_offsets=[0.0, 3.0, 6.0],
        )
        layout = layout_for(settings, 2)
        self.app.settings = settings
        self.app._preview_geometry = (
            0,
            0,
            layout["page_width"],
            layout["page_height"],
            layout,
            2,
        )
        second_card_x = (
            layout["column_positions"][1]
            + layout["bleed"]
            + settings["card_width"] / 2
        )
        card_y = (
            layout["row_positions"][0]
            + layout["bleed"]
            + settings["card_height"] / 2
        )

        self.assertEqual(self.app._item_index_at(second_card_x, card_y), 1)

    def test_row_column_offset_dialog_saves_millimeter_values(self):
        self.app.adjust_row_column_offsets()
        dialog = next(
            child
            for child in self.root.winfo_children()
            if child.winfo_class() == "Toplevel"
            and child.title() == "Row and column offsets"
        )

        def descendants(widget):
            for child in widget.winfo_children():
                yield child
                yield from descendants(child)

        entries = [
            widget
            for widget in descendants(dialog)
            if widget.winfo_class() == "TEntry"
        ]
        for entry in entries:
            label = entry.master.winfo_children()[0]
            label_text = label.cget("text")
            if label_text in (
                "Column 2 offset (mm)",
                "Column 3 offset (mm)",
                "Row 2 offset (mm)",
                "Row 3 offset (mm)",
            ):
                entry.delete(0, "end")
                entry.insert(0, "1" if label_text.endswith("2 offset (mm)") else "2")

        apply_button = next(
            widget
            for widget in descendants(dialog)
            if widget.winfo_class() == "TButton" and widget.cget("text") == "Apply"
        )
        apply_button.invoke()

        self.assertEqual(self.app.settings["column_offsets"], [0.0, 1.0, 2.0])
        self.assertEqual(self.app.settings["row_offsets"], [0.0, 1.0, 2.0])

    def test_mouse_wheel_navigates_preview_pages(self):
        card = self.make_card("multi-page.png")
        card.count = 20
        self.app.cards = [card]
        self.app.refresh_cards()
        self.root.update_idletasks()
        self.assertEqual(self.app.page_index, 0)

        self.assertEqual(self.app.preview_mousewheel(SimpleNamespace(delta=-120)), "break")
        self.assertEqual(self.app.page_index, 1)
        self.app.preview_mousewheel(SimpleNamespace(delta=120))
        self.assertEqual(self.app.page_index, 0)
        self.app.preview_mousewheel(SimpleNamespace(num=5, delta=0))
        self.assertEqual(self.app.page_index, 1)
        self.app.preview_mousewheel(SimpleNamespace(num=4, delta=0))
        self.assertEqual(self.app.page_index, 0)

    def test_preview_redraws_are_debounced_and_use_cached_thumbnails(self):
        self.app.cards = [self.make_card("{}.png".format(index)) for index in range(3)]
        self.app.refresh_cards()
        cached_count = len(self.app._preview_cache)
        self.assertEqual(cached_count, 3)
        self.app.redraw()
        self.assertEqual(len(self.app._preview_cache), cached_count)

        for _ in range(5):
            self.app.schedule_redraw()
        self.assertIsNotNone(self.app._redraw_after_id)
        time.sleep(0.1)
        self.root.update()
        self.assertIsNone(self.app._redraw_after_id)
        self.assertEqual(len(self.app._preview_cache), cached_count)

    def test_adjacent_preview_page_is_prefetched_before_navigation(self):
        self.app.cards = [self.make_card("page-{}.png".format(index)) for index in range(10)]
        self.app.refresh_cards()
        deadline = time.monotonic() + 3
        while len(self.app._preview_page_cache) < 3 and time.monotonic() < deadline:
            self.root.update()
            time.sleep(0.01)

        self.assertGreaterEqual(len(self.app._preview_page_cache), 3)
        self.app.change_page(1)
        self.assertIsNotNone(self.app._preview_geometry)

    def test_library_refresh_reuses_cached_image_dimensions(self):
        card = self.make_card("cached-size.png")
        self.app.add_paths([card.path])

        with patch("prox_local_core.library.Image.open", wraps=Image.open) as open_image:
            self.app.refresh_cards()

        open_image.assert_not_called()

    def test_dpi_defaults_to_1200_and_rejects_higher_value(self):
        self.assertEqual(self.app.read_settings()["dpi"], 1200)
        self.app.vars["dpi"].set("1201")
        with self.assertRaisesRegex(ValueError, "72 and 1200"):
            self.app.read_settings()

    def test_cut_line_width_is_configurable_in_pixels(self):
        self.assertEqual(self.app.read_settings()["trim_mark_width"], 10)
        self.app.vars["trim_mark_width"].set("4")
        self.assertEqual(self.app.read_settings()["trim_mark_width"], 4)
        self.app.vars["trim_mark_width"].set("0")
        with self.assertRaisesRegex(ValueError, "between 1 and 20 pixels"):
            self.app.read_settings()

    def test_project_rejects_copy_counts_over_sixty(self):
        card = self.make_card("front.png")
        project_path = os.path.join(self.temp_dir.name, "invalid.proxlocal.json")
        with open(project_path, "w", encoding="utf-8") as file:
            json.dump(
                {
                    "format": "prox-local-project",
                    "version": 1,
                    "settings": {},
                    "cards": [{"path": card.path, "count": 61}],
                },
                file,
            )
        with patch("prox_local.filedialog.askopenfilename", return_value=project_path), patch(
            "prox_local.messagebox.showerror"
        ) as show_error:
            self.app.open_project()
        show_error.assert_called_once()
        self.assertIn("between 1 and 60", show_error.call_args.args[1])
        self.assertEqual(self.app.cards, [])

    def test_application_pdf_export_workflow(self):
        self.app.cards = [self.make_card("front.png")]
        self.app.refresh_cards()
        self.app.vars["dpi"].set("72")
        output = os.path.join(self.temp_dir.name, "export.pdf")
        with patch("prox_local.filedialog.asksaveasfilename", return_value=output):
            self.app.export_pdf()
        self.wait_for_export()
        with open(output, "rb") as file:
            self.assertTrue(file.read().startswith(b"%PDF-"))
        self.assertTrue(self.app.status.get().startswith("PDF exported:"))

    def test_pdf_export_rendering_does_not_block_ui(self):
        self.app.cards = [self.make_card("slow-export.png")]
        self.app.refresh_cards()
        self.app.vars["dpi"].set("72")
        output = os.path.join(self.temp_dir.name, "responsive-export.pdf")
        render_started = threading.Event()
        continue_render = threading.Event()
        progress_window = Mock()

        def slow_render(*_args, **_kwargs):
            render_started.set()
            if not continue_render.wait(5):
                raise TimeoutError("Test rendering was not released")
            return Image.new("RGB", (10, 10), "white")

        with patch(
            "prox_local.filedialog.asksaveasfilename", return_value=output
        ), patch(
            "prox_local_core.exporting.render_page", side_effect=slow_render
        ), patch.object(
            self.app,
            "_export_progress_dialog",
            return_value=(progress_window, Mock(), Mock()),
        ):
            try:
                self.app.export_pdf()
                self.assertTrue(render_started.wait(2))
                self.root.update()
                self.assertEqual(self.app.status.get(), "Exporting PDF")
            finally:
                continue_render.set()
            self.wait_for_export()

    def test_pdf_export_progress_counts_front_and_back_pages(self):
        card = self.make_card("multi-page-front.png")
        card.count = 20
        self.app.cards = [card]
        self.app.back_path = self.make_card("multi-page-back.png", "blue").path
        self.app.vars["dpi"].set("72")
        self.app.refresh_cards()
        output = os.path.join(self.temp_dir.name, "progress-export.pdf")
        progress_window = Mock()
        progress_message = Mock()
        progress_bar = Mock()

        with patch(
            "prox_local.filedialog.asksaveasfilename", return_value=output
        ), patch(
            "prox_local_core.exporting.render_page",
            side_effect=lambda *_args, **_kwargs: Image.new("RGB", (10, 10), "white"),
        ), patch.object(
            self.app,
            "_export_progress_dialog",
            return_value=(progress_window, progress_message, progress_bar),
        ):
            self.app.export_pdf()
            self.wait_for_export()

        self.assertEqual(
            [call.kwargs["value"] for call in progress_bar.configure.call_args_list],
            [1, 2, 3, 4, 5, 6],
        )
        progress_window.grab_release.assert_called_once()
        progress_window.destroy.assert_called_once()

    def test_explorer_drop_imports_files_and_folder_images(self):
        individual = self.make_card("dropped card.png")
        folder = os.path.join(self.temp_dir.name, "dropped folder")
        os.makedirs(folder)
        folder_image = os.path.join(folder, "folder card.png")
        Image.new("RGB", (500, 700), "blue").save(folder_image)
        with open(os.path.join(folder, "notes.txt"), "w", encoding="utf-8") as file:
            file.write("not an image")

        data = self.root.tk.call("list", individual.path, folder)
        result = self.app.handle_drop(SimpleNamespace(data=data))
        self.assertEqual(result, "copy")
        self.assertEqual({card.path for card in self.app.cards}, {individual.path, folder_image})
        self.assertTrue(self.app.canvas.dnd_bind("<<Drop>>"))
        self.assertTrue(self.app.card_tree.dnd_bind("<<Drop>>"))

    def test_invalid_layout_is_reported_in_status(self):
        self.app.vars["card_width"].set("999")
        self.app.settings_changed()
        time.sleep(0.1)
        self.root.update()
        self.assertIn("do not fit", self.app.status.get())


if __name__ == "__main__":
    unittest.main()

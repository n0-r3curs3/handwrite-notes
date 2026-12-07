import os
import tempfile
import threading
import time
import tkinter as tk
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from PIL import Image, ImageDraw

from inkform import (
    ExportCancelled,
    PROJECT_SIZE_WARNING_BYTES,
    add_variant,
    list_library_projects,
    load_project,
    new_project,
    save_library_project,
    load_autosave,
)
from inkform_gui import InkformApp


@unittest.skipUnless(os.environ.get("DISPLAY"), "Tk UI test needs a display")
class InkformGuiTests(unittest.TestCase):
    def test_scan_task_runs_off_ui_thread_and_returns_on_ui_thread(self):
        with tempfile.TemporaryDirectory() as directory:
            with patch(
                "inkform_gui.autosave_path",
                return_value=Path(directory) / "autosave.json",
            ):
                root = tk.Tk()
                root.withdraw()
                app = InkformApp(root)
                ui_thread = threading.get_ident()
                worker_threads = []
                completed = []

                def task(progress, cancelled):
                    worker_threads.append(threading.get_ident())
                    progress(50, "Processing test scan")
                    return "done"

                app._start_scan_task(
                    "Test scan", task,
                    lambda result: completed.append((result, threading.get_ident())),
                )
                deadline = time.monotonic() + 2
                while not completed and time.monotonic() < deadline:
                    root.update()
                    time.sleep(0.01)
                self.assertEqual(completed, [("done", ui_thread)])
                self.assertNotEqual(worker_threads[0], ui_thread)
                root.destroy()

    def test_project_shelf_save_duplicate_delete_and_open(self):
        with tempfile.TemporaryDirectory() as directory:
            library = Path(directory) / "projects"
            autosave = Path(directory) / "autosave.json"
            with (
                patch("inkform.project_library_directory", return_value=library),
                patch("inkform_gui.autosave_path", return_value=autosave),
            ):
                other = new_project("Second")
                add_variant(other, "b", [[[0.1, 0.2], [0.8, 0.9]]])
                other["active_character"] = "b"
                save_library_project(other)
                root = tk.Tk()
                root.withdraw()
                app = InkformApp(root)
                app.points = [[[0.15, 0.2], [0.75, 0.85]]]
                app.show_projects()
                root.update()
                window = next(
                    child for child in root.winfo_children()
                    if child.winfo_class() == "Toplevel"
                )

                def descendants(widget):
                    for child in widget.winfo_children():
                        yield child
                        yield from descendants(child)

                table = next(
                    child for child in descendants(window)
                    if child.winfo_class() == "Treeview"
                )
                buttons = {
                    child.cget("text"): child
                    for child in descendants(window)
                    if child.winfo_class() == "TButton"
                }
                buttons["Save current"].invoke()
                self.assertEqual(len(list_library_projects(library)), 2)
                current_entry = next(
                    entry for entry in list_library_projects(library)
                    if entry["project_id"] == app.project["project_id"]
                )
                saved_current = load_project(current_entry["path"])
                self.assertEqual(
                    saved_current["editor_drafts"]["a"]["strokes"],
                    app.points,
                )
                buttons["Duplicate selected"].invoke()
                entries = list_library_projects(library)
                self.assertEqual(len(entries), 3)
                duplicate = next(entry for entry in entries if entry["family"].endswith("Copy"))
                duplicate_row = next(
                    iid for iid in table.get_children()
                    if table.item(iid, "values")[0] == duplicate["family"]
                )
                table.selection_set(duplicate_row)
                with patch("inkform_gui.messagebox.askyesno", return_value=False):
                    buttons["Delete selected"].invoke()
                self.assertEqual(len(list_library_projects(library)), 3)
                with patch("inkform_gui.messagebox.askyesno", return_value=True):
                    buttons["Delete selected"].invoke()
                self.assertEqual(len(list_library_projects(library)), 2)
                self.assertEqual(len(list((library / "backups").glob("*.inkform"))), 1)

                original = next(
                    entry for entry in list_library_projects(library)
                    if entry["project_id"] == other["project_id"]
                )
                original_row = next(
                    iid for iid in table.get_children()
                    if table.item(iid, "values")[0] == original["family"]
                )
                table.selection_set(original_row)
                buttons["Open selected"].invoke()
                self.assertEqual(app.project["project_id"], original["project_id"])
                self.assertEqual(app.character.get(), "b")
                self.assertNotIn("a", app.project["editor_drafts"])

                app.show_glyph_library()
                root.update()
                glyph_window = next(
                    child for child in root.winfo_children()
                    if child.winfo_class() == "Toplevel"
                )
                glyph_widgets = list(descendants(glyph_window))
                glyph_table = next(
                    child for child in glyph_widgets
                    if child.winfo_class() == "Treeview"
                )
                glyph_row = next(
                    item for item in glyph_table.get_children()
                    if glyph_table.item(item, "values")[0] == "b"
                )
                glyph_table.selection_set(glyph_row)
                next(
                    child for child in glyph_widgets
                    if child.winfo_class() == "TButton"
                    and child.cget("text") == "Open selected"
                ).invoke()
                self.assertEqual(app.character.get(), "b")
                with patch("inkform_gui.simpledialog.askinteger", side_effect=[900, 60, 40]):
                    next(
                        child for child in descendants(root)
                        if child.winfo_class() == "TButton"
                        and child.cget("text") == "Metrics"
                    ).invoke()
                metric_variant = app._selected_variant()
                self.assertEqual(
                    (
                        metric_variant["advance_width"],
                        metric_variant["left_bearing"],
                        metric_variant["right_bearing"],
                    ),
                    (900, 60, 40),
                )
                with patch("inkform_gui.simpledialog.askfloat", side_effect=[1.2, 0.9, 12, -8, 15]):
                    next(
                        child for child in descendants(root)
                        if child.winfo_class() == "TButton"
                        and child.cget("text") == "Transform"
                    ).invoke()
                self.assertEqual(app._selected_variant()["transform"]["scale_x"], 1.2)
                with (
                    patch("inkform_gui.simpledialog.askstring", return_value="V"),
                    patch("inkform_gui.simpledialog.askinteger", return_value=-70),
                ):
                    next(
                        child for child in descendants(root)
                        if child.winfo_class() == "TButton"
                        and child.cget("text") == "Kerning"
                    ).invoke()
                self.assertEqual(
                    app.project["kerning_pairs"],
                    [{"left": "b", "right": "V", "value": -70}],
                )
                worker_started = threading.Event()

                def waiting_export(_project, _path, _outline, progress, cancelled):
                    worker_started.set()
                    progress(35, "Generating test glyphs")
                    while not cancelled():
                        time.sleep(0.005)
                    raise ExportCancelled("Font export cancelled")

                with (
                    patch("inkform_gui.filedialog.asksaveasfilename", return_value=str(Path(directory) / "out.ttf")),
                    patch("inkform_gui.export_font", side_effect=waiting_export),
                ):
                    app.export("ttf")
                    self.assertTrue(worker_started.wait(timeout=2))
                    deadline = time.monotonic() + 2
                    while (
                        app.export_dialog
                        and app.export_message.get() != "Generating test glyphs"
                        and time.monotonic() < deadline
                    ):
                        root.update()
                        time.sleep(0.01)
                    self.assertEqual(app.export_message.get(), "Generating test glyphs")
                    app.export_cancel_button.invoke()
                    deadline = time.monotonic() + 2
                    while app.export_thread is not None and time.monotonic() < deadline:
                        root.update()
                        time.sleep(0.01)
                    self.assertIsNone(app.export_thread)
                    self.assertEqual(app.status.cget("text"), "Font export cancelled")
                app._close()

    def test_crop_picker_returns_dragged_rectangle(self):
        with tempfile.TemporaryDirectory() as directory:
            with patch(
                "inkform_gui.autosave_path",
                return_value=Path(directory) / "missing.json",
            ):
                root = tk.Tk()
                root.geometry("320x240")
                app = InkformApp(root)
                root.update()

                def descendants(widget):
                    for child in widget.winfo_children():
                        yield child
                        yield from descendants(child)

                errors = []

                def select_crop():
                    try:
                        picker = next(
                            child for child in root.winfo_children()
                            if child.winfo_class() == "Toplevel"
                        )
                        canvas = next(
                            child for child in descendants(picker)
                            if child.winfo_class() == "Canvas"
                        )
                        canvas.event_generate("<ButtonPress-1>", x=10, y=8)
                        canvas.event_generate("<B1-Motion>", x=90, y=52)
                        canvas.event_generate("<ButtonRelease-1>", x=90, y=52)
                        button = next(
                            child for child in descendants(picker)
                            if child.winfo_class() == "TButton" and child.cget("text") == "Use crop"
                        )
                        button.invoke()
                    except Exception as error:
                        errors.append(error)
                        for child in root.winfo_children():
                            if child.winfo_class() == "Toplevel":
                                child.destroy()

                root.after(100, select_crop)
                def close_picker():
                    errors.append(TimeoutError("crop picker UI did not close"))
                    for child in root.winfo_children():
                        if child.winfo_class() == "Toplevel":
                            child.destroy()

                timeout = root.after(5000, close_picker)
                box = app._pick_crop_box(Image.new("RGB", (100, 60), "white"))
                root.after_cancel(timeout)
                self.assertEqual(errors, [])
                self.assertEqual(box, (10, 8, 90, 52))
                root.destroy()

    def test_undo_redo_character_drafts_and_autosave_recovery(self):
        with tempfile.TemporaryDirectory() as directory:
            autosave = Path(directory) / "autosave.json"
            with patch("inkform_gui.autosave_path", return_value=autosave):
                root = tk.Tk()
                root.withdraw()
                app = InkformApp(root)
                app.character_pack.set("Symbols")
                app._select_character_pack()
                self.assertEqual(app.character.get(), "₱")
                app.character_pack.set("Filipino")
                app._select_character_pack()
                self.assertEqual(app.character.get(), "₱")
                app.character.set("a")
                app._refresh()
                app._start_stroke(SimpleNamespace(x=20, y=20, pressure=0.9))
                app._draw(SimpleNamespace(x=50, y=50, pressure=0.2))
                app._end_stroke(None)
                self.assertEqual(len(app.points), 1)
                self.assertEqual([point[2] for point in app.points[0]], [0.9, 0.2])
                app._start_stroke(SimpleNamespace(x=20, y=20))
                self.assertEqual(app.active_stroke[0][2], 0.5)
                app._undo()
                self.assertEqual(app.points, [])
                app._redo()
                draft_a = app.points
                crop_source = Image.new("RGB", (100, 60), "white")
                ImageDraw.Draw(crop_source).rectangle((10, 15, 24, 35), fill="black")
                candidate = {
                    "source_image": crop_source, "character": "i", "variant": 1,
                    "strokes": [], "warnings": [], "quality": 0.0,
                }
                preview = tk.Label(root)
                warning = tk.Label(root)
                with patch.object(app, "_pick_crop_box", return_value=(0, 0, 50, 60)):
                    app._adjust_candidate_crop(
                        candidate, preview, tk.DoubleVar(value=180), warning,
                    )
                deadline = time.monotonic() + 2
                while "review_crop_box" not in candidate and time.monotonic() < deadline:
                    root.update()
                    time.sleep(0.01)
                self.assertEqual(candidate["review_crop_box"], [0, 0, 50, 60])
                self.assertTrue(candidate["strokes"])
                app.storage_bytes = PROJECT_SIZE_WARNING_BYTES
                app._update_storage_info()
                self.assertTrue(app.storage_info.get().startswith("Last save nearing limit"))
                app.storage_bytes = 0

                app.character.set("b")
                app._refresh()
                self.assertEqual(app.project["editor_drafts"]["a"]["strokes"], draft_a)
                app.character.set("a")
                app._refresh()
                self.assertEqual(app.points, draft_a)

                app.autosave_dirty = True
                with (
                    patch("inkform_gui.save_autosave", side_effect=OSError("disk full")),
                    patch("inkform_gui.messagebox.askyesno", return_value=False),
                ):
                    app._close()
                self.assertTrue(app.root.winfo_exists())
                app._close()
                self.assertEqual(load_autosave(autosave)["editor_drafts"]["a"]["strokes"], draft_a)

                recovered_root = tk.Tk()
                recovered_root.withdraw()
                with patch("inkform_gui.messagebox.askyesno", return_value=True):
                    recovered = InkformApp(recovered_root)
                self.assertEqual(recovered.character.get(), "a")
                self.assertEqual(recovered.points, draft_a)
                for _ in range(5):
                    add_variant(recovered.project, "a", [[[0.1, 0.2], [0.8, 0.9]]])
                recovered._refresh()
                self.assertTrue(recovered.save_variant_button.instate(["disabled"]))
                recovered._close()


if __name__ == "__main__":
    unittest.main()

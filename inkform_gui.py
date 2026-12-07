"""Desktop UI for capturing, importing, and exporting local handwriting projects."""

import tkinter as tk
import unicodedata
import queue
import threading
from tkinter import filedialog, messagebox, simpledialog, ttk
from copy import deepcopy
from datetime import datetime
from pathlib import Path

from PIL import Image, ImageDraw, ImageTk

from inkform import (
    CHARACTER_PACKS,
    DEFAULT_GLYPH_TRANSFORM,
    ExportCancelled,
    MAX_PROJECT_BYTES,
    MAX_VARIANTS_PER_CHARACTER,
    PROJECT_SIZE_WARNING_BYTES,
    ScanProcessingCancelled,
    add_variant,
    add_scanned_image_data,
    autosave_path,
    backup_project,
    characters_for_pack,
    create_template,
    delete_library_project,
    duplicate_variant,
    duplicate_project,
    export_font,
    glyph_library_rows,
    import_scanned_image,
    import_template_candidate,
    extract_template_page,
    load_project,
    load_autosave,
    new_project,
    normalize_pressure,
    prepare_scanned_image,
    list_library_projects,
    render_scan_page,
    remove_variant,
    reorder_variant,
    resolve_unicode_character,
    replace_variant,
    restore_backup,
    scanned_variant_components,
    scanned_variant_image,
    set_scanned_variant_crop,
    save_project,
    save_library_project,
    save_autosave,
    StrokeHistory,
    set_default_variant,
    set_variant_included,
    set_variant_metrics,
    set_kerning_pair,
    set_variant_transform,
    transform_glyph_strokes,
    trace_scan_crop,
    validate_project,
)


class InkformApp:
    def __init__(self, root):
        self.root = root
        root.title("Meletiq Inkform")
        root.geometry("900x680")
        self.project = new_project()
        self.character = tk.StringVar(value="a")
        self.character_pack = tk.StringVar(value="Basic Latin")
        self.navigation_characters = characters_for_pack(self.character_pack.get())
        self.storage_info = tk.StringVar(value="")
        self.variant = tk.StringVar()
        self.points = []
        self.history = StrokeHistory()
        self.editing_variant_id = None
        self.history_variant_id = None
        self.active_character = "a"
        self.autosave_job = None
        self.autosave_dirty = False
        self.autosave_file = autosave_path()
        self.storage_bytes = 0
        self.export_thread = None
        self.export_cancel = None
        self.export_messages = None
        self.export_dialog = None
        self.export_poll_job = None
        self.scan_thread = None
        self.scan_cancel = None
        self.scan_messages = None
        self.scan_dialog = None
        self.scan_poll_job = None
        self._build()
        self._refresh()
        self._recover_autosave()
        self.root.bind_all("<Control-z>", self._undo)
        self.root.bind_all("<Control-y>", self._redo)
        self.root.protocol("WM_DELETE_WINDOW", self._close)

    def _build(self):
        bar = ttk.Frame(self.root, padding=8)
        bar.pack(fill="x")
        for label, action in (
            ("Projects", self.show_projects),
            ("Glyph library", self.show_glyph_library),
            ("New", self.new), ("Open", self.open), ("Save", self.save),
            ("Backup", self.backup), ("Restore", self.restore),
            ("Printable template", self.template), ("Import scan", self.import_scan),
            ("Review template page", self.review_template_page),
            ("Export TTF", lambda: self.export("ttf")),
            ("Export OTF", lambda: self.export("otf")),
        ):
            ttk.Button(bar, text=label, command=action).pack(side="left", padx=2)

        controls = ttk.Frame(self.root, padding=8)
        controls.pack(fill="x")
        ttk.Label(controls, text="Character pack").pack(side="left")
        packs = ttk.Combobox(
            controls, textvariable=self.character_pack,
            values=tuple(CHARACTER_PACKS), state="readonly", width=14,
        )
        packs.pack(side="left", padx=4)
        packs.bind("<<ComboboxSelected>>", self._select_character_pack)
        ttk.Label(controls, text="Character").pack(side="left")
        entry = ttk.Entry(controls, textvariable=self.character, width=8)
        entry.pack(side="left", padx=5)
        entry.bind("<Return>", lambda _event: self._refresh())
        ttk.Button(controls, text="Unicode…", command=self._add_unicode_character).pack(side="left")
        ttk.Button(controls, text="Previous", command=lambda: self._step(-1)).pack(side="left")
        ttk.Button(controls, text="Next", command=lambda: self._step(1)).pack(side="left")
        ttk.Label(controls, text="Variant").pack(side="left", padx=(12, 3))
        self.variants = ttk.Combobox(controls, textvariable=self.variant, state="readonly", width=10)
        self.variants.pack(side="left")
        self.variants.bind("<<ComboboxSelected>>", self._load_variant)
        ttk.Button(controls, text="Delete variant", command=self._delete_variant).pack(side="left", padx=5)
        ttk.Button(controls, text="Set default", command=self._set_default).pack(side="left")
        ttk.Button(controls, text="Duplicate", command=self._duplicate).pack(side="left", padx=3)
        self.status = ttk.Label(controls, text="")
        self.status.pack(side="right")
        ttk.Button(controls, text="Replace drawing", command=self._replace_drawing).pack(side="right", padx=4)
        ttk.Button(controls, text="↑", command=lambda: self._reorder_selected(-1)).pack(side="right")
        ttk.Button(controls, text="↓", command=lambda: self._reorder_selected(1)).pack(side="right")
        ttk.Button(controls, text="Metrics", command=self._edit_metrics).pack(side="right", padx=4)
        ttk.Button(controls, text="Transform", command=self._edit_transform).pack(side="right", padx=4)
        ttk.Button(controls, text="Kerning", command=self._edit_kerning).pack(side="right", padx=4)
        ttk.Button(controls, text="Review scan components", command=self._restore_scan_marks).pack(side="right", padx=4)

        self.slot_frame = ttk.LabelFrame(self.root, text="Variant slots — compare and select sample")
        self.slot_frame.pack(fill="x", padx=10, pady=3)
        ttk.Label(
            self.root,
            text="Draw in box with mouse or stylus. Each Save variant adds one independent sample.",
        ).pack(anchor="w", padx=12)
        self.canvas = tk.Canvas(self.root, bg="white", height=460, highlightthickness=1)
        self.canvas.pack(fill="both", expand=True, padx=12, pady=8)
        self.canvas.bind("<ButtonPress-1>", self._start_stroke)
        self.canvas.bind("<B1-Motion>", self._draw)
        self.canvas.bind("<ButtonRelease-1>", self._end_stroke)
        footer = ttk.Frame(self.root, padding=8)
        footer.pack(fill="x")
        ttk.Button(footer, text="Clear canvas", command=self._clear).pack(side="left")
        ttk.Button(footer, text="Undo", command=self._undo).pack(side="left", padx=4)
        ttk.Button(footer, text="Redo", command=self._redo).pack(side="left")
        self.save_variant_button = ttk.Button(
            footer, text="Save variant", command=self._save_variant,
        )
        self.save_variant_button.pack(side="left", padx=5)
        ttk.Label(footer, textvariable=self.storage_info).pack(side="right", padx=8)
        ttk.Label(footer, text=f"Maximum {MAX_VARIANTS_PER_CHARACTER} variants per character").pack(side="right")

    def _refresh(self, preferred_variant_id=None):
        previous_character = self.active_character
        if previous_character != self.character.get() and len(previous_character) == 1:
            self._save_editor_draft(character=previous_character, schedule=False)
        char = unicodedata.normalize("NFC", self.character.get())
        self.character.set(char)
        if len(char) != 1:
            self.status.config(text="Enter one Unicode character")
            self.save_variant_button.configure(state="disabled")
            return
        record = self.project["characters"].get(char, {"variants": [], "default_variant_id": None})
        variants = record["variants"]
        self.save_variant_button.configure(
            state="disabled" if len(variants) >= MAX_VARIANTS_PER_CHARACTER else "normal",
        )
        draft = self.project.get("editor_drafts", {}).get(char)
        self.variants["values"] = [v["id"][:8] for v in variants]
        selected = next((v for v in variants if v["id"] == preferred_variant_id), None)
        if selected is None and draft and draft.get("variant_id"):
            selected = next((v for v in variants if v["id"] == draft["variant_id"]), None)
        if selected is None:
            if not (draft and draft.get("variant_id") is None):
                selected = next((v for v in variants if v["id"] == record["default_variant_id"]), None)
        self.variant.set(selected["id"][:8] if selected else "")
        self.status.config(text=f"{len(variants)}/{MAX_VARIANTS_PER_CHARACTER} variants")
        strokes = (
            draft["strokes"]
            if draft and preferred_variant_id is None
            and draft.get("variant_id") == (selected["id"] if selected else None)
            else selected["strokes"] if selected else []
        )
        self._load_strokes(
            strokes,
            selected["id"] if selected else None,
        )
        self._render_slots(char, record)
        self.active_character = char
        self._save_editor_draft(schedule=False)
        self._update_storage_info()
        if previous_character != char:
            self._schedule_autosave()

    def _render_slots(self, character, record):
        for child in self.slot_frame.winfo_children():
            child.destroy()
        variants = record.get("variants", [])
        for index in range(MAX_VARIANTS_PER_CHARACTER):
            column = ttk.Frame(self.slot_frame, padding=4)
            column.grid(row=0, column=index, sticky="n")
            if index >= len(variants):
                ttk.Label(column, text=f"Slot {index + 1}\nEmpty").pack()
                continue
            variant = variants[index]
            preview = Image.new("RGB", (96, 64), "white")
            draw = ImageDraw.Draw(preview)
            display_strokes = transform_glyph_strokes(
                variant["strokes"],
                variant.get("transform", DEFAULT_GLYPH_TRANSFORM),
            )
            for stroke in display_strokes[:500]:
                points = [
                    (round(point[0] * 88 + 4), round(point[1] * 56 + 4))
                    for point in stroke
                ]
                if len(points) >= 2:
                    draw.line(points, fill="black", width=2)
            photo = ImageTk.PhotoImage(preview, master=self.root)
            image_label = ttk.Label(column, image=photo, cursor="hand2")
            image_label.image = photo
            image_label.pack()
            variant_id = variant["id"]
            image_label.bind(
                "<Button-1>",
                lambda _event, item_id=variant_id: self._select_variant(item_id),
            )
            default_mark = " · default" if variant_id == record.get("default_variant_id") else ""
            source_label = ttk.Label(column, text=f"{index + 1}: {variant['source']}{default_mark}")
            source_label.pack()
            source_label.bind(
                "<Button-1>",
                lambda _event, item_id=variant_id: self._select_variant(item_id),
            )
            included = tk.BooleanVar(value=variant.get("include", True))
            toggle = ttk.Checkbutton(
                column, text="Export", variable=included,
                command=lambda item_id=variant_id, value=included:
                    self._toggle_inclusion(item_id, value.get()),
            )
            toggle.pack()

    def _select_variant(self, variant_id):
        self.variant.set(variant_id[:8])
        self._load_variant()

    def _toggle_inclusion(self, variant_id, included):
        set_variant_included(self.project, self.character.get(), variant_id, included)
        self._schedule_autosave()

    def _selected_variant(self):
        char = self.character.get()
        prefix = self.variant.get()
        return next(
            (item for item in self.project["characters"].get(char, {}).get("variants", [])
             if item["id"].startswith(prefix)),
            None,
        )

    def _load_strokes(self, strokes, editing_variant_id=None):
        self.points = deepcopy(strokes)
        self.history = StrokeHistory(self.points)
        self.editing_variant_id = editing_variant_id
        self.history_variant_id = None
        self._render_points()

    def _render_points(self):
        self.canvas.delete("all")
        width, height = max(self.canvas.winfo_width(), 2), max(self.canvas.winfo_height(), 2)
        for stroke in self.points:
            for previous, current in zip(stroke, stroke[1:]):
                pressure = (
                    (previous[2] if len(previous) == 3 else 0.5)
                    + (current[2] if len(current) == 3 else 0.5)
                ) / 2
                self.canvas.create_line(
                    previous[0] * width, previous[1] * height,
                    current[0] * width, current[1] * height,
                    fill="black", width=2 + 6 * pressure, capstyle="round",
                )

    def _start_stroke(self, event):
        self.active_stroke = [[event.x / max(self.canvas.winfo_width(), 1),
                               event.y / max(self.canvas.winfo_height(), 1),
                               normalize_pressure(getattr(event, "pressure", None))]]

    def _draw(self, event):
        width, height = max(self.canvas.winfo_width(), 1), max(self.canvas.winfo_height(), 1)
        point = [
            event.x / width, event.y / height,
            normalize_pressure(getattr(event, "pressure", None)),
        ]
        previous = self.active_stroke[-1]
        pressure = (previous[2] + point[2]) / 2
        self.canvas.create_line(
            previous[0] * width, previous[1] * height, event.x, event.y,
            fill="black", width=2 + 6 * pressure, capstyle="round",
        )
        self.active_stroke.append(point)

    def _end_stroke(self, _event):
        if len(self.active_stroke) > 1:
            self.points.append(self.active_stroke)
            self.history.commit(self.points)
            self._save_editor_draft()

    def _clear(self):
        if not self.points:
            return
        self.points = []
        self.history.commit(self.points)
        self._render_points()
        self._save_editor_draft()

    def _undo(self, _event=None):
        strokes = self.history.undo()
        if strokes is not None:
            self.points = strokes
            self._render_points()
            self._commit_history_variant()
            self._save_editor_draft()
        return "break"

    def _redo(self, _event=None):
        strokes = self.history.redo()
        if strokes is not None:
            self.points = strokes
            self._render_points()
            self._commit_history_variant()
            self._save_editor_draft()
        return "break"

    def _commit_history_variant(self):
        if not self.history_variant_id:
            return
        variant = next(
            (item for item in self.project["characters"].get(self.character.get(), {}).get("variants", [])
             if item["id"] == self.history_variant_id),
            None,
        )
        if variant:
            replace_variant(
                self.project, self.character.get(), variant["id"],
                self.points, variant["source"],
            )
            self._schedule_autosave()

    def _save_editor_draft(self, character=None, schedule=True):
        character = character or self.character.get()
        if len(character) != 1:
            return
        variant_id = self.editing_variant_id if character == self.active_character else None
        self.project.setdefault("editor_drafts", {})[character] = {
            "variant_id": variant_id,
            "strokes": deepcopy(self.points) if character == self.active_character else [],
        }
        self.project["active_character"] = character
        if schedule:
            self._schedule_autosave()

    def _schedule_autosave(self):
        self.autosave_dirty = True
        self._update_storage_info()
        if self.autosave_job is not None:
            self.root.after_cancel(self.autosave_job)
        self.autosave_job = self.root.after(700, self._flush_autosave)

    def _flush_autosave(self):
        self.autosave_job = None
        try:
            save_autosave(self.project, self.autosave_file)
            self.autosave_dirty = False
            self.storage_bytes = self.autosave_file.stat().st_size
            self._update_storage_info()
        except Exception as error:
            self.status.config(text=f"Autosave failed: {error}")
            if "64 MiB" in str(error):
                self.storage_info.set("Project exceeds 64 MiB save limit")

    def _update_storage_info(self):
        used = self.storage_bytes / (1024 * 1024)
        if self.storage_bytes > MAX_PROJECT_BYTES:
            label = "Project exceeds 64 MiB save limit"
        elif self.storage_bytes >= PROJECT_SIZE_WARNING_BYTES:
            label = f"Last save nearing limit: {used:.1f} / 64 MiB"
        else:
            label = f"Last saved: {used:.1f} / 64 MiB"
        self.storage_info.set(label)

    def _recover_autosave(self):
        path = self.autosave_file
        if not path.exists():
            return
        try:
            modified = datetime.fromtimestamp(path.stat().st_mtime).strftime("%Y-%m-%d %H:%M")
            recover = messagebox.askyesno(
                "Recover autosave",
                f"Recover local Inkform autosave from {modified}?",
                parent=self.root,
            )
            if not recover:
                return
            self._install_project(load_autosave(path), path.stat().st_size)
        except Exception as error:
            messagebox.showerror("Autosave recovery failed", str(error), parent=self.root)

    def _install_project(self, project, storage_bytes=0):
        self.project = project
        self.storage_bytes = storage_bytes
        character = project.get("active_character") or "a"
        self.active_character = character
        self.character.set(character)
        self.editing_variant_id = None
        self.history_variant_id = None
        self._refresh()
        self._schedule_autosave()

    def _close(self):
        if self.export_thread and self.export_thread.is_alive():
            messagebox.showinfo(
                "Export running",
                "Cancel or wait for font export before closing Inkform.",
                parent=self.root,
            )
            return
        if self.scan_thread and self.scan_thread.is_alive():
            messagebox.showinfo(
                "Scan processing running",
                "Cancel or wait for scan processing before closing Inkform.",
                parent=self.root,
            )
            return
        if self.autosave_job is not None:
            self.root.after_cancel(self.autosave_job)
        self._save_editor_draft(schedule=False)
        if self.autosave_dirty:
            self._flush_autosave()
        if self.autosave_dirty and not messagebox.askyesno(
            "Autosave failed",
            "Autosave failed. Close and discard changes since last successful autosave?",
            parent=self.root,
        ):
            return
        self.root.destroy()

    def _save_variant(self):
        try:
            identifier = add_variant(self.project, self.character.get(), self.points)
            self._refresh(identifier)
            self._schedule_autosave()
        except (ValueError, KeyError) as error:
            messagebox.showerror("Cannot save variant", str(error))

    def _load_variant(self, _event=None):
        char = self.character.get()
        record = self.project["characters"].get(char, {})
        variant = next((v for v in record.get("variants", [])
                        if v["id"].startswith(self.variant.get())), None)
        if variant:
            self._save_editor_draft(schedule=False)
            self._load_strokes(variant["strokes"], variant["id"])
            self._save_editor_draft()

    def _delete_variant(self):
        char = self.character.get()
        record = self.project["characters"].get(char)
        if not record:
            return
        variant = next((v for v in record["variants"]
                        if v["id"].startswith(self.variant.get())), None)
        if variant and messagebox.askyesno("Delete variant", "Delete selected handwriting sample?"):
            remove_variant(self.project, char, variant["id"])
            self._refresh()
            self._schedule_autosave()

    def _set_default(self):
        char = self.character.get()
        variant_id = next(
            (v["id"] for v in self.project["characters"].get(char, {}).get("variants", [])
             if v["id"].startswith(self.variant.get())),
            None,
        )
        if variant_id:
            set_default_variant(self.project, char, variant_id)
            self._refresh(variant_id)
            self._schedule_autosave()

    def _duplicate(self):
        variant = self._selected_variant()
        if variant:
            try:
                identifier = duplicate_variant(self.project, self.character.get(), variant["id"])
                self._refresh(identifier)
                self._schedule_autosave()
            except ValueError as error:
                messagebox.showerror("Cannot duplicate variant", str(error))

    def _replace_drawing(self):
        variant = self._selected_variant()
        if not variant:
            messagebox.showinfo("No selected variant", "Save a new variant first.")
            return
        if not self.points:
            messagebox.showinfo("Empty canvas", "Draw replacement strokes before replacing this sample.")
            return
        if messagebox.askyesno("Replace handwriting", "Replace selected variant with current drawing?"):
            previous = deepcopy(variant["strokes"])
            replace_variant(
                self.project, self.character.get(), variant["id"], self.points, "drawn",
            )
            self._refresh(variant["id"])
            self.history = StrokeHistory(previous)
            self.history.commit(self.points)
            self.history_variant_id = variant["id"]
            self._schedule_autosave()

    def _restore_scan_marks(self):
        variant = self._selected_variant()
        if not variant or variant["source"] != "scanned" or not variant.get("source_image"):
            messagebox.showinfo(
                "No scan source",
                "Select a scanned variant with preserved source pixels.",
            )
            return
        dialog = tk.Toplevel(self.root)
        dialog.title("Review scan components")
        dialog.geometry("560x520")
        ttk.Label(dialog, text="Select detached marks to retain; clear noise before applying.").pack(
            padx=12, pady=8,
        )
        threshold = tk.DoubleVar(value=180)
        threshold_row = ttk.Frame(dialog)
        threshold_row.pack(fill="x", padx=12)
        ttk.Label(threshold_row, text="Threshold").pack(side="left")
        ttk.Scale(threshold_row, from_=80, to=245, variable=threshold, orient="horizontal").pack(
            side="left", fill="x", expand=True, padx=8,
        )
        body = ttk.Frame(dialog)
        body.pack(fill="both", expand=True, padx=8, pady=6)
        canvas = tk.Canvas(body)
        scrollbar = ttk.Scrollbar(body, orient="vertical", command=canvas.yview)
        rows = ttk.Frame(canvas)
        rows.bind("<Configure>", lambda _event: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.create_window((0, 0), window=rows, anchor="nw")
        canvas.configure(yscrollcommand=scrollbar.set)
        canvas.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")
        selected_components = []
        preview_refs = []
        status = ttk.Label(dialog, text="")
        status.pack(padx=8, pady=4)

        def refresh_components():
            for child in rows.winfo_children():
                child.destroy()
            selected_components.clear()
            preview_refs.clear()
            try:
                components = scanned_variant_components(
                    self.project, self.character.get(), variant["id"],
                    threshold=round(threshold.get()),
                )
            except Exception as error:
                messagebox.showerror("Scan restoration failed", str(error), parent=dialog)
                return
            for index, component in enumerate(components):
                row = ttk.Frame(rows, padding=4)
                row.pack(fill="x")
                image = component["preview"].convert("RGB")
                image.thumbnail((72, 72))
                preview = ImageTk.PhotoImage(image, master=self.root)
                preview_refs.append(preview)
                ttk.Label(row, image=preview).pack(side="left", padx=5)
                include = tk.BooleanVar(value=True)
                selected_components.append((component, include))
                ttk.Checkbutton(
                    row,
                    text=f"Component {index + 1} · {component['pixels']} pixels",
                    variable=include,
                ).pack(side="left")
            status.config(text=f"{len(components)} connected components · threshold {round(threshold.get())}")

        def edit_crop():
            try:
                source = scanned_variant_image(
                    self.project, self.character.get(), variant["id"],
                )
            except Exception as error:
                messagebox.showerror("Crop failed", str(error), parent=dialog)
                return
            box = self._pick_crop_box(source)
            if box is None:
                return
            try:
                set_scanned_variant_crop(
                    self.project, self.character.get(), variant["id"], box,
                )
                self._schedule_autosave()
                refresh_components()
            except Exception as error:
                messagebox.showerror("Crop failed", str(error), parent=dialog)

        def apply_components():
            chosen = [component for component, include in selected_components if include.get()]
            if not chosen:
                messagebox.showerror(
                    "No components selected",
                    "Keep at least one component. Use Replace drawing to clear this glyph.",
                    parent=dialog,
                )
                return
            previous = deepcopy(variant["strokes"])
            restored = [stroke for component in chosen for stroke in component["strokes"]]
            replace_variant(
                self.project, self.character.get(), variant["id"], restored, "scanned",
            )
            self._load_strokes(previous, variant["id"])
            self.history.commit(restored)
            self.points = restored
            self._render_points()
            self.history_variant_id = variant["id"]
            self._render_slots(
                self.character.get(), self.project["characters"][self.character.get()],
            )
            self._save_editor_draft()
            self.status.config(text=f"Applied {len(chosen)} scan components")
            dialog.destroy()

        actions = ttk.Frame(dialog)
        actions.pack(pady=8)
        ttk.Button(actions, text="Edit crop", command=edit_crop).pack(side="left", padx=4)
        ttk.Button(actions, text="Rescan threshold", command=refresh_components).pack(side="left", padx=4)
        ttk.Button(actions, text="Apply components", command=apply_components).pack(side="left", padx=4)
        dialog.transient(self.root)
        dialog.grab_set()
        refresh_components()

    def _pick_crop_box(self, image):
        picker = tk.Toplevel(self.root)
        picker.title("Adjust scan crop")
        scale = min(760 / image.width, 480 / image.height, 1.0)
        display = image.resize((max(1, round(image.width * scale)), max(1, round(image.height * scale))))
        photo = ImageTk.PhotoImage(display, master=self.root)
        canvas = tk.Canvas(picker, width=display.width, height=display.height, cursor="crosshair")
        canvas.pack(padx=8, pady=8)
        canvas.create_image(0, 0, image=photo, anchor="nw")
        canvas.image = photo
        state = {"start": None, "rectangle": None}
        result = []
        status = ttk.Label(picker, text="Drag around glyph and detached marks.")
        status.pack()

        def press(event):
            state["start"] = (event.x, event.y)
            if state["rectangle"] is not None:
                canvas.delete(state["rectangle"])
            state["rectangle"] = canvas.create_rectangle(
                event.x, event.y, event.x, event.y, outline="red", width=2,
            )

        def drag(event):
            if state["start"] is not None:
                canvas.coords(state["rectangle"], *state["start"], event.x, event.y)

        def release(event):
            start = state["start"]
            if start is None:
                return
            canvas.coords(state["rectangle"], *start, event.x, event.y)
            x1, x2 = sorted((start[0], event.x))
            y1, y2 = sorted((start[1], event.y))
            status.config(text="Crop selected." if x2 - x1 >= 4 and y2 - y1 >= 4 else "Select a larger crop.")

        canvas.bind("<ButtonPress-1>", press)
        canvas.bind("<B1-Motion>", drag)
        canvas.bind("<ButtonRelease-1>", release)

        def accept():
            if state["start"] is None or state["rectangle"] is None:
                messagebox.showerror("No crop selected", "Drag a crop rectangle first.", parent=picker)
                return
            x1, y1, x2, y2 = canvas.coords(state["rectangle"])
            x1, x2 = sorted((max(0, min(display.width, x1)), max(0, min(display.width, x2))))
            y1, y2 = sorted((max(0, min(display.height, y1)), max(0, min(display.height, y2))))
            if x2 - x1 < 4 or y2 - y1 < 4:
                messagebox.showerror("Crop too small", "Select a larger crop rectangle.", parent=picker)
                return
            result.extend([
                round(x1 / scale), round(y1 / scale),
                min(image.width, round(x2 / scale)), min(image.height, round(y2 / scale)),
            ])
            picker.destroy()

        controls = ttk.Frame(picker)
        controls.pack(pady=6)
        ttk.Button(controls, text="Cancel", command=picker.destroy).pack(side="left", padx=4)
        ttk.Button(controls, text="Use crop", command=accept).pack(side="left", padx=4)
        picker.transient(self.root)
        picker.grab_set()
        self.root.wait_window(picker)
        return tuple(result) if result else None

    def _adjust_candidate_crop(self, candidate, preview_label, threshold, warning_label, accepted=None):
        box = self._pick_crop_box(candidate["source_image"])
        if box is None:
            return
        threshold_value = round(threshold.get())

        def process(progress, cancelled):
            if cancelled():
                raise ScanProcessingCancelled("Scan processing cancelled")
            strokes, warnings, quality = trace_scan_crop(
                candidate["source_image"], box, threshold=threshold_value,
            )
            if cancelled():
                raise ScanProcessingCancelled("Scan processing cancelled")
            return strokes, warnings, quality

        def install(result):
            strokes, warnings, quality = result
            candidate["review_crop_box"] = list(box)
            candidate["strokes"] = strokes
            candidate["warnings"] = warnings
            candidate["quality"] = quality
            candidate["preview"] = candidate["source_image"].crop(box)
            if not strokes and accepted is not None:
                accepted.set(False)
            thumbnail = candidate["preview"].copy()
            thumbnail.thumbnail((88, 88))
            photo = ImageTk.PhotoImage(thumbnail, master=self.root)
            preview_label.configure(image=photo)
            preview_label.image = photo
            warning = "; ".join(warnings) or "No quality warning"
            warning_label.config(
                text=f"Variant {candidate['variant']} · heuristic {quality:.2f} · {warning}",
            )

        self._start_scan_task("Trace adjusted crop", process, install)

    def _reorder_selected(self, offset):
        variant = self._selected_variant()
        if not variant:
            return
        char = self.character.get()
        record = self.project["characters"][char]
        index = next(i for i, item in enumerate(record["variants"]) if item["id"] == variant["id"])
        try:
            reorder_variant(self.project, char, variant["id"], index + offset)
            self._refresh(variant["id"])
            self._schedule_autosave()
        except ValueError:
            pass

    def _edit_metrics(self):
        variant = self._selected_variant()
        if not variant:
            return
        advance = simpledialog.askinteger(
            "Glyph metrics", "Advance width (font units):",
            initialvalue=variant.get("advance_width", 800), minvalue=1,
            parent=self.root,
        )
        if advance is None:
            return
        bearing = simpledialog.askinteger(
            "Glyph metrics", "Left side bearing (font units):",
            initialvalue=variant.get("left_bearing", 50), parent=self.root,
        )
        if bearing is None:
            return
        right_bearing = simpledialog.askinteger(
            "Glyph metrics", "Right side bearing (font units):",
            initialvalue=variant.get("right_bearing", 50), parent=self.root,
        )
        if right_bearing is None:
            return
        try:
            set_variant_metrics(
                self.project, self.character.get(), variant["id"],
                advance_width=advance, left_bearing=bearing,
                right_bearing=right_bearing,
            )
        except ValueError as error:
            messagebox.showerror("Invalid glyph metrics", str(error), parent=self.root)
            return
        self._refresh(variant["id"])
        self._schedule_autosave()

    def _edit_transform(self):
        variant = self._selected_variant()
        if not variant:
            return
        transform = variant.get("transform", DEFAULT_GLYPH_TRANSFORM)
        values = {}
        for key, label, minimum, maximum in (
            ("scale_x", "Horizontal scale (0.1–10)", 0.1, 10),
            ("scale_y", "Vertical scale (0.1–10)", 0.1, 10),
            ("offset_x", "Horizontal offset (font units)", -2000, 2000),
            ("offset_y", "Vertical offset (font units)", -2000, 2000),
            ("rotation_degrees", "Rotation (degrees)", -360, 360),
        ):
            value = simpledialog.askfloat(
                "Glyph transform", label,
                initialvalue=transform[key], minvalue=minimum, maxvalue=maximum,
                parent=self.root,
            )
            if value is None:
                return
            values[key] = value
        try:
            set_variant_transform(
                self.project, self.character.get(), variant["id"], **values,
            )
        except ValueError as error:
            messagebox.showerror("Cannot transform glyph", str(error), parent=self.root)
            return
        self._refresh(variant["id"])
        self._schedule_autosave()

    def _edit_kerning(self):
        left = self.character.get()
        if len(left) != 1:
            return
        value = simpledialog.askstring(
            "Manual kerning",
            f"Right character after {left!r} (character, U+ code point, or Unicode name):",
            parent=self.root,
        )
        if value is None:
            return
        try:
            right = resolve_unicode_character(value)
        except ValueError as error:
            messagebox.showerror("Invalid kerning character", str(error), parent=self.root)
            return
        existing = next(
            (
                pair["value"] for pair in self.project.get("kerning_pairs", [])
                if pair["left"] == left and pair["right"] == right
            ),
            0,
        )
        adjustment = simpledialog.askinteger(
            "Manual kerning",
            f"Adjustment in font units ({-1000} to {1000}); zero removes pair:",
            initialvalue=existing, minvalue=-1000, maxvalue=1000,
            parent=self.root,
        )
        if adjustment is None:
            return
        try:
            set_kerning_pair(self.project, left, right, adjustment)
        except ValueError as error:
            messagebox.showerror("Cannot set kerning", str(error), parent=self.root)
            return
        self._schedule_autosave()
        self.status.config(text=f"Kerning {left}{right}: {adjustment}")

    def _step(self, delta):
        alphabet = self.navigation_characters
        current = self.character.get()
        index = alphabet.index(current) if current in alphabet else 0
        self.character.set(alphabet[(index + delta) % len(alphabet)])
        self._refresh()

    def _select_character_pack(self, _event=None):
        self.navigation_characters = characters_for_pack(self.character_pack.get())
        if self.character.get() not in self.navigation_characters:
            self.character.set(self.navigation_characters[0])
        self._refresh()

    def _add_unicode_character(self):
        value = simpledialog.askstring(
            "Add Unicode character",
            "Enter one character, a U+ code point, or a Unicode character name:",
            parent=self.root,
        )
        if value is None:
            return
        try:
            character = resolve_unicode_character(value)
        except ValueError as error:
            messagebox.showerror("Invalid Unicode character", str(error), parent=self.root)
            return
        self.character.set(character)
        self._refresh()

    def show_projects(self):
        window = tk.Toplevel(self.root)
        window.title("Local project library")
        window.geometry("680x390")
        ttk.Label(
            window,
            text="Projects stay on this device. Opening saves current project to this library first.",
        ).pack(anchor="w", padx=10, pady=8)
        columns = ("family", "characters", "size", "modified")
        table = ttk.Treeview(window, columns=columns, show="headings", height=12)
        for key, label, width in (
            ("family", "Font family", 250),
            ("characters", "Characters", 90),
            ("size", "File size", 100),
            ("modified", "Last saved", 150),
        ):
            table.heading(key, text=label)
            table.column(key, width=width, anchor="w")
        table.pack(fill="both", expand=True, padx=10)
        entries = {}
        status = ttk.Label(window, text="")
        status.pack(anchor="w", padx=10, pady=4)

        def refresh(select_project_id=None):
            table.delete(*table.get_children())
            entries.clear()
            for index, entry in enumerate(list_library_projects()):
                item_id = str(index)
                entries[item_id] = entry
                if entry["error"]:
                    values = (f"Unreadable: {entry['path'].name}", "—", "—", "—")
                else:
                    modified = datetime.fromtimestamp(entry["modified"]).strftime("%Y-%m-%d %H:%M")
                    size = f"{entry['size_bytes'] / (1024 * 1024):.1f} MiB"
                    values = (entry["family"], entry["character_count"], size, modified)
                table.insert("", "end", iid=item_id, values=values)
                if entry["project_id"] == select_project_id:
                    table.selection_set(item_id)
            status.config(text=f"{len(entries)} local projects")

        def selected_entry():
            selection = table.selection()
            return entries.get(selection[0]) if selection else None

        def save_current():
            try:
                self._save_editor_draft(schedule=False)
                path = save_library_project(self.project)
                self.storage_bytes = path.stat().st_size
                self._update_storage_info()
                refresh(self.project["project_id"])
                status.config(text=f"Saved current project · {path.stat().st_size / (1024 * 1024):.1f} MiB")
            except Exception as error:
                messagebox.showerror("Library save failed", str(error), parent=window)

        def open_selected(_event=None):
            entry = selected_entry()
            if not entry:
                return
            if entry["error"]:
                messagebox.showerror("Cannot open project", entry["error"], parent=window)
                return
            try:
                self._save_editor_draft(schedule=False)
                save_library_project(self.project)
                project = load_project(entry["path"])
            except Exception as error:
                messagebox.showerror("Project switch failed", str(error), parent=window)
                return
            self._install_project(project, entry["size_bytes"])
            window.destroy()

        def duplicate_selected():
            entry = selected_entry()
            if not entry:
                return
            if entry["error"]:
                messagebox.showerror("Cannot duplicate project", entry["error"], parent=window)
                return
            try:
                duplicate = duplicate_project(load_project(entry["path"]))
                save_library_project(duplicate)
                refresh(duplicate["project_id"])
                status.config(text=f"Created {duplicate['metadata']['family']!r}")
            except Exception as error:
                messagebox.showerror("Project duplication failed", str(error), parent=window)

        def delete_selected():
            entry = selected_entry()
            if not entry:
                return
            if entry["error"]:
                messagebox.showerror(
                    "Cannot delete unreadable project",
                    "Restore or inspect its file manually. No file was removed.",
                    parent=window,
                )
                return
            if entry["project_id"] == self.project["project_id"]:
                messagebox.showinfo(
                    "Project is open",
                    "Save or switch to another project before deleting this library entry.",
                    parent=window,
                )
                return
            if not messagebox.askyesno(
                "Delete project",
                f"Delete {entry['family']!r} from the local library? Inkform creates a full ZIP backup first.",
                parent=window,
            ):
                return
            try:
                backup_path = delete_library_project(entry["project_id"])
                refresh()
                status.config(text=f"Deleted project · backup saved to {backup_path}")
            except Exception as error:
                messagebox.showerror("Project deletion failed", str(error), parent=window)

        actions = ttk.Frame(window, padding=8)
        actions.pack(fill="x")
        ttk.Button(actions, text="Save current", command=save_current).pack(side="left", padx=3)
        ttk.Button(actions, text="Open selected", command=open_selected).pack(side="left", padx=3)
        ttk.Button(actions, text="Duplicate selected", command=duplicate_selected).pack(side="left", padx=3)
        ttk.Button(actions, text="Delete selected", command=delete_selected).pack(side="left", padx=3)
        ttk.Button(actions, text="Close", command=window.destroy).pack(side="right", padx=3)
        table.bind("<Double-1>", open_selected)
        try:
            refresh(self.project["project_id"])
        except Exception as error:
            messagebox.showerror("Project library failed", str(error), parent=window)
        window.transient(self.root)

    def show_glyph_library(self):
        window = tk.Toplevel(self.root)
        window.title("Glyph library")
        window.geometry("700x430")
        controls = ttk.Frame(window, padding=8)
        controls.pack(fill="x")
        pack = tk.StringVar(value=self.character_pack.get())
        status_filter = tk.StringVar(value="All characters")
        ttk.Label(controls, text="Character set").pack(side="left")
        pack_box = ttk.Combobox(
            controls, textvariable=pack,
            values=("All sets", *CHARACTER_PACKS), state="readonly", width=16,
        )
        pack_box.pack(side="left", padx=4)
        ttk.Label(controls, text="Filter").pack(side="left", padx=(8, 0))
        filter_box = ttk.Combobox(
            controls, textvariable=status_filter,
            values=(
                "All characters", "Missing", "Completed", "Needs review",
                "Multiple variants", "Available slots",
            ),
            state="readonly", width=20,
        )
        filter_box.pack(side="left", padx=4)
        columns = ("character", "codepoint", "variants", "status", "source", "export")
        table = ttk.Treeview(window, columns=columns, show="headings", height=15)
        for key, label, width in (
            ("character", "Character", 80),
            ("codepoint", "Unicode", 100),
            ("variants", "Variants", 90),
            ("status", "Review", 100),
            ("source", "Input method", 130),
            ("export", "Export", 80),
        ):
            table.heading(key, text=label)
            table.column(key, width=width, anchor="w")
        table.pack(fill="both", expand=True, padx=10)
        character_by_row = {}

        def refresh(_event=None):
            table.delete(*table.get_children())
            character_by_row.clear()
            pack_name = None if pack.get() == "All sets" else pack.get()
            for index, row in enumerate(
                glyph_library_rows(self.project, pack_name, status_filter.get())
            ):
                item = str(index)
                character_by_row[item] = row["character"]
                variants = f"{row['variant_count']}/{MAX_VARIANTS_PER_CHARACTER}"
                review = "Review" if row["needs_review"] else "—"
                source = ", ".join(row["sources"]) or "—"
                export = "Included" if row["export_included"] else "—"
                table.insert(
                    "", "end", iid=item,
                    values=(row["character"], row["codepoint"], variants, review, source, export),
                )

        def open_glyph(_event=None):
            selection = table.selection()
            if not selection:
                return
            self.character.set(character_by_row[selection[0]])
            self._refresh()
            window.destroy()

        pack_box.bind("<<ComboboxSelected>>", refresh)
        filter_box.bind("<<ComboboxSelected>>", refresh)
        table.bind("<Double-1>", open_glyph)
        ttk.Button(controls, text="Open selected", command=open_glyph).pack(side="right")
        refresh()
        window.transient(self.root)

    def new(self):
        if messagebox.askyesno("New project", "Start a new project? Unsaved edits will be lost."):
            name = simpledialog.askstring("Project name", "Font family name:", initialvalue="Untitled handwriting")
            if name:
                self._install_project(new_project(name))

    def open(self):
        path = filedialog.askopenfilename(filetypes=[("Inkform project", "*.json")])
        if path:
            try:
                self._install_project(load_project(path), Path(path).stat().st_size)
            except Exception as error:
                messagebox.showerror("Open failed", str(error))

    def save(self):
        path = filedialog.asksaveasfilename(defaultextension=".json", filetypes=[("Inkform project", "*.json")])
        if path:
            self._save_editor_draft(schedule=False)
            try:
                save_project(self.project, path)
            except Exception as error:
                messagebox.showerror("Save failed", str(error), parent=self.root)
                return
            self.storage_bytes = Path(path).stat().st_size
            self._update_storage_info()
            self._schedule_autosave()

    def backup(self):
        path = filedialog.asksaveasfilename(defaultextension=".inkform", filetypes=[("Inkform backup", "*.inkform")])
        if path:
            try:
                backup_project(self.project, path)
            except Exception as error:
                messagebox.showerror("Backup failed", str(error), parent=self.root)

    def restore(self):
        path = filedialog.askopenfilename(filetypes=[("Inkform backup", "*.inkform")])
        if path:
            try:
                self._install_project(restore_backup(path))
            except Exception as error:
                messagebox.showerror("Restore failed", str(error))

    def template(self):
        characters = simpledialog.askstring("Template", "Characters to include:", initialvalue="ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789ñÑ₱")
        if not characters:
            return
        sample_count = simpledialog.askinteger(
            "Template variants", "Samples per character (1–5):",
            minvalue=1, maxvalue=MAX_VARIANTS_PER_CHARACTER, initialvalue=3,
        )
        if sample_count is None:
            return
        paper = simpledialog.askstring("Paper size", "Enter A4 or Letter:", initialvalue="A4")
        if paper is None:
            return
        paper = paper.strip().title()
        if paper not in {"A4", "Letter"}:
            messagebox.showerror("Invalid paper size", "Choose A4 or Letter.")
            return
        path = filedialog.asksaveasfilename(defaultextension=".pdf", filetypes=[("PDF template", "*.pdf")])
        if path:
            manifest = create_template(
                list(characters), path, project_id=self.project["project_id"],
                variants_per_character=sample_count, paper=paper,
            )
            self.project["template_manifests"].append(manifest)
            self._schedule_autosave()
            messagebox.showinfo("Template created", f"Saved printable template:\n{path}\n\nSave project to retain its page mapping.")

    def import_scan(self):
        char = simpledialog.askstring("Import scan", "Character represented by this cropped image:")
        if not char:
            return
        try:
            char = resolve_unicode_character(char)
        except ValueError as error:
            messagebox.showerror("Invalid character", str(error), parent=self.root)
            return
        path = filedialog.askopenfilename(filetypes=[("Image files", "*.png *.jpg *.jpeg *.webp")])
        if not path:
            return
        project_id = self.project["project_id"]

        def process(progress, cancelled):
            return prepare_scanned_image(
                path, progress=progress, cancelled=cancelled,
            )

        def install(scanned_data):
            if self.project["project_id"] != project_id:
                messagebox.showerror(
                    "Import cancelled",
                    "Project changed while scan was processing. No variant was added.",
                    parent=self.root,
                )
                return
            try:
                add_scanned_image_data(self.project, char, scanned_data)
                self.character.set(char)
                self._refresh()
                self._schedule_autosave()
            except Exception as error:
                messagebox.showerror("Import failed", str(error), parent=self.root)

        self._start_scan_task("Import scanned glyph", process, install)

    def review_template_page(self):
        manifests = self.project.get("template_manifests", [])
        if not manifests:
            messagebox.showerror("No template manifest", "Generate a printable template and save this project first.")
            return
        source = filedialog.askopenfilename(
            filetypes=[("Scan pages", "*.pdf *.png *.jpg *.jpeg *.webp")]
        )
        if not source:
            return
        manifest_index = simpledialog.askinteger(
            "Choose template", f"Template number (1–{len(manifests)}):",
            minvalue=1, maxvalue=len(manifests), initialvalue=1,
        )
        if manifest_index is None:
            return
        manifest = deepcopy(manifests[manifest_index - 1])
        page_image_number = simpledialog.askinteger(
            "Scan page", "Page number in selected scan file:",
            minvalue=1, initialvalue=1,
        )
        if page_image_number is None:
            return
        template_page_number = simpledialog.askinteger(
            "Template page mapping",
            f"Which template page is this scan? 1–{len(manifest['page_ids'])}.",
            minvalue=1, maxvalue=len(manifest["page_ids"]), initialvalue=1,
        )
        if template_page_number is None:
            return
        project_id = self.project["project_id"]

        def show_review(page, candidates, source_markers):
            if self.project["project_id"] != project_id:
                messagebox.showerror(
                    "Review cancelled",
                    "Project changed while scan was processing. No samples were imported.",
                    parent=self.root,
                )
                return
            self._show_template_review(
                page, candidates, manifest, template_page_number, source_markers,
            )

        def extract_page(page, source_markers):
            def process(progress, cancelled):
                candidates = extract_template_page(
                    page, manifest, template_page_number,
                    source_markers=source_markers,
                    progress=progress, cancelled=cancelled,
                )
                return candidates

            self._start_scan_task(
                "Extract template cells",
                process,
                lambda candidates: show_review(page, candidates, source_markers),
            )

        def render_and_extract(progress, cancelled):
            page = render_scan_page(
                source, page_image_number,
                progress=lambda percent, message:
                    progress(round(percent * 0.3), message),
                cancelled=cancelled,
            )
            try:
                candidates = extract_template_page(
                    page, manifest, template_page_number,
                    progress=lambda percent, message:
                        progress(30 + round(percent * 0.7), message),
                    cancelled=cancelled,
                )
            except ValueError as error:
                return page, None, str(error)
            return page, candidates, None

        def rendered(result):
            page, candidates, error = result
            if error is None:
                show_review(page, candidates, None)
                return
            if not messagebox.askyesno(
                "Automatic registration failed",
                f"{error}\n\nSelect the four page registration markers manually?",
                parent=self.root,
            ):
                return
            markers = self._pick_page_markers(page)
            if markers is not None:
                extract_page(page, markers)

        self._start_scan_task(
            "Render and extract scan page",
            render_and_extract,
            rendered,
        )

    def _show_template_review(
        self, page, candidates, manifest, template_page_number, manual_markers,
    ):
        window = tk.Toplevel(self.root)
        window.title("Review extracted handwriting")
        window.geometry("800x620")
        ttk.Label(
            window,
            text="Inspect each crop. Correct character labels and deselect invalid or empty samples.",
            wraplength=760,
        ).pack(fill="x", padx=10, pady=8)
        threshold_value = tk.DoubleVar(value=180)
        threshold_row = ttk.Frame(window)
        threshold_row.pack(fill="x", padx=10)
        ttk.Label(threshold_row, text="Threshold").pack(side="left")
        ttk.Scale(
            threshold_row, from_=80, to=240, variable=threshold_value,
            orient="horizontal",
        ).pack(side="left", fill="x", expand=True, padx=8)
        outer = ttk.Frame(window)
        outer.pack(fill="both", expand=True, padx=8)
        canvas = tk.Canvas(outer)
        scrollbar = ttk.Scrollbar(outer, orient="vertical", command=canvas.yview)
        rows = ttk.Frame(canvas)
        rows.bind("<Configure>", lambda _event: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.create_window((0, 0), window=rows, anchor="nw")
        canvas.configure(yscrollcommand=scrollbar.set)
        canvas.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")
        review_state = []
        preview_refs = []
        for candidate in candidates:
            row = ttk.Frame(rows, padding=5)
            row.pack(fill="x", pady=2)
            accepted = tk.BooleanVar(value=not candidate["warnings"])
            ttk.Checkbutton(row, variable=accepted).pack(side="left")
            thumbnail = candidate["preview"].copy()
            thumbnail.thumbnail((88, 88))
            preview = ImageTk.PhotoImage(thumbnail, master=self.root)
            preview_refs.append(preview)
            preview_label = ttk.Label(row, image=preview)
            preview_label.pack(side="left", padx=5)
            char = tk.StringVar(value=candidate["character"])
            ttk.Entry(row, textvariable=char, width=5).pack(side="left", padx=6)
            warning = "; ".join(candidate["warnings"]) or "No quality warning"
            warning_label = ttk.Label(
                row, text=f"Variant {candidate['variant']} · heuristic {candidate['quality']:.2f} · {warning}",
                wraplength=510,
            )
            warning_label.pack(side="left", padx=6)
            ttk.Button(
                row, text="Adjust crop",
                command=lambda item=candidate, label=preview_label, warning=warning_label, selected=accepted:
                    self._adjust_candidate_crop(item, label, threshold_value, warning, selected),
            ).pack(side="right")
            review_state.append((candidate, accepted, char, warning_label, preview_label))

        def rescan_threshold():
            threshold = round(threshold_value.get())
            review_crops = [
                candidate.get("review_crop_box") for candidate, *_rest in review_state
            ]

            def process(progress, cancelled):
                refreshed = extract_template_page(
                    page, manifest, template_page_number,
                    threshold=threshold, source_markers=manual_markers,
                    progress=progress, cancelled=cancelled,
                )
                for new_candidate, crop_box in zip(refreshed, review_crops):
                    if crop_box:
                        strokes, warnings, quality = trace_scan_crop(
                            new_candidate["source_image"], tuple(crop_box),
                            threshold=threshold,
                        )
                        new_candidate["strokes"] = strokes
                        new_candidate["warnings"] = warnings
                        new_candidate["quality"] = quality
                        new_candidate["review_crop_box"] = crop_box
                        new_candidate["preview"] = new_candidate["source_image"].crop(
                            tuple(crop_box),
                        )
                return refreshed

            def update_rows(refreshed):
                for (candidate, accepted, _char_var, warning_label, preview_label), new_candidate in zip(review_state, refreshed):
                    candidate["source_image"] = new_candidate["source_image"]
                    candidate["preview"] = new_candidate["preview"]
                    candidate.update({
                        key: new_candidate[key]
                        for key in ("strokes", "warnings", "quality")
                    })
                    if new_candidate.get("review_crop_box"):
                        candidate["review_crop_box"] = new_candidate["review_crop_box"]
                    if not candidate["strokes"]:
                        accepted.set(False)
                    thumbnail = candidate["preview"].copy()
                    thumbnail.thumbnail((88, 88))
                    photo = ImageTk.PhotoImage(thumbnail, master=self.root)
                    preview_refs.append(photo)
                    preview_label.configure(image=photo)
                    preview_label.image = photo
                    warning = "; ".join(candidate["warnings"]) or "No quality warning"
                    warning_label.config(
                        text=f"Variant {candidate['variant']} · heuristic {candidate['quality']:.2f} · {warning}"
                    )

            self._start_scan_task("Rescan template cells", process, update_rows)

        def adjust_corners():
            nonlocal manual_markers
            picked = self._pick_page_markers(page)
            if picked is not None:
                manual_markers = picked
                rescan_threshold()

        def import_selected():
            imported = skipped = 0
            for candidate, accepted, char_var, _warning_label, _preview_label in review_state:
                if not accepted.get():
                    skipped += 1
                    continue
                character = unicodedata.normalize("NFC", char_var.get())
                if len(character) != 1:
                    messagebox.showerror("Invalid assignment", "Each reviewed cell needs one Unicode character.")
                    return
                candidate["character"] = character
                variants = self.project.get("characters", {}).get(character, {}).get("variants", [])
                replacement = None
                if len(variants) >= MAX_VARIANTS_PER_CHARACTER:
                    ids = "\n".join(item["id"] for item in variants)
                    choice = simpledialog.askstring(
                        "Variant limit reached",
                        f"{character!r} already has five variants. Enter an existing variant ID to replace, or Cancel to skip:\n{ids}",
                        parent=window,
                    )
                    if choice is None:
                        skipped += 1
                        continue
                    replacement = next(
                        (item["id"] for item in variants if item["id"].startswith(choice.strip())),
                        None,
                    )
                    if replacement is None:
                        messagebox.showerror("Unknown variant", "No existing variant matches that ID.")
                        return
                try:
                    import_template_candidate(self.project, candidate, replacement)
                except Exception as error:
                    messagebox.showerror("Import failed", str(error))
                    return
                imported += 1
            self._refresh()
            window.destroy()
            messagebox.showinfo("Review complete", f"Imported or replaced {imported} samples; skipped {skipped}.")

        actions = ttk.Frame(window)
        actions.pack(pady=8)
        ttk.Button(actions, text="Adjust page corners", command=adjust_corners).pack(side="left", padx=5)
        ttk.Button(actions, text="Rescan threshold", command=rescan_threshold).pack(side="left", padx=5)
        ttk.Button(actions, text="Import selected samples", command=import_selected).pack(side="left", padx=5)
        window._preview_refs = preview_refs

    def _pick_page_markers(self, image):
        picker = tk.Toplevel(self.root)
        picker.title("Select registration markers")
        ttk.Label(
            picker,
            text="Click marker centers in template order: smallest, second-smallest, second-largest, largest.",
        ).pack(padx=8, pady=6)
        scale = min(850 / image.width, 650 / image.height, 1.0)
        display = image.resize((round(image.width * scale), round(image.height * scale)))
        photo = ImageTk.PhotoImage(display, master=self.root)
        canvas = tk.Canvas(picker, width=display.width, height=display.height)
        canvas.pack(padx=8, pady=5)
        canvas.create_image(0, 0, image=photo, anchor="nw")
        canvas.image = photo
        points = []
        result = []

        def click(event):
            if len(points) >= 4:
                return
            points.append([event.x / scale, event.y / scale])
            radius = 8
            canvas.create_oval(
                event.x - radius, event.y - radius, event.x + radius, event.y + radius,
                outline="red", width=3,
            )
            canvas.create_text(event.x, event.y, text=str(len(points)), fill="red")
            status.config(text=f"{len(points)}/4 markers selected")

        canvas.bind("<Button-1>", click)
        status = ttk.Label(picker, text="0/4 markers selected")
        status.pack()
        controls = ttk.Frame(picker)
        controls.pack(pady=6)

        def accept():
            if len(points) != 4:
                messagebox.showerror("Four markers required", "Select all four marker centers.", parent=picker)
                return
            result.extend(points)
            picker.destroy()

        def clear():
            points.clear()
            canvas.delete("all")
            canvas.create_image(0, 0, image=photo, anchor="nw")
            status.config(text="0/4 markers selected")

        ttk.Button(controls, text="Clear points", command=clear).pack(side="left", padx=4)
        ttk.Button(controls, text="Use these points", command=accept).pack(side="left", padx=4)
        picker.transient(self.root)
        picker.grab_set()
        self.root.wait_window(picker)
        return result or None

    def _start_scan_task(self, title, task, on_complete):
        if self.scan_thread is not None:
            messagebox.showinfo(
                "Scan processing running",
                "Wait for or cancel current scan processing first.",
                parent=self.root,
            )
            return
        cancel_event = threading.Event()
        messages = queue.Queue()
        self.scan_cancel = cancel_event
        self.scan_messages = messages
        dialog = tk.Toplevel(self.root)
        dialog.title(title)
        dialog.geometry("380x120")
        dialog.transient(self.root)
        self.scan_dialog = dialog
        self.scan_message = tk.StringVar(value="Starting scan processing")
        ttk.Label(dialog, textvariable=self.scan_message, padding=8).pack(fill="x")
        self.scan_bar = ttk.Progressbar(dialog, maximum=100, mode="determinate")
        self.scan_bar.pack(fill="x", padx=10, pady=4)
        self.scan_cancel_button = ttk.Button(
            dialog, text="Cancel", command=self._cancel_scan_task,
        )
        self.scan_cancel_button.pack(pady=6)
        dialog.protocol("WM_DELETE_WINDOW", self._cancel_scan_task)

        def report(percent, message):
            messages.put(("progress", (percent, message)))

        def run():
            try:
                result = task(report, cancel_event.is_set)
            except ScanProcessingCancelled:
                messages.put(("cancelled", None))
            except Exception as error:
                messages.put(("failed", str(error)))
            else:
                messages.put(("complete", result))

        self.scan_thread = threading.Thread(target=run, daemon=True)
        self.scan_thread.start()
        self.scan_poll_job = self.root.after(80, lambda: self._poll_scan_task(on_complete))

    def _cancel_scan_task(self):
        if self.scan_cancel:
            self.scan_cancel.set()
            if self.scan_dialog and self.scan_dialog.winfo_exists():
                self.scan_message.set("Cancelling scan processing…")
                self.scan_cancel_button.configure(state="disabled")

    def _poll_scan_task(self, on_complete):
        self.scan_poll_job = None
        if not self.scan_messages:
            return
        result = None
        while True:
            try:
                kind, payload = self.scan_messages.get_nowait()
            except queue.Empty:
                break
            if kind == "progress":
                percent, message = payload
                if self.scan_dialog and self.scan_dialog.winfo_exists():
                    self.scan_bar.configure(value=percent)
                    self.scan_message.set(message)
            else:
                result = (kind, payload)
        if result is None:
            self.scan_poll_job = self.root.after(
                80, lambda: self._poll_scan_task(on_complete),
            )
            return

        kind, payload = result
        if self.scan_dialog and self.scan_dialog.winfo_exists():
            self.scan_dialog.destroy()
        self.scan_dialog = None
        self.scan_thread = None
        if kind == "complete":
            on_complete(payload)
        elif kind == "cancelled":
            self.status.config(text="Scan processing cancelled")
        else:
            self.status.config(text="Scan processing failed")
            messagebox.showerror("Scan processing failed", payload, parent=self.root)

    def export(self, outline):
        path = filedialog.asksaveasfilename(defaultextension=f".{outline}", filetypes=[(outline.upper(), f"*.{outline}")])
        if not path:
            return
        if self.export_thread and self.export_thread.is_alive():
            messagebox.showinfo(
                "Export running", "Only one font export can run at a time.",
                parent=self.root,
            )
            return
        try:
            self._save_editor_draft(schedule=False)
            project = deepcopy(self.project)
            validate_project(project)
        except Exception as error:
            messagebox.showerror("Export failed", str(error), parent=self.root)
            return

        self.export_cancel = threading.Event()
        self.export_messages = queue.Queue()
        self.export_output_path = path
        dialog = tk.Toplevel(self.root)
        dialog.title("Export font")
        dialog.geometry("360x120")
        dialog.transient(self.root)
        self.export_dialog = dialog
        self.export_message = tk.StringVar(value="Starting export")
        ttk.Label(dialog, textvariable=self.export_message, padding=8).pack(fill="x")
        self.export_bar = ttk.Progressbar(dialog, maximum=100, mode="determinate")
        self.export_bar.pack(fill="x", padx=10, pady=4)
        self.export_cancel_button = ttk.Button(
            dialog, text="Cancel", command=self._cancel_export,
        )
        self.export_cancel_button.pack(pady=6)
        dialog.protocol("WM_DELETE_WINDOW", self._cancel_export)

        def report(percent, message):
            self.export_messages.put(("progress", (percent, message)))

        def run_export():
            try:
                export_font(
                    project, path, outline, progress=report,
                    cancelled=self.export_cancel.is_set,
                )
            except ExportCancelled:
                self.export_messages.put(("cancelled", None))
            except Exception as error:
                self.export_messages.put(("failed", str(error)))
            else:
                self.export_messages.put(("complete", None))

        self.export_thread = threading.Thread(target=run_export, daemon=True)
        self.export_thread.start()
        self.export_poll_job = self.root.after(80, self._poll_export)

    def _cancel_export(self):
        if self.export_cancel:
            self.export_cancel.set()
            if self.export_dialog and self.export_dialog.winfo_exists():
                self.export_message.set("Cancelling export…")
                self.export_cancel_button.configure(state="disabled")

    def _poll_export(self):
        self.export_poll_job = None
        if not self.export_messages:
            return
        result = None
        while True:
            try:
                kind, payload = self.export_messages.get_nowait()
            except queue.Empty:
                break
            if kind == "progress":
                percent, message = payload
                if self.export_dialog and self.export_dialog.winfo_exists():
                    self.export_bar.configure(value=percent)
                    self.export_message.set(message)
            else:
                result = (kind, payload)
        if result is None:
            self.export_poll_job = self.root.after(80, self._poll_export)
            return

        kind, payload = result
        if self.export_dialog and self.export_dialog.winfo_exists():
            self.export_dialog.destroy()
        self.export_dialog = None
        self.export_thread = None
        if kind == "complete":
            self.status.config(text="Font export complete")
            messagebox.showinfo(
                "Export complete",
                f"Saved font:\n{self.export_output_path}",
                parent=self.root,
            )
        elif kind == "cancelled":
            self.status.config(text="Font export cancelled")
        else:
            self.status.config(text="Font export failed")
            messagebox.showerror("Export failed", payload, parent=self.root)


def main():
    root = tk.Tk()
    InkformApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()

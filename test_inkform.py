import os
import socket
import tempfile
import threading
import unittest
import base64
import json
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

from PIL import Image, ImageDraw, ImageFilter

from inkform import (
    MAX_VARIANTS_PER_CHARACTER,
    CHARACTER_PACKS,
    ExportCancelled,
    ScanProcessingCancelled,
    add_variant,
    backup_project,
    autosave_path,
    load_autosave,
    migrate_project,
    create_template,
    characters_for_pack,
    delete_library_project,
    duplicate_project,
    detect_registration_markers,
    duplicate_variant,
    glyph_library_rows,
    import_scanned_image,
    import_template_candidate,
    load_project,
    list_library_projects,
    new_project,
    reorder_variant,
    replace_variant,
    restore_backup,
    save_project,
    set_default_variant,
    set_scanned_variant_crop,
    set_variant_included,
    scanned_variant_components,
    scanned_variant_image,
    set_variant_metrics,
    set_kerning_pair,
    set_variant_transform,
    transform_glyph_strokes,
    normalize_pressure,
    _draw_strokes,
    _kerning_feature_rules,
    extract_template_page,
    export_font,
    rectify_template_page,
    render_scan_page,
    retrace_scanned_variant,
    resolve_unicode_character,
    save_autosave,
    save_library_project,
    StrokeHistory,
    validate_project,
    _solve_linear_system,
)


class InkformTests(unittest.TestCase):
    def test_shared_browser_schema_fixture_is_valid_for_desktop_model(self):
        fixture_path = Path(__file__).parent / "examples" / "shared_schema_v7_project.json"
        project = migrate_project(json.loads(fixture_path.read_text(encoding="utf-8")))
        self.assertEqual(project["schema_version"], 7)
        self.assertEqual(project["characters"]["A"]["variants"][0]["transform"]["scale_x"], 1.1)
        self.assertEqual(
            scanned_variant_image(
                project, "A", "eac7fd86-e058-4b4f-8c9b-8150d34bb43c",
            ).size,
            (2, 2),
        )
        self.assertEqual(project["kerning_pairs"][0]["value"], -45)

    def test_character_packs_and_unicode_name_resolution(self):
        basic = characters_for_pack("Basic Latin")
        self.assertTrue(set("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789!@#$%^&*()") <= set(basic))
        filipino = characters_for_pack("Filipino")
        self.assertTrue({"Ñ", "ñ", "₱"} <= set(filipino))
        extended = characters_for_pack("Extended Latin")
        self.assertTrue({"Æ", "æ", "Œ", "œ", "Š", "š", "ß"} <= set(extended))
        self.assertEqual(
            set(CHARACTER_PACKS),
            {"Basic Latin", "Filipino", "Extended Latin", "Symbols"},
        )
        self.assertEqual(resolve_unicode_character("U+1F600"), "😀")
        self.assertEqual(resolve_unicode_character("PESO SIGN"), "₱")
        with self.assertRaisesRegex(ValueError, "scalar"):
            resolve_unicode_character("U+D800")

    def test_variant_limit_is_enforced_and_default_is_stable(self):
        project = new_project()
        self.assertEqual(project["metadata"]["version"], "1.000")
        self.assertEqual(project["metadata"]["copyright"], "")
        self.assertEqual(project["metadata"]["license"], "")
        for _ in range(MAX_VARIANTS_PER_CHARACTER):
            add_variant(project, "ñ", [[[0.1, 0.2], [0.8, 0.8]]])
        with self.assertRaisesRegex(ValueError, "Maximum of 5"):
            add_variant(project, "ñ", [])
        self.assertEqual(project["characters"]["ñ"]["default_variant_id"],
                         project["characters"]["ñ"]["variants"][0]["id"])

    def test_nfd_input_is_stored_as_nfc_and_supplementary_codepoint_is_valid(self):
        project = new_project()
        add_variant(project, "n\u0303", [[[0.1, 0.1], [0.9, 0.9]]])
        add_variant(project, "😀", [[[0.1, 0.1], [0.9, 0.9]]])
        self.assertIn("ñ", project["characters"])
        self.assertIn("😀", project["characters"])

    def test_project_and_variant_input_reject_surrogate_codepoints(self):
        project = new_project()
        with self.assertRaisesRegex(ValueError, "scalar"):
            add_variant(project, "\ud800", [])
        for field, value in (
            ("characters", {"\udfff": {"variants": []}}),
            ("editor_drafts", {"\ud800": {"strokes": []}}),
            ("active_character", "\udfff"),
        ):
            invalid = new_project()
            invalid[field] = value
            with self.assertRaises(ValueError):
                validate_project(invalid)

    def test_project_save_and_backup_restore(self):
        project = new_project("Test")
        add_variant(project, "₱", [[[0.2, 0.2], [0.8, 0.8]]])
        with tempfile.TemporaryDirectory() as directory:
            project_path = Path(directory) / "project.json"
            backup_path = Path(directory) / "backup.zip"
            save_project(project, project_path)
            backup_project(project, backup_path)
            self.assertEqual(load_project(project_path), restore_backup(backup_path))
            self.assertEqual(list(project_path.parent.glob("*.tmp")), [])

    def test_local_project_library_save_duplicate_and_backup_before_delete(self):
        project = new_project("Original")
        project["template_manifests"].append({"template_id": "template-1"})
        add_variant(project, "ñ", [[[0.1, 0.2], [0.8, 0.9]]])
        with tempfile.TemporaryDirectory() as directory:
            original_path = save_library_project(project, directory)
            self.assertTrue(original_path.is_file())
            duplicate = duplicate_project(project, "Second copy")
            self.assertNotEqual(duplicate["project_id"], project["project_id"])
            self.assertEqual(duplicate["metadata"]["family"], "Second copy")
            self.assertEqual(duplicate["template_manifests"][0]["project_id"], duplicate["project_id"])
            self.assertEqual(duplicate["characters"], project["characters"])
            save_library_project(duplicate, directory)
            self.assertEqual(len(list_library_projects(directory)), 2)

            with patch("inkform.backup_project", side_effect=OSError("backup disk full")):
                with self.assertRaisesRegex(OSError, "backup disk full"):
                    delete_library_project(duplicate["project_id"], directory)
            self.assertEqual(len(list_library_projects(directory)), 2)

            backup_path = delete_library_project(duplicate["project_id"], directory)
            self.assertTrue(backup_path.is_file())
            self.assertEqual(restore_backup(backup_path), duplicate)
            entries = list_library_projects(directory)
            self.assertEqual([entry["project_id"] for entry in entries], [project["project_id"]])
            with self.assertRaisesRegex(FileNotFoundError, "not in the local library"):
                delete_library_project(duplicate["project_id"], directory)

    def test_library_keeps_malformed_project_visible_and_duplicate_is_independent(self):
        project = new_project("Kept")
        with tempfile.TemporaryDirectory() as directory:
            save_library_project(project, directory)
            invalid = Path(directory) / "broken.json"
            invalid.write_text("{", encoding="utf-8")
            entries = list_library_projects(directory)
            self.assertEqual(len(entries), 2)
            self.assertEqual(sum(entry["error"] is not None for entry in entries), 1)
            duplicate = duplicate_project(project)
            duplicate["metadata"]["family"] = "Changed"
            self.assertEqual(project["metadata"]["family"], "Kept")

    def test_glyph_library_filters_report_completion_review_and_variant_slots(self):
        project = new_project()
        included = add_variant(project, "a", [[[0.1, 0.2], [0.8, 0.9]]])
        second = duplicate_variant(project, "a", included)
        set_variant_included(project, "a", second, False)
        for _ in range(3):
            duplicate_variant(project, "a", included)
        add_variant(project, "ñ", [[[0.1, 0.2], [0.8, 0.9]]], source="scanned")

        rows = {
            row["character"]: row
            for row in glyph_library_rows(project, "Extended Latin")
        }
        self.assertEqual(rows["a"]["variant_count"], 5)
        self.assertTrue(rows["a"]["needs_review"])
        self.assertEqual(rows["a"]["sources"], ("drawn",))
        self.assertTrue(rows["a"]["export_included"])
        self.assertEqual(rows["ñ"]["sources"], ("scanned",))

        missing = glyph_library_rows(project, "Extended Latin", "Missing")
        self.assertTrue(missing)
        self.assertNotIn("a", {row["character"] for row in missing})
        completed = glyph_library_rows(project, "Extended Latin", "Completed")
        self.assertIn("a", {row["character"] for row in completed})
        review = glyph_library_rows(project, "Extended Latin", "Needs review")
        self.assertEqual([row["character"] for row in review], ["a"])
        multi = glyph_library_rows(project, "Extended Latin", "Multiple variants")
        self.assertEqual([row["character"] for row in multi], ["a"])
        slots = glyph_library_rows(project, "Extended Latin", "Available slots")
        self.assertNotIn("a", {row["character"] for row in slots})
        with self.assertRaisesRegex(ValueError, "Unknown glyph filter"):
            glyph_library_rows(project, "Extended Latin", "Unknown")

    def test_schema_v1_and_v2_projects_migrate_without_mutating_source(self):
        old = {
            "schema_version": 1, "project_id": "legacy",
            "metadata": {"family": "Legacy"},
            "characters": {
                "a": {
                    "default_variant_id": "v1",
                    "variants": [{"id": "v1", "source": "drawn", "strokes": []}],
                },
            },
        }
        migrated = migrate_project(old)
        self.assertEqual(migrated["schema_version"], 7)
        self.assertEqual(migrated["metadata"]["version"], "1.000")
        self.assertEqual(migrated["metadata"]["copyright"], "")
        self.assertEqual(migrated["metadata"]["license"], "")
        v7_without_font_metadata = dict(migrated, metadata={"family": "Legacy"})
        normalized = migrate_project(v7_without_font_metadata)
        self.assertEqual(normalized["metadata"]["version"], "1.000")
        self.assertEqual(migrated["characters"]["a"]["variants"][0]["advance_width"], 800)
        self.assertEqual(migrated["characters"]["a"]["variants"][0]["right_bearing"], 50)
        self.assertEqual(
            migrated["characters"]["a"]["variants"][0]["transform"]["scale_x"],
            1.0,
        )
        self.assertEqual(migrated["editor_drafts"], {})
        self.assertNotIn("style", old["metadata"])
        version_two = dict(migrated, schema_version=2)
        version_two.pop("editor_drafts")
        version_two.pop("active_character")
        self.assertEqual(migrate_project(version_two)["editor_drafts"], {})
        version_three = dict(migrated, schema_version=3, editor_draft={
            "character": "ñ", "variant_id": None, "strokes": [],
        })
        version_three.pop("editor_drafts")
        version_three.pop("active_character")
        self.assertEqual(migrate_project(version_three)["active_character"], "ñ")
        version_four = dict(migrated, schema_version=4)
        version_four["characters"] = {
            character: {
                **record,
                "variants": [
                    {key: value for key, value in variant.items() if key != "review_crop_box"}
                    for variant in record["variants"]
                ],
            }
            for character, record in migrated["characters"].items()
        }
        self.assertIsNone(migrate_project(version_four)["characters"]["a"]["variants"][0]["review_crop_box"])
        with self.assertRaisesRegex(ValueError, "schema"):
            migrate_project(dict(migrated, schema_version=99))

    def test_autosave_is_atomic_and_recoverable(self):
        project = new_project("Autosave")
        project["editor_drafts"]["ñ"] = {
            "variant_id": None,
            "strokes": [[[0.1, 0.2], [0.8, 0.9]]],
        }
        project["active_character"] = "ñ"
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "nested" / "autosave.json"
            save_autosave(project, path)
            self.assertEqual(load_autosave(path), project)
            save_autosave(project, path)
            self.assertEqual(list(path.parent.glob("*.tmp")), [])

    def test_autosave_path_uses_each_platform_application_data_location(self):
        home = Path("/compat-home")
        with (
            patch("inkform.platform.system", return_value="Windows"),
            patch.dict(os.environ, {"APPDATA": "/compat-roaming"}),
        ):
            self.assertEqual(
                autosave_path(),
                Path("/compat-roaming") / "Meletiq Inkform" / "autosave.json",
            )
        with (
            patch("inkform.platform.system", return_value="Darwin"),
            patch("pathlib.Path.home", return_value=home),
        ):
            self.assertEqual(
                autosave_path(),
                home / "Library" / "Application Support"
                / "Meletiq Inkform" / "autosave.json",
            )
        with (
            patch("inkform.platform.system", return_value="Linux"),
            patch.dict(os.environ, {"XDG_DATA_HOME": "/compat-xdg"}),
        ):
            self.assertEqual(
                autosave_path(),
                Path("/compat-xdg") / "Meletiq Inkform" / "autosave.json",
            )

    def test_local_project_and_template_workflow_needs_no_network(self):
        project = new_project("Offline")
        add_variant(project, "a", [[[0.1, 0.2], [0.8, 0.9]]])
        with tempfile.TemporaryDirectory() as directory:
            project_path = Path(directory) / "offline.json"
            pdf_path = Path(directory) / "template.pdf"
            with (
                patch("socket.socket.connect", side_effect=AssertionError("network used")),
                patch("socket.create_connection", side_effect=AssertionError("network used")),
            ):
                save_project(project, project_path)
                self.assertEqual(load_project(project_path), project)
                create_template(["a"], pdf_path)
            self.assertTrue(pdf_path.is_file())

    def test_stroke_history_undo_redo_and_branching(self):
        history = StrokeHistory()
        first = [[[0.1, 0.2], [0.2, 0.3]]]
        second = first + [[[0.4, 0.5], [0.6, 0.7]]]
        history.commit(first)
        history.commit(second)
        self.assertEqual(history.undo(), first)
        self.assertEqual(history.redo(), second)
        self.assertEqual(history.undo(), first)
        history.commit([[[0.8, 0.9], [0.9, 1.0]]])
        self.assertFalse(history.can_redo)

    def test_scanned_variant_can_be_retraced_and_blank_result_keeps_original(self):
        path = Path(__file__).parent / "examples" / "scan_fixture_synthetic.png"
        project = new_project()
        identifier = import_scanned_image(project, "a", path)
        variant = project["characters"]["a"]["variants"][0]
        original_source = variant["source_image"]
        warnings, quality = retrace_scanned_variant(project, "a", identifier, threshold=120)
        self.assertTrue(variant["strokes"])
        self.assertIsInstance(quality, float)
        self.assertEqual(variant["source_image"], original_source)

        blank = Image.new("RGB", (32, 32), "white")
        buffer = BytesIO()
        blank.save(buffer, format="PNG")
        variant["source_image"] = base64.b64encode(buffer.getvalue()).decode("ascii")
        before = variant["strokes"]
        with self.assertRaisesRegex(ValueError, "original glyph was kept"):
            retrace_scanned_variant(project, "a", identifier)
        self.assertEqual(variant["strokes"], before)

    def test_scanned_components_can_be_selected_and_crop_is_editable(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "components.png"
            image = Image.new("RGB", (100, 60), "white")
            draw = ImageDraw.Draw(image)
            draw.rectangle((10, 20, 25, 35), fill="black")
            draw.rectangle((70, 15, 85, 30), fill="black")
            draw.rectangle((45, 20, 48, 23), fill=(128, 128, 128))
            image.save(source)
            project = new_project()
            identifier = import_scanned_image(project, "i", source)
            components = scanned_variant_components(project, "i", identifier)
            self.assertEqual(len(components), 3)
            self.assertEqual(len(scanned_variant_components(project, "i", identifier, threshold=100)), 3)
            set_scanned_variant_crop(project, "i", identifier, (0, 0, 50, 55))
            components = scanned_variant_components(project, "i", identifier)
            self.assertEqual(len(components), 2)
            self.assertEqual(len(scanned_variant_components(project, "i", identifier, threshold=100)), 2)
            path = Path(directory) / "project.json"
            save_project(project, path)
            project = load_project(path)
            variant = project["characters"]["i"]["variants"][0]
            self.assertEqual(variant["review_crop_box"], [0, 0, 50, 55])
            replace_variant(project, "i", identifier, variant["strokes"], "scanned")
            self.assertEqual(
                project["characters"]["i"]["variants"][0]["review_crop_box"],
                [0, 0, 50, 55],
            )
            with self.assertRaisesRegex(ValueError, "inside"):
                set_scanned_variant_crop(project, "i", identifier, (-1, 0, 40, 40))
            variant = project["characters"]["i"]["variants"][0]
            variant["source_image_box"] = [0, 0, 999999, 999999]
            with self.assertRaisesRegex(ValueError, "outside"):
                scanned_variant_components(project, "i", identifier)

    def test_scan_component_review_rejects_excessive_noise(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "noise.png"
            image = Image.new("RGB", (200, 200), "white")
            draw = ImageDraw.Draw(image)
            for y in range(1, 200, 3):
                for x in range(1, 200, 3):
                    draw.point((x, y), fill="black")
            image.save(source)
            project = new_project()
            identifier = import_scanned_image(project, "·", source)
            with self.assertRaisesRegex(ValueError, "More than 256 components"):
                scanned_variant_components(project, "·", identifier)

    def test_scan_component_review_scans_many_isolated_components_with_bounded_work(self):
        image = Image.new("L", (1600, 1000), 255)
        ink = bytearray(image.width * image.height)
        for component in range(257):
            x = 1 + (component % 400) * 4
            y = 1 + (component // 400) * 4
            ink[y * image.width + x] = 1
        project = new_project()
        identifier = add_variant(project, "·", [])
        variant = project["characters"]["·"]["variants"][0]
        variant["source"] = "scanned"
        variant["source_image"] = base64.b64encode(b"placeholder").decode("ascii")

        with patch("inkform._scanned_variant_image", return_value=image), patch(
            "inkform._local_ink_mask", return_value=(image, ink),
        ):
            with self.assertRaisesRegex(ValueError, "More than 256 components"):
                scanned_variant_components(project, "·", identifier)

    def test_scan_component_review_rejects_oversized_image_before_mask_processing(self):
        import struct
        import zlib

        def chunk(kind, data):
            body = kind + data
            return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body))

        png = (
            b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", struct.pack(">IIBBBBB", 5001, 4000, 8, 0, 0, 0, 0))
            + chunk(b"IEND", b"")
        )
        project = new_project()
        identifier = import_scanned_image(project, "·", Path(__file__).parent / "examples" / "scan_fixture_synthetic.png")
        variant = project["characters"]["·"]["variants"][0]
        variant["source_image"] = base64.b64encode(png).decode("ascii")

        with patch("inkform._local_ink_mask") as local_mask:
            with self.assertRaisesRegex(
                ValueError, "^Preserved source image exceeds the 20-megapixel limit$",
            ):
                scanned_variant_components(project, "·", identifier)
        local_mask.assert_not_called()

    def test_scan_component_review_rejects_malformed_image_as_decode_failure(self):
        project = new_project()
        identifier = import_scanned_image(
            project, "·", Path(__file__).parent / "examples" / "scan_fixture_synthetic.png",
        )
        variant = project["characters"]["·"]["variants"][0]
        variant["source_image"] = base64.b64encode(b"placeholder").decode("ascii")

        with self.assertRaisesRegex(ValueError, "^Preserved source image could not be decoded$"):
            scanned_variant_components(project, "·", identifier)

    def test_scan_component_review_bounds_dense_foreground_runs(self):
        with tempfile.TemporaryDirectory() as directory:
            image = Image.new("L", (600, 600), 255)
            draw = ImageDraw.Draw(image)
            for y in range(600):
                for x in range(y % 2, 600, 2):
                    draw.point((x, y), fill=0)
            project = new_project()
            initial = Path(directory) / "initial.png"
            initial_image = Image.new("L", (20, 20), 255)
            ImageDraw.Draw(initial_image).rectangle((5, 5, 10, 10), fill=0)
            initial_image.save(initial)
            identifier = import_scanned_image(project, "·", initial)
            buffer = BytesIO()
            image.save(buffer, format="PNG")
            project["characters"]["·"]["variants"][0]["source_image"] = (
                base64.b64encode(buffer.getvalue()).decode("ascii")
            )

            with self.assertRaisesRegex(ValueError, "Too many ink runs"):
                scanned_variant_components(project, "·", identifier)

    def test_scan_component_review_uses_local_threshold_under_gradients(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "gradient.png"
            image = Image.new("L", (120, 80))
            pixels = image.load()
            for y in range(image.height):
                for x in range(image.width):
                    pixels[x, y] = 190 + x // 3
            draw = ImageDraw.Draw(image)
            draw.rectangle((25, 25, 40, 50), fill=0)
            draw.rectangle((85, 20, 100, 45), fill=0)
            image.save(source)
            project = new_project()
            identifier = import_scanned_image(project, "g", source)
            components = scanned_variant_components(project, "g", identifier)
            self.assertEqual(len(components), 2)
            self.assertEqual(
                [component["box"] for component in components],
                [[85, 20, 101, 46], [25, 25, 41, 51]],
            )

    def test_scan_component_review_rejects_local_background_noise(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "noise.png"
            image = Image.new("L", (120, 80), 235)
            draw = ImageDraw.Draw(image)
            draw.rectangle((30, 25, 45, 50), fill=0)
            draw.point((75, 35), fill=205)
            image.save(source)
            project = new_project()
            identifier = import_scanned_image(project, "n", source)
            components = scanned_variant_components(project, "n", identifier)
            self.assertEqual(len(components), 1)
            self.assertEqual(components[0]["box"], [30, 25, 46, 51])

    def test_scan_component_review_preserves_extracted_shape_and_threshold_bounds(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "shape.png"
            image = Image.new("L", (100, 60), 255)
            ImageDraw.Draw(image).rectangle((10, 20, 13, 22), fill=0)
            image.save(source)
            project = new_project()
            identifier = import_scanned_image(project, "s", source)
            components = scanned_variant_components(project, "s", identifier)
            self.assertEqual(len(components), 1)
            component = components[0]
            self.assertEqual(component["box"], [10, 20, 14, 23])
            self.assertEqual(component["pixels"], 12)
            self.assertEqual(component["preview"].size, (4, 3))
            self.assertEqual(len(component["strokes"]), 3)
            self.assertEqual(component["strokes"][0], [
                [0.1, 20 / 60], [0.14, 20 / 60],
                [0.14, 21 / 60], [0.1, 21 / 60],
            ])
            self.assertEqual(len(scanned_variant_components(project, "s", identifier, threshold=0)), 1)
            self.assertEqual(len(scanned_variant_components(project, "s", identifier, threshold=255)), 1)
            with self.assertRaisesRegex(ValueError, "threshold"):
                scanned_variant_components(project, "s", identifier, threshold=256)

    def test_scan_component_review_threshold_sensitivity_for_faint_marks(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "faint.png"
            image = Image.new("L", (100, 60), 255)
            draw = ImageDraw.Draw(image)
            draw.rectangle((10, 20, 13, 22), fill=0)
            draw.rectangle((40, 20, 43, 22), fill=225)
            image.save(source)
            project = new_project()
            identifier = import_scanned_image(project, "s", source)

            self.assertEqual(
                len(scanned_variant_components(project, "s", identifier, threshold=180)),
                1,
            )
            self.assertEqual(
                len(scanned_variant_components(project, "s", identifier, threshold=240)),
                2,
            )

    def test_scan_components_preserve_small_close_marks_at_large_resolution(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "large-components.png"
            image = Image.new("L", (1600, 900), 255)
            draw = ImageDraw.Draw(image)
            draw.rectangle((200, 200, 240, 240), fill=0)
            draw.rectangle((800, 400, 801, 401), fill=0)
            draw.rectangle((804, 400, 805, 401), fill=0)
            image.save(source)
            project = new_project()
            identifier = import_scanned_image(project, "·", source)

            components = scanned_variant_components(project, "·", identifier)

            self.assertEqual(
                [component["box"] for component in components],
                [[200, 200, 241, 241], [800, 400, 802, 402], [804, 400, 806, 402]],
            )
            self.assertEqual([component["pixels"] for component in components], [1681, 4, 4])
            self.assertEqual(
                components[1]["strokes"][0],
                [[0.5, 400 / 900], [802 / 1600, 400 / 900],
                 [802 / 1600, 401 / 900], [0.5, 401 / 900]],
            )

    def test_import_rejects_project_over_limit(self):
        project = new_project()
        project["characters"]["a"] = {
            "variants": [{"id": str(i), "source": "drawn", "strokes": []} for i in range(6)],
            "default_variant_id": "0",
        }
        with self.assertRaisesRegex(ValueError, "five-variant limit"):
            validate_project(project)

    def test_variant_management_changes_default_order_and_metrics(self):
        project = new_project()
        first = add_variant(project, "a", [[[0.1, 0.1], [0.9, 0.9]]])
        second = duplicate_variant(project, "a", first)
        set_default_variant(project, "a", second)
        reorder_variant(project, "a", second, 0)
        set_variant_metrics(project, "a", second, advance_width=720, left_bearing=30)
        record = project["characters"]["a"]
        self.assertEqual(record["default_variant_id"], second)
        self.assertEqual(record["variants"][0]["id"], second)
        self.assertEqual(record["variants"][0]["advance_width"], 720)

    def test_pressure_storage_validation_and_legacy_stroke_migration(self):
        project = new_project()
        identifier = add_variant(
            project, "a", [[[0.1, 0.2, 0.15], [0.8, 0.9, 0.95]]],
        )
        self.assertEqual(normalize_pressure(0.8), 0.8)
        self.assertEqual(normalize_pressure(-1), 0.0)
        self.assertEqual(normalize_pressure(2), 1.0)
        self.assertEqual(normalize_pressure(float("nan")), 0.5)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "pressure.json"
            save_project(project, path)
            reopened = load_project(path)
            self.assertEqual(
                reopened["characters"]["a"]["variants"][0]["strokes"],
                [[[0.1, 0.2, 0.15], [0.8, 0.9, 0.95]]],
            )

        legacy = new_project()
        add_variant(legacy, "b", [[[0.1, 0.2], [0.8, 0.9]]])
        legacy["schema_version"] = 5
        legacy.pop("kerning_pairs")
        migrated = migrate_project(legacy)
        self.assertEqual(migrated["schema_version"], 7)
        self.assertEqual(migrated["kerning_pairs"], [])
        self.assertEqual(
            migrated["characters"]["b"]["variants"][0]["strokes"],
            [[[0.1, 0.2], [0.8, 0.9]]],
        )
        migrated["characters"]["b"]["variants"][0]["strokes"][0][0][2:3] = [1.2]
        with self.assertRaisesRegex(ValueError, "stroke coordinates"):
            validate_project(migrated)

    def test_pressure_changes_drawn_outline_weight(self):
        class RecordingPen:
            def __init__(self):
                self.points = []

            def moveTo(self, point):
                self.points.append(point)

            def lineTo(self, point):
                self.points.append(point)

            def closePath(self):
                pass

        thin, thick = RecordingPen(), RecordingPen()
        _draw_strokes(thin, [[[0.1, 0.5, 0.0], [0.9, 0.5, 0.0]]], "drawn")
        _draw_strokes(thick, [[[0.1, 0.5, 1.0], [0.9, 0.5, 1.0]]], "drawn")
        self.assertGreater(
            abs(thick.points[0][1] - thick.points[3][1]),
            abs(thin.points[0][1] - thin.points[3][1]),
        )

    def test_kerning_pairs_round_trip_and_expand_across_alternates(self):
        project = new_project()
        a = add_variant(project, "A", [[[0.1, 0.1], [0.9, 0.9]]])
        a_alt = duplicate_variant(project, "A", a)
        v = add_variant(project, "V", [[[0.1, 0.1], [0.9, 0.9]]])
        v_alt = duplicate_variant(project, "V", v)
        set_kerning_pair(project, "A", "V", -80)
        names = {
            ("A", a): "uni0041",
            ("A", a_alt): "uni0041.alt001",
            ("V", v): "uni0056",
            ("V", v_alt): "uni0056.alt001",
        }
        rules = _kerning_feature_rules(project, names)
        self.assertEqual(len(rules), 4)
        self.assertTrue(all(rule.endswith("-80;") for rule in rules))
        set_kerning_pair(project, "A", "V", -45)
        self.assertEqual(project["kerning_pairs"], [{"left": "A", "right": "V", "value": -45}])
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "kerning.json"
            save_project(project, path)
            self.assertEqual(load_project(path)["kerning_pairs"], project["kerning_pairs"])
        set_kerning_pair(project, "A", "V", 0)
        self.assertEqual(project["kerning_pairs"], [])
        with self.assertRaisesRegex(ValueError, "from -1000 to 1000"):
            set_kerning_pair(project, "A", "V", -1001)

    def test_right_bearing_and_transform_round_trip_without_changing_source_strokes(self):
        project = new_project()
        identifier = add_variant(
            project, "g", [[[0.4, 0.5, 0.7], [0.6, 0.5, 0.8]]],
        )
        original = project["characters"]["g"]["variants"][0]["strokes"]
        set_variant_metrics(
            project, "g", identifier,
            advance_width=900, left_bearing=70, right_bearing=80,
        )
        set_variant_transform(
            project, "g", identifier,
            scale_x=2, scale_y=0.5, offset_x=35, offset_y=-20,
            rotation_degrees=90,
        )
        variant = project["characters"]["g"]["variants"][0]
        self.assertEqual(variant["strokes"], original)
        transformed = transform_glyph_strokes(original, variant["transform"])
        self.assertAlmostEqual(transformed[0][0][0], 0.55)
        self.assertAlmostEqual(transformed[0][0][1], 0.3 + 20 / 700)
        self.assertEqual(transformed[0][0][2], 0.7)

        class RecordingPen:
            def __init__(self):
                self.points = []

            def moveTo(self, point):
                self.points.append(point)

            def lineTo(self, point):
                self.points.append(point)

            def closePath(self):
                pass

        pen = RecordingPen()
        _draw_strokes(
            pen, [[ [0.0, 0.5], [1.0, 0.5] ]], "scanned",
            metrics=(900, 70, 80),
        )
        self.assertEqual(pen.points[:2], [(70, 500), (820, 500)])

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "metrics.json"
            save_project(project, path)
            reopened = load_project(path)
        reopened_variant = reopened["characters"]["g"]["variants"][0]
        self.assertEqual(reopened_variant["right_bearing"], 80)
        self.assertEqual(reopened_variant["transform"], variant["transform"])

        v6 = new_project()
        old_id = add_variant(v6, "x", [[[0.1, 0.2], [0.8, 0.9]]])
        v6["schema_version"] = 6
        old_variant = v6["characters"]["x"]["variants"][0]
        old_variant.pop("right_bearing")
        old_variant.pop("transform")
        migrated_v6 = migrate_project(v6)
        migrated_variant = migrated_v6["characters"]["x"]["variants"][0]
        self.assertEqual(migrated_v6["schema_version"], 7)
        self.assertEqual(migrated_variant["right_bearing"], 50)
        self.assertEqual(migrated_variant["transform"]["scale_x"], 1.0)
        self.assertEqual(old_id, migrated_variant["id"])
        legacy_metrics = new_project()
        legacy_id = add_variant(legacy_metrics, "q", [[[0.1, 0.2], [0.8, 0.9]]])
        legacy_variant = legacy_metrics["characters"]["q"]["variants"][0]
        legacy_variant.update(advance_width=800, left_bearing=790)
        legacy_metrics["schema_version"] = 6
        legacy_variant.pop("right_bearing")
        legacy_variant.pop("transform")
        migrated_metrics = migrate_project(legacy_metrics)
        self.assertEqual(migrated_metrics["characters"]["q"]["variants"][0]["right_bearing"], 9)
        set_variant_metrics(
            migrated_metrics, "q", legacy_id, advance_width=800, left_bearing=790,
        )
        self.assertEqual(
            migrated_metrics["characters"]["q"]["variants"][0]["right_bearing"],
            9,
        )
        with self.assertRaisesRegex(ValueError, "no room"):
            set_variant_metrics(
                project, "g", identifier,
                advance_width=100, left_bearing=50, right_bearing=50,
            )
        with self.assertRaisesRegex(ValueError, "supported bounds"):
            set_variant_transform(
                project, "g", identifier,
                scale_x=11, scale_y=1, offset_x=0, offset_y=0,
                rotation_degrees=0,
            )

    def test_cancelled_export_preserves_existing_output_without_fonttools(self):
        project = new_project()
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "existing.ttf"
            output.write_bytes(b"keep existing output")
            with self.assertRaises(ExportCancelled):
                export_font(project, output, cancelled=lambda: True)
            self.assertEqual(output.read_bytes(), b"keep existing output")
            self.assertEqual(list(Path(directory).glob("*.tmp")), [])

    def test_duplicate_respects_variant_limit(self):
        project = new_project()
        variant = None
        for _ in range(MAX_VARIANTS_PER_CHARACTER):
            variant = add_variant(project, "b", [])
        with self.assertRaisesRegex(ValueError, "Maximum of 5"):
            duplicate_variant(project, "b", variant)

    def test_malformed_stroke_is_rejected_without_corrupting_project(self):
        project = new_project()
        with self.assertRaisesRegex(ValueError, "stroke coordinates"):
            add_variant(project, "x", [[[float("nan"), 0.5]]])
        self.assertNotIn("x", project["characters"])

    def test_template_maps_each_cell_to_character_and_variant(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "template.pdf"
            manifest = create_template(["A", "ñ"], output, variants_per_character=2)
            self.assertTrue(output.is_file())
            self.assertEqual(
                [(cell["character"], cell["variant"]) for cell in manifest["cells"]],
                [("A", 1), ("A", 2), ("ñ", 1), ("ñ", 2)],
            )
            self.assertEqual(len(manifest["page_ids"]), 1)
            self.assertEqual(manifest["cells"][0]["page_id"], manifest["page_ids"][0])

    def test_template_rejects_surrogates_and_accepts_supplementary_character(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "template.pdf"
            for surrogate in ("\ud800", "\udfff"):
                with self.subTest(surrogate=ord(surrogate)):
                    with self.assertRaisesRegex(ValueError, "scalar"):
                        create_template([surrogate], output)

            manifest = create_template(["😀"], output)
            self.assertEqual(manifest["cells"][0]["character"], "😀")

    def test_letter_template_dimensions_and_threshold_validation(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "letter.pdf"
            manifest = create_template(["x"], output, paper="Letter")
            self.assertEqual(manifest["page_size"], [2550, 3300])
            with self.assertRaisesRegex(ValueError, "threshold"):
                extract_template_page(
                    Image.new("RGB", tuple(manifest["page_size"]), "white"),
                    manifest, 1, threshold=300,
                )

    def test_pdf_render_perspective_rectification_and_cell_review(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "template.pdf"
            manifest = create_template(["a"], output, variants_per_character=1)
            page = render_scan_page(output)
            for angle in (2, 90, 180):
                scan = page.rotate(angle, expand=True, fillcolor="white")
                markers = detect_registration_markers(scan, manifest)
                rectified = rectify_template_page(scan, manifest, source_markers=markers)
                self.assertEqual(rectified.size, tuple(manifest["page_size"]))
            empty = extract_template_page(rectified, manifest, 1)[0]
            self.assertIn("No handwriting detected", empty["warnings"])
            x1, y1, x2, y2 = manifest["cells"][0]["box"]
            ImageDraw.Draw(rectified).line(
                (x1 + 30, y1 + 40, x2 - 30, y2 - 45), fill="black", width=14,
            )
            extracted = extract_template_page(rectified, manifest, 1)
            self.assertEqual(extracted[0]["character"], "a")
            self.assertTrue(extracted[0]["strokes"])
            self.assertIsInstance(extracted[0]["quality"], float)
            project = new_project()
            extracted[0]["review_crop_box"] = [
                0, 0, extracted[0]["source_image"].width,
                extracted[0]["source_image"].height,
            ]
            variant_id = import_template_candidate(project, extracted[0])
            variant = project["characters"]["a"]["variants"][0]
            self.assertEqual(variant["id"], variant_id)
            self.assertEqual(variant["source"], "scanned")
            self.assertTrue(variant["source_image"])
            self.assertEqual(variant["review_crop_box"], extracted[0]["review_crop_box"])

    def test_synthetic_camera_page_recovers_handwriting_under_photo_artifacts(self):
        with tempfile.TemporaryDirectory() as directory:
            template_path = Path(directory) / "template.pdf"
            manifest = create_template(["a"], template_path, variants_per_character=1)
            page = render_scan_page(template_path)
            width, height = page.size
            x1, y1, x2, y2 = manifest["cells"][0]["box"]
            ImageDraw.Draw(page).line(
                [(x1 + 45, y2 - 35), (x1 + 85, y1 + 45), (x1 + 135, y2 - 50),
                 (x1 + 185, y1 + 55), (x2 - 40, y2 - 45)],
                fill="#202020", width=17, joint="curve",
            )
            output_corners = [
                (35, 55), (width - 75, 5), (width - 20, height - 65), (80, height - 5),
            ]
            source_corners = [(0, 0), (width, 0), (width, height), (0, height)]
            matrix, values = [], []
            for (x, y), (u, v) in zip(output_corners, source_corners):
                matrix.extend([
                    [x, y, 1, 0, 0, 0, -u * x, -u * y],
                    [0, 0, 0, x, y, 1, -v * x, -v * y],
                ])
                values.extend([u, v])
            coefficients = _solve_linear_system(matrix, values)
            photographed = page.transform(
                page.size, Image.Transform.PERSPECTIVE, coefficients,
                resample=Image.Resampling.BICUBIC, fillcolor="white",
            ).convert("L")

            # Synthetic camera artifacts only; this fixture is not a photographed scan.
            pixels = photographed.load()
            for y in range(height):
                for x in range(width):
                    gradient = 0.72 + 0.28 * x / max(1, width - 1)
                    deterministic_noise = ((x * 17 + y * 29) % 13) - 6
                    pixels[x, y] = max(0, min(255, round(pixels[x, y] * gradient + deterministic_noise)))
            photographed = photographed.filter(ImageFilter.GaussianBlur(0.8)).convert("RGB")

            candidates = extract_template_page(photographed, manifest, 1)
            self.assertEqual(len(candidates), 1)
            self.assertTrue(candidates[0]["strokes"])
            self.assertGreater(candidates[0]["quality"], 0.65)
            self.assertNotIn(
                "High ink coverage; crop may include printed marks or noise",
                candidates[0]["warnings"],
            )
            self.assertNotIn("No handwriting detected", candidates[0]["warnings"])

    def test_template_extraction_reports_progress_and_stops_on_cancellation(self):
        manifest = {
            "page_size": [200, 200],
            "registration_markers": [[10, 10], [190, 10], [10, 190], [190, 190]],
            "registration_marker_sizes": [4, 5, 6, 7],
            "cells": [
                {"page": 1, "character": "a", "variant": index, "box": [20, 20, 100, 100],
                 "baseline_y": 90}
                for index in (1, 2)
            ],
        }
        image = Image.new("RGB", (200, 200), "white")
        progress = []
        candidates = extract_template_page(
            image, manifest, 1,
            source_markers=manifest["registration_markers"],
            progress=lambda percent, message: progress.append((percent, message)),
        )
        self.assertEqual(len(candidates), 2)
        self.assertEqual(progress[0], (10, "Rectifying template page"))
        self.assertEqual(progress[-1], (100, "Tracing cell 2/2"))

        cancelled = []
        with self.assertRaises(ScanProcessingCancelled):
            extract_template_page(
                image, manifest, 1,
                source_markers=manifest["registration_markers"],
                progress=lambda percent, _message: cancelled.append(percent),
                cancelled=lambda: bool(cancelled),
            )

    def test_pdf_render_cancellation_terminates_local_renderer(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "template.pdf"
            create_template(["a"], output)
            cancelled = threading.Event()

            def on_progress(_percent, message):
                if message == "Preparing PDF page":
                    cancelled.set()

            with self.assertRaises(ScanProcessingCancelled):
                render_scan_page(
                    output, progress=on_progress, cancelled=cancelled.is_set,
                )

    def test_multipage_pdf_page_mapping_and_bounds(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "multi.pdf"
            chars = [chr(0x100 + index) for index in range(22)]
            manifest = create_template(chars, output, variants_per_character=5)
            self.assertEqual(len(manifest["page_ids"]), 2)
            page = render_scan_page(output, page_number=2)
            cells = extract_template_page(page, manifest, page_number=2)
            self.assertTrue(all(cell["page"] == 2 for cell in cells))
            with self.assertRaisesRegex(ValueError, "out of range"):
                render_scan_page(output, page_number=3)

    def test_scanned_crop_can_be_imported_as_variant(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(__file__).parent / "examples" / "scan_fixture_synthetic.png"
            project = new_project()
            identifier = import_scanned_image(project, "a", path)
            variant = project["characters"]["a"]["variants"][0]
            self.assertEqual(identifier, variant["id"])
            self.assertEqual(variant["source"], "scanned")
            self.assertTrue(variant["strokes"])
            self.assertTrue(variant["source_image"])


if __name__ == "__main__":
    unittest.main()

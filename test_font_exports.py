"""Binary structure and HarfBuzz shaping checks for generated Inkform fonts."""

import ctypes
import ctypes.util
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from inkform import export_font, load_project
from font_export import build_examples
from validate_font import inspect


ROOT = Path(__file__).parent
EXAMPLE_PROJECT = ROOT / "examples" / "font_export_project.json"
SAMPLES = (
    "aaaaaaa",
    "banana banana banana",
    "bookkeeper",
    "Mississippi",
    "ÑñÑñÑñ",
    "Pilipinas, España, ₱1,234.50!",
)


class _GlyphInfo(ctypes.Structure):
    _fields_ = [
        ("codepoint", ctypes.c_uint32),
        ("mask", ctypes.c_uint32),
        ("cluster", ctypes.c_uint32),
        ("var1", ctypes.c_uint32),
        ("var2", ctypes.c_uint32),
    ]


class _Feature(ctypes.Structure):
    _fields_ = [
        ("tag", ctypes.c_uint32),
        ("value", ctypes.c_uint32),
        ("start", ctypes.c_uint),
        ("end", ctypes.c_uint),
    ]


class _GlyphPosition(ctypes.Structure):
    _fields_ = [
        ("x_advance", ctypes.c_int32),
        ("y_advance", ctypes.c_int32),
        ("x_offset", ctypes.c_int32),
        ("y_offset", ctypes.c_int32),
        ("var", ctypes.c_uint32),
    ]


def _harfbuzz():
    library = ctypes.util.find_library("harfbuzz")
    if not library:
        raise RuntimeError("HarfBuzz shared library is unavailable")
    hb = ctypes.CDLL(library)
    hb.hb_blob_create.restype = ctypes.c_void_p
    hb.hb_blob_create.argtypes = [
        ctypes.c_char_p, ctypes.c_uint, ctypes.c_int, ctypes.c_void_p,
        ctypes.c_void_p,
    ]
    hb.hb_face_create.restype = ctypes.c_void_p
    hb.hb_face_create.argtypes = [ctypes.c_void_p, ctypes.c_uint]
    hb.hb_font_create.restype = ctypes.c_void_p
    hb.hb_font_create.argtypes = [ctypes.c_void_p]
    hb.hb_ot_font_set_funcs.argtypes = [ctypes.c_void_p]
    hb.hb_font_set_scale.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int]
    hb.hb_buffer_create.restype = ctypes.c_void_p
    hb.hb_buffer_add_utf8.argtypes = [
        ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int, ctypes.c_uint,
        ctypes.c_int,
    ]
    hb.hb_buffer_guess_segment_properties.argtypes = [ctypes.c_void_p]
    hb.hb_feature_from_string.argtypes = [
        ctypes.c_char_p, ctypes.c_int, ctypes.POINTER(_Feature),
    ]
    hb.hb_feature_from_string.restype = ctypes.c_int
    hb.hb_shape.argtypes = [
        ctypes.c_void_p, ctypes.c_void_p, ctypes.POINTER(_Feature), ctypes.c_uint,
    ]
    hb.hb_buffer_get_glyph_infos.restype = ctypes.POINTER(_GlyphInfo)
    hb.hb_buffer_get_glyph_infos.argtypes = [
        ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint),
    ]
    hb.hb_buffer_get_glyph_positions.restype = ctypes.POINTER(_GlyphPosition)
    hb.hb_buffer_get_glyph_positions.argtypes = [
        ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint),
    ]
    return hb


def _shape(
    hb, font_path: Path, text: str, feature_setting: str | None,
) -> tuple[list[int], list[int], list[int]]:
    font_data = font_path.read_bytes()
    blob = hb.hb_blob_create(font_data, len(font_data), 0, None, None)
    face = hb.hb_face_create(blob, 0)
    font = hb.hb_font_create(face)
    hb.hb_ot_font_set_funcs(font)
    hb.hb_font_set_scale(font, 1000, 1000)
    buffer = hb.hb_buffer_create()
    encoded = text.encode("utf-8")
    hb.hb_buffer_add_utf8(buffer, encoded, len(encoded), 0, len(encoded))
    hb.hb_buffer_guess_segment_properties(buffer)
    features = (_Feature * len(feature_setting.split(",")))() if feature_setting else None
    feature_count = 0
    if feature_setting:
        for setting in feature_setting.split(","):
            if not hb.hb_feature_from_string(
                setting.encode("ascii"), -1,
                ctypes.byref(features[feature_count]),
            ):
                raise AssertionError(f"HarfBuzz rejected feature {setting}")
            feature_count += 1
    hb.hb_shape(
        font,
        buffer,
        features if feature_count else None,
        feature_count,
    )
    count = ctypes.c_uint()
    infos = hb.hb_buffer_get_glyph_infos(buffer, ctypes.byref(count))
    glyph_ids = [infos[index].codepoint for index in range(count.value)]
    clusters = [infos[index].cluster for index in range(count.value)]
    positions = hb.hb_buffer_get_glyph_positions(buffer, ctypes.byref(count))
    advances = [positions[index].x_advance for index in range(count.value)]
    return glyph_ids, clusters, advances


class FontExportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            cls.hb = _harfbuzz()
        except (OSError, RuntimeError) as error:
            raise unittest.SkipTest(str(error)) from error

    def test_checked_in_example_artifacts_have_reproducible_reports(self):
        project = load_project(EXAMPLE_PROJECT)
        for extension, outline in (("ttf", "glyf"), ("otf", "CFF ")):
            with self.subTest(extension=extension):
                font_path = ROOT / "examples" / f"sample_font.{extension}"
                report_path = ROOT / "examples" / f"sample_font.{extension}.validation.json"
                report = inspect(str(font_path))
                expected = json.loads(report_path.read_text(encoding="utf-8"))
                self.assertEqual(report["outline_table"], outline)
                self.assertTrue(report["table_checksums_valid"])
                self.assertEqual(report["name_records"]["4"], "Inkform Synthetic Example Regular")
                self.assertEqual(report["name_records"]["9"], "Inkform synthetic test fixture")
                self.assertEqual(
                    report["name_records"]["13"],
                    "Synthetic test fixture; not for redistribution",
                )
                self.assertEqual(
                    expected["path"], f"examples/sample_font.{extension}",
                )
                self.assertEqual(
                    report["gsub_features"],
                    ["calt", "rand", "salt", "ss01", "ss02", "ss03", "ss04"],
                )
                self.assertIn("kern", report["gpos_features"])
                expected_codepoints = sorted(
                    {32, *(ord(character) for character in project["characters"])}
                )
                self.assertEqual(report["unicode_codepoints"], expected_codepoints)
                self.assertEqual(
                    hashlib.sha256(font_path.read_bytes()).hexdigest(),
                    expected["sha256"],
                )
                self.assertEqual(
                    expected["source_project"],
                    str(EXAMPLE_PROJECT.relative_to(ROOT)),
                )
                self.assertEqual(
                    {
                        character: len(record["variants"])
                        for character, record in project["characters"].items()
                        if character in "abcdeñ"
                    },
                    {"a": 2, "b": 2, "c": 3, "d": 4, "e": 5, "ñ": 2},
                )
                self.assertTrue(
                    all(
                        len(record["variants"]) == 1
                        for character, record in project["characters"].items()
                        if character not in "abcdeñ"
                    )
                )

    def test_build_examples_preflights_all_output_paths(self):
        with tempfile.TemporaryDirectory() as directory:
            output_dir = Path(directory)
            existing_second_format = output_dir / "sample_font.otf"
            existing_second_format.write_bytes(b"keep")

            with self.assertRaises(FileExistsError):
                build_examples(output_dir)

            self.assertFalse((output_dir / "sample_font.ttf").exists())
            self.assertFalse(
                (output_dir / "sample_font.ttf.validation.json").exists(),
            )
            self.assertEqual(existing_second_format.read_bytes(), b"keep")
            self.assertFalse(
                (output_dir / "sample_font.otf.validation.json").exists(),
            )

    def test_both_formats_shape_representative_unicode_with_calt_on_and_off(self):
        for extension in ("ttf", "otf"):
            font_path = ROOT / "examples" / f"sample_font.{extension}"
            for text in SAMPLES:
                with self.subTest(extension=extension, text=text):
                    enabled, enabled_clusters, _ = _shape(
                        self.hb, font_path, text, "rand=0",
                    )
                    disabled, disabled_clusters, _ = _shape(
                        self.hb, font_path, text, "calt=0,rand=0",
                    )
                    self.assertEqual(len(enabled), len(text))
                    self.assertEqual(len(disabled), len(text))
                    self.assertEqual(sorted(enabled_clusters), sorted(disabled_clusters))
                    if "aa" in text or "ññ" in text or "ÑÑ" in text:
                        self.assertNotEqual(enabled, disabled)
            default, _, _ = _shape(self.hb, font_path, "a", "calt=0,rand=0")
            stylistic, _, _ = _shape(self.hb, font_path, "a", "salt=1,rand=0")
            self.assertNotEqual(default, stylistic)
            ordinary, _, _ = _shape(self.hb, font_path, "ba", "rand=0")
            ordinary_default, _, _ = _shape(
                self.hb, font_path, "ba", "calt=0,rand=0",
            )
            self.assertNotEqual(ordinary, ordinary_default)
            second_set, _, _ = _shape(
                self.hb, font_path, "e", "ss04=1,rand=0",
            )
            second_set_default, _, _ = _shape(
                self.hb, font_path, "e", "ss04=0,rand=0",
            )
            self.assertNotEqual(second_set, second_set_default)
            default, _, _ = _shape(self.hb, font_path, "a", "rand=0")
            randomized, _, _ = _shape(self.hb, font_path, "a", "rand=1")
            randomized_again, _, _ = _shape(self.hb, font_path, "a", "rand=1")
            self.assertNotEqual(default, randomized)
            # HarfBuzz exposes rand substitutions but selects a fixed alternate.
            self.assertEqual(randomized, randomized_again)
            one_variant, _, _ = _shape(self.hb, font_path, "PPPP", "rand=0")
            one_variant_without_calt, _, _ = _shape(
                self.hb, font_path, "PPPP", "calt=0,rand=0",
            )
            self.assertEqual(one_variant, one_variant_without_calt)

    def test_default_shaping_keeps_contextual_variants_distinct_with_rand_available(self):
        project = load_project(EXAMPLE_PROJECT)
        with tempfile.TemporaryDirectory() as directory:
            for extension in ("ttf", "otf"):
                with self.subTest(extension=extension):
                    font_path = Path(directory) / f"generated.{extension}"
                    export_font(project, font_path, extension)
                    default, _, _ = _shape(self.hb, font_path, "aaaaaaa", None)
                    repeated_default, _, _ = _shape(
                        self.hb, font_path, "aaaaaaa", None,
                    )
                    calt_off, _, _ = _shape(
                        self.hb, font_path, "aaaaaaa", "calt=0",
                    )
                    base, _, _ = _shape(
                        self.hb, font_path, "a", "calt=0,rand=0",
                    )
                    self.assertEqual(len(default), 7)
                    self.assertEqual(default, repeated_default)
                    self.assertEqual(len(set(default)), 2)
                    self.assertTrue(
                        all(left != right for left, right in zip(default, default[1:])),
                    )
                    self.assertEqual(calt_off, [base[0]] * 7)
                    from fontTools.ttLib import TTFont

                    font = TTFont(font_path)
                    feature_records = {
                        record.FeatureTag: index
                        for index, record in enumerate(
                            font["GSUB"].table.FeatureList.FeatureRecord
                        )
                    }
                    self.assertIn("rand", feature_records)
                    script = font["GSUB"].table.ScriptList.ScriptRecord[0].Script
                    self.assertNotIn(
                        feature_records["rand"],
                        script.DefaultLangSys.FeatureIndex,
                    )
                    font.close()

    def test_harfbuzz_applies_and_disables_gpos_kerning(self):
        for extension in ("ttf", "otf"):
            with self.subTest(extension=extension):
                font_path = ROOT / "examples" / f"sample_font.{extension}"
                _, _, kerned = _shape(self.hb, font_path, "AV", None)
                _, _, unkerned = _shape(self.hb, font_path, "AV", "kern=0")
                self.assertEqual(sum(kerned), sum(unkerned) - 55)

    def test_font_contains_actual_outlines_for_all_variant_slots(self):
        from fontTools.ttLib import TTFont

        for extension in ("ttf", "otf"):
            with self.subTest(extension=extension):
                font = TTFont(ROOT / "examples" / f"sample_font.{extension}")
                names = {
                    name_id: font["name"].getDebugName(name_id)
                    for name_id in (0, 1, 2, 3, 4, 5, 9, 13)
                }
                self.assertEqual(names[0], "Copyright 2026 Inkform synthetic test fixture")
                self.assertEqual(names[1], "Inkform Synthetic Example")
                self.assertEqual(names[2], "Regular")
                self.assertEqual(names[4], "Inkform Synthetic Example Regular")
                self.assertEqual(names[5], "1.000")
                self.assertEqual(names[9], "Inkform synthetic test fixture")
                self.assertEqual(names[13], "Synthetic test fixture; not for redistribution")
                order = font.getGlyphOrder()
                for character, count in {
                    "a": 2, "b": 2, "c": 3, "d": 4, "e": 5, "ñ": 2,
                    "P": 1,
                }.items():
                    base = f"uni{ord(character):04X}"
                    names = [base] + [f"{base}.alt{index:03d}" for index in range(1, count)]
                    self.assertTrue(set(names) <= set(order))
                    for name in names:
                        if "glyf" in font:
                            self.assertGreater(font["glyf"][name].numberOfContours, 0)
                        else:
                            self.assertTrue(font["CFF "].cff.topDictIndex[0].CharStrings[name])
                font.close()

    def test_rand_is_an_alternate_substitution_feature_in_both_formats(self):
        from fontTools.ttLib import TTFont

        for extension in ("ttf", "otf"):
            with self.subTest(extension=extension):
                font = TTFont(ROOT / "examples" / f"sample_font.{extension}")
                feature_records = {
                    record.FeatureTag: record.Feature
                    for record in font["GSUB"].table.FeatureList.FeatureRecord
                }
                self.assertIn("rand", feature_records)
                lookups = font["GSUB"].table.LookupList.Lookup
                rand_feature = feature_records["rand"]
                self.assertTrue(rand_feature.LookupListIndex)
                for index in rand_feature.LookupListIndex:
                    lookup = lookups[index]
                    self.assertEqual(lookup.LookupType, 3)
                    self.assertTrue(
                        any(subtable.alternates for subtable in lookup.SubTable),
                    )
                font.close()

    def test_exported_font_builds_are_reproducible(self):
        project = load_project(EXAMPLE_PROJECT)
        with tempfile.TemporaryDirectory() as directory:
            for extension in ("ttf", "otf"):
                with self.subTest(extension=extension):
                    generated = Path(directory) / f"rebuilt.{extension}"
                    repeated = Path(directory) / f"repeated.{extension}"
                    export_font(project, generated, extension)
                    export_font(project, repeated, extension)
                    self.assertEqual(
                        hashlib.sha256(generated.read_bytes()).digest(),
                        hashlib.sha256(repeated.read_bytes()).digest(),
                    )


if __name__ == "__main__":
    unittest.main()

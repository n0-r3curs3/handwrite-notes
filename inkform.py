"""Local-first handwriting font project model and font export helpers."""

from __future__ import annotations

import json
import math
import base64
import copy
import hashlib
import os
import platform
import string
from collections import deque
import shutil
import subprocess
import tempfile
import time
import uuid
import unicodedata
import zipfile
from pathlib import Path
from typing import Any, Callable

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont, ImageOps

SCHEMA_VERSION = 7
MAX_VARIANTS_PER_CHARACTER = 5
DEFAULT_VARIANTS_PER_CHARACTER = 3
UNITS_PER_EM = 1000
MAX_PROJECT_BYTES = 64 * 1024 * 1024
PROJECT_SIZE_WARNING_BYTES = 48 * 1024 * 1024
MAX_STROKE_POINTS = 1_000_000
DEFAULT_GLYPH_TRANSFORM = {
    "scale_x": 1.0,
    "scale_y": 1.0,
    "offset_x": 0.0,
    "offset_y": 0.0,
    "rotation_degrees": 0.0,
}

_EXTENDED_LATIN_UPPER = "ÁÀÂÄÃÅÆÇÉÈÊËÍÌÎÏÑÓÒÔÖÕØÚÙÛÜÝŒŠŽ"
_BASIC_LATIN = (
    string.ascii_uppercase + string.ascii_lowercase + string.digits
    + string.punctuation + " "
)
CHARACTER_PACKS = {
    "Basic Latin": _BASIC_LATIN,
    "Filipino": (
        _BASIC_LATIN
        + _EXTENDED_LATIN_UPPER + _EXTENDED_LATIN_UPPER.lower() + "ß₱"
    ),
    "Extended Latin": _EXTENDED_LATIN_UPPER + _EXTENDED_LATIN_UPPER.lower() + "ß",
    "Symbols": "₱$€£¥©®™°±×÷≤≥•…—–",
}


def characters_for_pack(name: str) -> list[str]:
    try:
        source = CHARACTER_PACKS[name]
    except KeyError as error:
        raise ValueError(f"Unknown character pack: {name}") from error
    characters = []
    for character in source:
        character = unicodedata.normalize("NFC", character)
        if character not in characters:
            characters.append(character)
    return characters


def glyph_library_rows(
    project: dict[str, Any], pack_name: str | None = "Basic Latin",
    status_filter: str = "All characters",
) -> list[dict[str, Any]]:
    validate_project(project)
    if pack_name is None:
        characters = set(project["characters"])
        for name in CHARACTER_PACKS:
            characters.update(characters_for_pack(name))
    else:
        characters = set(characters_for_pack(pack_name)) | set(project["characters"])
    filters = {
        "All characters",
        "Missing",
        "Completed",
        "Needs review",
        "Multiple variants",
        "Available slots",
    }
    if status_filter not in filters:
        raise ValueError(f"Unknown glyph filter: {status_filter}")
    rows = []
    for character in sorted(characters, key=ord):
        record = project["characters"].get(character, {})
        variants = record.get("variants", [])
        needs_review = any(not variant.get("include", True) for variant in variants)
        if status_filter == "Missing" and variants:
            continue
        if status_filter == "Completed" and not variants:
            continue
        if status_filter == "Needs review" and not needs_review:
            continue
        if status_filter == "Multiple variants" and len(variants) < 2:
            continue
        if status_filter == "Available slots" and len(variants) >= MAX_VARIANTS_PER_CHARACTER:
            continue
        rows.append({
            "character": character,
            "codepoint": f"U+{ord(character):04X}",
            "variant_count": len(variants),
            "default_variant_id": record.get("default_variant_id"),
            "needs_review": needs_review,
            "sources": tuple(dict.fromkeys(variant.get("source", "drawn") for variant in variants)),
            "export_included": any(variant.get("include", True) for variant in variants),
        })
    return rows


def resolve_unicode_character(value: str) -> str:
    if not isinstance(value, str) or not value:
        raise ValueError("Enter one character, a U+ code point, or a Unicode name")
    if len(value) == 1:
        character = value
    elif value.strip().upper().startswith("U+"):
        try:
            codepoint = int(value.strip()[2:], 16)
            character = chr(codepoint)
        except (ValueError, OverflowError) as error:
            raise ValueError("Invalid Unicode code point") from error
    else:
        try:
            character = unicodedata.lookup(value.strip())
        except KeyError as error:
            raise ValueError("Unknown Unicode character name") from error
    if len(character) != 1 or 0xD800 <= ord(character) <= 0xDFFF:
        raise ValueError("Enter exactly one Unicode scalar value")
    return unicodedata.normalize("NFC", character)


def _is_unicode_scalar_character(character: Any) -> bool:
    return (
        isinstance(character, str)
        and len(character) == 1
        and not 0xD800 <= ord(character) <= 0xDFFF
    )


def new_project(name: str = "Untitled handwriting") -> dict[str, Any]:
    return {
        "schema_version": SCHEMA_VERSION,
        "project_id": str(uuid.uuid4()),
        "metadata": {
            "family": name, "style": "Regular", "designer": "",
            "copyright": "", "version": "1.000", "license": "",
        },
        "characters": {},
        "template_manifests": [],
        "editor_drafts": {},
        "active_character": None,
        "kerning_pairs": [],
    }


def migrate_project(project: dict[str, Any]) -> dict[str, Any]:
    """Return a migrated copy; never mutate the imported project during migration."""
    if not isinstance(project, dict):
        raise ValueError("Invalid project data")
    migrated = copy.deepcopy(project)
    version = migrated.get("schema_version")
    if not isinstance(version, int) or isinstance(version, bool) or version > SCHEMA_VERSION or version < 1:
        raise ValueError("Unsupported or invalid project schema")
    while version < SCHEMA_VERSION:
        if version == 1:
            metadata = migrated.setdefault("metadata", {})
            if not isinstance(metadata, dict):
                raise ValueError("Project metadata is invalid")
            metadata.setdefault("style", "Regular")
            metadata.setdefault("designer", "")
            metadata.setdefault("copyright", "")
            metadata.setdefault("version", "1.000")
            metadata.setdefault("license", "")
            migrated.setdefault("template_manifests", [])
            try:
                for record in migrated.get("characters", {}).values():
                    for variant in record.get("variants", []):
                        variant.setdefault("include", True)
                        variant.setdefault("advance_width", 800)
                        variant.setdefault("left_bearing", 50)
            except (AttributeError, TypeError) as error:
                raise ValueError("Project variant data is invalid") from error
            version = migrated["schema_version"] = 2
        elif version == 2:
            migrated.setdefault("editor_draft", None)
            version = migrated["schema_version"] = 3
        elif version == 3:
            draft = migrated.pop("editor_draft", None)
            drafts = migrated.setdefault("editor_drafts", {})
            if not isinstance(drafts, dict):
                raise ValueError("Editor drafts are invalid")
            if draft is not None:
                if not isinstance(draft, dict) or not isinstance(draft.get("character"), str):
                    raise ValueError("Legacy editor draft is invalid")
                drafts.setdefault(draft["character"], {
                    "variant_id": draft.get("variant_id"),
                    "strokes": draft.get("strokes", []),
                })
                migrated.setdefault("active_character", draft["character"])
            else:
                migrated.setdefault("active_character", None)
            version = migrated["schema_version"] = 4
        elif version == 4:
            characters = migrated.get("characters")
            if not isinstance(characters, dict):
                raise ValueError("Project characters must be an object")
            for record in characters.values():
                if not isinstance(record, dict) or not isinstance(record.get("variants", []), list):
                    raise ValueError("Project variant data is invalid")
                for variant in record.get("variants", []):
                    if not isinstance(variant, dict):
                        raise ValueError("Project variant data is invalid")
                    variant.setdefault("review_crop_box", None)
            version = migrated["schema_version"] = 5
        elif version == 5:
            migrated.setdefault("kerning_pairs", [])
            version = migrated["schema_version"] = 6
        elif version == 6:
            characters = migrated.get("characters")
            if not isinstance(characters, dict):
                raise ValueError("Project characters must be an object")
            for record in characters.values():
                if not isinstance(record, dict) or not isinstance(record.get("variants", []), list):
                    raise ValueError("Project variant data is invalid")
                for variant in record.get("variants", []):
                    if not isinstance(variant, dict):
                        raise ValueError("Project variant data is invalid")
                    advance = variant.get("advance_width", 800)
                    left_bearing = variant.get("left_bearing", 50)
                    if "right_bearing" not in variant:
                        variant["right_bearing"] = (
                            min(50, advance - left_bearing - 1)
                            if type(advance) is int and type(left_bearing) is int
                            else 50
                        )
                    variant.setdefault("transform", copy.deepcopy(DEFAULT_GLYPH_TRANSFORM))
            version = migrated["schema_version"] = 7
        else:
            break
    if migrated.get("schema_version") != SCHEMA_VERSION:
        raise ValueError("Unsupported or invalid project schema")
    metadata = migrated.get("metadata")
    if not isinstance(metadata, dict):
        raise ValueError("Project metadata is invalid")
    metadata.setdefault("style", "Regular")
    metadata.setdefault("designer", "")
    metadata.setdefault("copyright", "")
    metadata.setdefault("version", "1.000")
    metadata.setdefault("license", "")
    validate_project(migrated)
    return migrated


def validate_project(project: dict[str, Any]) -> None:
    if not isinstance(project, dict) or project.get("schema_version") != SCHEMA_VERSION:
        raise ValueError("Unsupported or invalid project schema")
    if not isinstance(project.get("project_id"), str) or not project["project_id"]:
        raise ValueError("Project ID is invalid")
    if not isinstance(project.get("metadata"), dict) or not isinstance(project["metadata"].get("family"), str):
        raise ValueError("Project metadata is invalid")
    for field in ("style", "designer", "copyright", "version", "license"):
        if field in project["metadata"] and not isinstance(project["metadata"][field], str):
            raise ValueError(f"Project metadata field {field!r} must be text")
    if not isinstance(project.get("characters"), dict):
        raise ValueError("Project characters must be an object")
    for character, record in project["characters"].items():
        if not _is_unicode_scalar_character(character) or not isinstance(record, dict):
            raise ValueError(f"Invalid character key: {character!r}")
        variants = record.get("variants", [])
        if not isinstance(variants, list) or len(variants) > MAX_VARIANTS_PER_CHARACTER:
            raise ValueError(f"{character!r} exceeds the five-variant limit")
        if any(not isinstance(variant, dict) for variant in variants):
            raise ValueError(f"{character!r} has an invalid variant")
        ids = [variant.get("id") for variant in variants]
        if any(not isinstance(identifier, str) for identifier in ids):
            raise ValueError(f"{character!r} has an invalid variant ID")
        if len(ids) != len(set(ids)):
            raise ValueError(f"{character!r} has duplicate variant IDs")
        if variants and record.get("default_variant_id") not in ids:
            raise ValueError(f"{character!r} has no valid default variant")
        for variant in variants:
            if variant.get("source") not in {"drawn", "scanned", "imported"}:
                raise ValueError(f"Invalid source for {character!r}")
            if not isinstance(variant.get("strokes", []), list):
                raise ValueError(f"Invalid strokes for {character!r}")
            _validate_strokes(variant.get("strokes", []), character)
            if "source_image" in variant and not isinstance(variant["source_image"], str):
                raise ValueError(f"Invalid source image for {character!r}")
            if "source_image_box" in variant and (
                not isinstance(variant["source_image_box"], list)
                or len(variant["source_image_box"]) != 4
                or any(type(value) is not int for value in variant["source_image_box"])
            ):
                raise ValueError(f"Invalid source image crop for {character!r}")
            if variant.get("review_crop_box") is not None and (
                not isinstance(variant["review_crop_box"], list)
                or len(variant["review_crop_box"]) != 4
                or any(type(value) is not int for value in variant["review_crop_box"])
            ):
                raise ValueError(f"Invalid reviewed crop for {character!r}")
            advance = variant.get("advance_width", 800)
            left_bearing = variant.get("left_bearing", 50)
            right_bearing = variant.get("right_bearing", 50)
            if (
                type(advance) is not int or advance <= 0
                or type(left_bearing) is not int
                or type(right_bearing) is not int
                or advance - left_bearing - right_bearing <= 0
            ):
                raise ValueError(f"Invalid glyph metrics for {character!r}")
            transform = variant.get("transform", DEFAULT_GLYPH_TRANSFORM)
            if not isinstance(transform, dict) or set(transform) != set(DEFAULT_GLYPH_TRANSFORM):
                raise ValueError(f"Invalid glyph transform for {character!r}")
            for key, value in transform.items():
                if type(value) not in {int, float} or not math.isfinite(value):
                    raise ValueError(f"Invalid glyph transform for {character!r}")
            if not (
                0.1 <= transform["scale_x"] <= 10
                and 0.1 <= transform["scale_y"] <= 10
                and abs(transform["offset_x"]) <= 2000
                and abs(transform["offset_y"]) <= 2000
                and abs(transform["rotation_degrees"]) <= 360
            ):
                raise ValueError(f"Glyph transform is outside supported bounds for {character!r}")
    drafts = project.get("editor_drafts", {})
    if not isinstance(drafts, dict):
        raise ValueError("Editor drafts are invalid")
    for character, draft in drafts.items():
        if not _is_unicode_scalar_character(character) or not isinstance(draft, dict):
            raise ValueError("Editor draft is invalid")
        if draft.get("variant_id") is not None and not isinstance(draft["variant_id"], str):
            raise ValueError("Editor draft variant ID is invalid")
        _validate_strokes(draft.get("strokes"), character)
    active_character = project.get("active_character")
    if active_character is not None and (
        not _is_unicode_scalar_character(active_character)
    ):
        raise ValueError("Active editor character is invalid")
    kerning_pairs = project.get("kerning_pairs", [])
    if not isinstance(kerning_pairs, list):
        raise ValueError("Kerning pairs are invalid")
    seen_pairs = set()
    for pair in kerning_pairs:
        if not isinstance(pair, dict):
            raise ValueError("Kerning pair is invalid")
        left, right, value = pair.get("left"), pair.get("right"), pair.get("value")
        if (
            not isinstance(left, str) or len(left) != 1
            or not isinstance(right, str) or len(right) != 1
            or 0xD800 <= ord(left) <= 0xDFFF
            or 0xD800 <= ord(right) <= 0xDFFF
            or type(value) is not int or not -1000 <= value <= 1000
        ):
            raise ValueError("Kerning pair is invalid")
        key = (left, right)
        if key in seen_pairs:
            raise ValueError("Duplicate kerning pair")
        seen_pairs.add(key)


def _validate_strokes(strokes, character):
    if not isinstance(strokes, list):
        raise ValueError(f"Invalid strokes for {character!r}")
    point_count = 0
    for stroke in strokes:
        if not isinstance(stroke, list):
            raise ValueError(f"Invalid stroke coordinates for {character!r}")
        for point in stroke:
            if (
                not isinstance(point, list) or len(point) not in {2, 3}
                or any(
                    type(value) not in {int, float} or not math.isfinite(value)
                    for value in point
                )
                or (len(point) == 3 and not 0 <= point[2] <= 1)
            ):
                raise ValueError(f"Invalid stroke coordinates for {character!r}")
        point_count += len(stroke)
    if point_count > MAX_STROKE_POINTS:
        raise ValueError(f"{character!r} exceeds the stroke-point limit")


def normalize_pressure(value: Any) -> float:
    if type(value) not in {int, float} or not math.isfinite(value):
        return 0.5
    return min(1.0, max(0.0, float(value)))


class StrokeHistory:
    """Bounded snapshots for predictable editor undo and redo."""

    def __init__(self, strokes=None, limit=100):
        if limit < 1:
            raise ValueError("history limit must be positive")
        self.limit = limit
        self.states = [copy.deepcopy(strokes or [])]
        self.cursor = 0

    @property
    def can_undo(self):
        return self.cursor > 0

    @property
    def can_redo(self):
        return self.cursor < len(self.states) - 1

    def commit(self, strokes):
        state = copy.deepcopy(strokes)
        if state == self.states[self.cursor]:
            return
        del self.states[self.cursor + 1:]
        self.states.append(state)
        if len(self.states) > self.limit + 1:
            self.states.pop(0)
        self.cursor = len(self.states) - 1

    def undo(self):
        if not self.can_undo:
            return None
        self.cursor -= 1
        return copy.deepcopy(self.states[self.cursor])

    def redo(self):
        if not self.can_redo:
            return None
        self.cursor += 1
        return copy.deepcopy(self.states[self.cursor])


def add_variant(
    project: dict[str, Any],
    character: str,
    strokes: list[list[list[float]]],
    source: str = "drawn",
    *,
    variant_id: str | None = None,
) -> str:
    validate_project(project)
    if not isinstance(character, str):
        raise ValueError("Use one Unicode scalar value per character")
    character = unicodedata.normalize("NFC", character)
    if not _is_unicode_scalar_character(character):
        raise ValueError("Use one Unicode scalar value per character")
    if source not in {"drawn", "scanned", "imported"}:
        raise ValueError("source must be drawn, scanned, or imported")
    created_record = character not in project["characters"]
    record = project["characters"].setdefault(
        character, {"variants": [], "default_variant_id": None}
    )
    if len(record["variants"]) >= MAX_VARIANTS_PER_CHARACTER:
        raise ValueError(f"Maximum of {MAX_VARIANTS_PER_CHARACTER} variants reached for {character!r}")
    identifier = variant_id or str(uuid.uuid4())
    if any(item["id"] == identifier for item in record["variants"]):
        raise ValueError("Variant ID already exists")
    record["variants"].append(
        {
            "id": identifier, "source": source, "strokes": strokes,
            "include": True, "advance_width": 800, "left_bearing": 50,
            "right_bearing": 50,
            "transform": copy.deepcopy(DEFAULT_GLYPH_TRANSFORM),
        }
    )
    if record["default_variant_id"] is None:
        record["default_variant_id"] = identifier
    try:
        validate_project(project)
    except ValueError:
        record["variants"].pop()
        if created_record:
            del project["characters"][character]
        raise
    return identifier


def remove_variant(project: dict[str, Any], character: str, variant_id: str) -> None:
    validate_project(project)
    record = project["characters"][character]
    record["variants"] = [v for v in record["variants"] if v["id"] != variant_id]
    if record["default_variant_id"] == variant_id:
        record["default_variant_id"] = (
            record["variants"][0]["id"] if record["variants"] else None
        )


def set_default_variant(project: dict[str, Any], character: str, variant_id: str) -> None:
    validate_project(project)
    if not any(v["id"] == variant_id for v in project["characters"][character]["variants"]):
        raise ValueError("Default variant must belong to the character")
    project["characters"][character]["default_variant_id"] = variant_id


def reorder_variant(project: dict[str, Any], character: str, variant_id: str, position: int) -> None:
    validate_project(project)
    variants = project["characters"][character]["variants"]
    if not 0 <= position < len(variants):
        raise ValueError("Variant position is out of range")
    variant = next((v for v in variants if v["id"] == variant_id), None)
    if variant is None:
        raise ValueError("Unknown variant")
    variants.remove(variant)
    variants.insert(position, variant)


def duplicate_variant(project: dict[str, Any], character: str, variant_id: str) -> str:
    validate_project(project)
    record = project["characters"][character]
    source = next((v for v in record["variants"] if v["id"] == variant_id), None)
    if source is None:
        raise ValueError("Unknown variant")
    if len(record["variants"]) >= MAX_VARIANTS_PER_CHARACTER:
        raise ValueError(f"Maximum of {MAX_VARIANTS_PER_CHARACTER} variants reached for {character!r}")
    duplicate = copy.deepcopy(source)
    duplicate["id"] = str(uuid.uuid4())
    record["variants"].append(duplicate)
    return duplicate["id"]


def replace_variant(
    project: dict[str, Any], character: str, variant_id: str,
    strokes: list[list[list[float]]], source: str,
) -> None:
    validate_project(project)
    variant = next(
        (v for v in project["characters"][character]["variants"] if v["id"] == variant_id),
        None,
    )
    if variant is None:
        raise ValueError("Unknown variant")
    replacement = {
        "id": variant_id, "source": source, "strokes": strokes,
        "include": variant.get("include", True),
        "advance_width": variant.get("advance_width", 800),
        "left_bearing": variant.get("left_bearing", 50),
        "right_bearing": variant.get("right_bearing", 50),
        "transform": copy.deepcopy(variant.get("transform", DEFAULT_GLYPH_TRANSFORM)),
    }
    if source == variant["source"] and "source_image" in variant:
        replacement["source_image"] = variant["source_image"]
        if "source_image_box" in variant:
            replacement["source_image_box"] = variant["source_image_box"]
        if variant.get("review_crop_box") is not None:
            replacement["review_crop_box"] = variant["review_crop_box"]
    if source not in {"drawn", "scanned", "imported"}:
        raise ValueError("source must be drawn, scanned, or imported")
    variants = project["characters"][character]["variants"]
    index = variants.index(variant)
    variants[index] = replacement
    try:
        validate_project(project)
    except ValueError:
        variants[index] = variant
        raise


def set_variant_metrics(
    project: dict[str, Any], character: str, variant_id: str,
    *, advance_width: int, left_bearing: int, right_bearing: int | None = None,
) -> None:
    validate_project(project)
    if type(advance_width) is not int or advance_width <= 0:
        raise ValueError("advance_width must be a positive integer")
    if type(left_bearing) is not int:
        raise ValueError("left_bearing must be an integer")
    variant = next(
        (v for v in project["characters"][character]["variants"] if v["id"] == variant_id),
        None,
    )
    if variant is None:
        raise ValueError("Unknown variant")
    if right_bearing is None:
        right_bearing = min(
            variant.get("right_bearing", 50),
            advance_width - left_bearing - 1,
        )
    if type(right_bearing) is not int:
        raise ValueError("right_bearing must be an integer")
    if advance_width - left_bearing - right_bearing <= 0:
        raise ValueError("Glyph metrics leave no room for outline")
    variant["advance_width"] = advance_width
    variant["left_bearing"] = left_bearing
    variant["right_bearing"] = right_bearing


def set_variant_transform(
    project: dict[str, Any], character: str, variant_id: str,
    *, scale_x: float, scale_y: float, offset_x: float,
    offset_y: float, rotation_degrees: float,
) -> None:
    validate_project(project)
    transform = {
        "scale_x": scale_x,
        "scale_y": scale_y,
        "offset_x": offset_x,
        "offset_y": offset_y,
        "rotation_degrees": rotation_degrees,
    }
    for key, value in transform.items():
        if type(value) not in {int, float} or not math.isfinite(value):
            raise ValueError(f"{key} must be a finite number")
    if not (
        0.1 <= scale_x <= 10 and 0.1 <= scale_y <= 10
        and abs(offset_x) <= 2000 and abs(offset_y) <= 2000
        and abs(rotation_degrees) <= 360
    ):
        raise ValueError("Glyph transform is outside supported bounds")
    variant = next(
        (v for v in project["characters"][character]["variants"] if v["id"] == variant_id),
        None,
    )
    if variant is None:
        raise ValueError("Unknown variant")
    variant["transform"] = transform


def transform_glyph_strokes(
    strokes: list[list[list[float]]], transform: dict[str, Any],
) -> list[list[list[float]]]:
    angle = math.radians(transform["rotation_degrees"])
    cosine, sine = math.cos(angle), math.sin(angle)
    moved = []
    for stroke in strokes:
        transformed = []
        for point in stroke:
            dx = (point[0] - 0.5) * transform["scale_x"]
            dy = (point[1] - 0.5) * transform["scale_y"]
            x = 0.5 + dx * cosine - dy * sine + transform["offset_x"] / 700
            y = 0.5 + dx * sine + dy * cosine - transform["offset_y"] / 700
            transformed.append([x, y, *point[2:]])
        moved.append(transformed)
    return moved


def set_kerning_pair(
    project: dict[str, Any], left: str, right: str, value: int,
) -> None:
    validate_project(project)
    if not isinstance(left, str) or not isinstance(right, str):
        raise ValueError("Kerning pair must contain two Unicode scalar values")
    left = unicodedata.normalize("NFC", left)
    right = unicodedata.normalize("NFC", right)
    if (
        len(left) != 1 or len(right) != 1
        or 0xD800 <= ord(left) <= 0xDFFF
        or 0xD800 <= ord(right) <= 0xDFFF
    ):
        raise ValueError("Kerning pair must contain two Unicode scalar values")
    if type(value) is not int or not -1000 <= value <= 1000:
        raise ValueError("Kerning value must be an integer from -1000 to 1000")
    pairs = project.setdefault("kerning_pairs", [])
    match = next(
        (pair for pair in pairs if pair["left"] == left and pair["right"] == right),
        None,
    )
    if value == 0:
        if match:
            pairs.remove(match)
    elif match:
        match["value"] = value
    else:
        pairs.append({"left": left, "right": right, "value": value})


def set_variant_included(
    project: dict[str, Any], character: str, variant_id: str, included: bool,
) -> None:
    validate_project(project)
    if not isinstance(included, bool):
        raise ValueError("included must be a boolean")
    variant = next(
        (v for v in project["characters"][character]["variants"] if v["id"] == variant_id),
        None,
    )
    if variant is None:
        raise ValueError("Unknown variant")
    variant["include"] = included


def save_project(project: dict[str, Any], path: str | Path) -> None:
    validate_project(project)
    payload = json.dumps(project, ensure_ascii=False, indent=2)
    if len(payload.encode("utf-8")) > MAX_PROJECT_BYTES:
        raise ValueError("Project exceeds the 64 MiB size limit")
    target = Path(path)
    temporary = target.with_name(f".{target.name}.{uuid.uuid4().hex}.tmp")
    try:
        temporary.write_text(payload, encoding="utf-8")
        os.replace(temporary, target)
    finally:
        temporary.unlink(missing_ok=True)


def load_project(path: str | Path) -> dict[str, Any]:
    source = Path(path)
    if source.stat().st_size > MAX_PROJECT_BYTES:
        raise ValueError("Project exceeds the 64 MiB size limit")
    project = json.loads(source.read_text(encoding="utf-8"))
    return migrate_project(project)


def autosave_path() -> Path:
    if platform.system() == "Windows":
        base = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
    elif platform.system() == "Darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share"))
    return base / "Meletiq Inkform" / "autosave.json"


def save_autosave(project: dict[str, Any], path: str | Path | None = None) -> Path:
    validate_project(project)
    target = Path(path) if path is not None else autosave_path()
    payload = json.dumps(project, ensure_ascii=False, indent=2)
    if len(payload.encode("utf-8")) > MAX_PROJECT_BYTES:
        raise ValueError("Project exceeds the 64 MiB autosave limit")
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(f".{target.name}.{uuid.uuid4().hex}.tmp")
    try:
        temporary.write_text(payload, encoding="utf-8")
        os.replace(temporary, target)
    finally:
        temporary.unlink(missing_ok=True)
    return target


def load_autosave(path: str | Path | None = None) -> dict[str, Any]:
    source = Path(path) if path is not None else autosave_path()
    return load_project(source)


def backup_project(project: dict[str, Any], path: str | Path) -> None:
    validate_project(project)
    payload = json.dumps(project, ensure_ascii=False, indent=2)
    if len(payload.encode("utf-8")) > MAX_PROJECT_BYTES:
        raise ValueError("Project exceeds the 64 MiB backup limit")
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("project.json", payload)


def restore_backup(path: str | Path) -> dict[str, Any]:
    with zipfile.ZipFile(path) as archive:
        if archive.namelist() != ["project.json"] or archive.getinfo("project.json").file_size > MAX_PROJECT_BYTES:
            raise ValueError("Backup must contain only project.json")
        project = json.loads(archive.read("project.json"))
    return migrate_project(project)


def duplicate_project(project: dict[str, Any], family_name: str | None = None) -> dict[str, Any]:
    validate_project(project)
    duplicate = copy.deepcopy(project)
    duplicate["project_id"] = str(uuid.uuid4())
    if family_name is not None:
        if not isinstance(family_name, str) or not family_name.strip():
            raise ValueError("Duplicate project name cannot be empty")
        duplicate["metadata"]["family"] = family_name.strip()
    else:
        duplicate["metadata"]["family"] = f"{project['metadata']['family']} Copy"
    for manifest in duplicate.get("template_manifests", []):
        if isinstance(manifest, dict):
            manifest["project_id"] = duplicate["project_id"]
    validate_project(duplicate)
    return duplicate


def project_library_directory() -> Path:
    return autosave_path().parent / "projects"


def _library_project_path(project_id: str, directory: str | Path | None = None) -> Path:
    root = Path(directory) if directory is not None else project_library_directory()
    digest = hashlib.sha256(project_id.encode("utf-8")).hexdigest()
    return root / f"{digest}.json"


def save_library_project(project: dict[str, Any], directory: str | Path | None = None) -> Path:
    validate_project(project)
    target = _library_project_path(project["project_id"], directory)
    target.parent.mkdir(parents=True, exist_ok=True)
    save_project(project, target)
    return target


def list_library_projects(directory: str | Path | None = None) -> list[dict[str, Any]]:
    root = Path(directory) if directory is not None else project_library_directory()
    if not root.exists():
        return []
    entries = []
    for path in root.glob("*.json"):
        entry = {
            "path": path,
            "family": path.stem,
            "project_id": None,
            "character_count": 0,
            "size_bytes": path.stat().st_size,
            "modified": path.stat().st_mtime,
            "error": None,
        }
        try:
            project = load_project(path)
            entry.update({
                "family": project["metadata"]["family"],
                "project_id": project["project_id"],
                "character_count": len(project["characters"]),
            })
        except Exception as error:
            entry["error"] = str(error)
        entries.append(entry)
    return sorted(entries, key=lambda entry: (entry["error"] is not None, entry["family"].casefold()))


def delete_library_project(
    project_id: str, directory: str | Path | None = None,
) -> Path:
    target = _library_project_path(project_id, directory)
    if not target.is_file():
        raise FileNotFoundError("Project is not in the local library")
    project = load_project(target)
    if project["project_id"] != project_id:
        raise ValueError("Library project ID does not match its file")
    backup_directory = target.parent / "backups"
    backup_directory.mkdir(parents=True, exist_ok=True)
    backup_path = backup_directory / f"{target.stem}-{uuid.uuid4().hex}.inkform"
    backup_project(project, backup_path)
    target.unlink()
    return backup_path


def create_template(
    characters: list[str],
    output_pdf: str | Path,
    *,
    variants_per_character: int = DEFAULT_VARIANTS_PER_CHARACTER,
    paper: str = "A4",
    project_id: str | None = None,
) -> dict[str, Any]:
    """Create local printable pages and a deterministic cell manifest."""
    if not 1 <= variants_per_character <= MAX_VARIANTS_PER_CHARACTER:
        raise ValueError("variants_per_character must be between one and five")
    if paper not in {"A4", "Letter"}:
        raise ValueError("paper must be A4 or Letter")
    codepoints = list(dict.fromkeys(unicodedata.normalize("NFC", char) for char in characters))
    if not codepoints or any(not _is_unicode_scalar_character(char) for char in codepoints):
        raise ValueError("Provide one or more Unicode scalar values")
    size = (2480, 3508) if paper == "A4" else (2550, 3300)
    cell_w, cell_h = 310, 220
    margin, label_h = 100, 50
    cols = max(1, (size[0] - 2 * margin) // cell_w)
    rows = max(1, (size[1] - 2 * margin - label_h) // cell_h)
    per_page = cols * rows
    manifest_id = str(uuid.uuid4())
    page_count = math.ceil(len(codepoints) * variants_per_character / per_page)
    page_ids = [str(uuid.uuid4()) for _ in range(page_count)]
    cells = [
        {"page": i // per_page + 1, "cell": i % per_page,
         "page_id": page_ids[i // per_page], "character": char, "variant": v + 1}
        for i, (char, v) in enumerate(
            (char, v) for char in codepoints for v in range(variants_per_character)
        )
    ]
    pages = []
    try:
        font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 25)
    except OSError:
        font = ImageFont.load_default()
    for page_num in range(1, page_count + 1):
        image = Image.new("RGB", size, "white")
        draw = ImageDraw.Draw(image)
        marker_centers = [
            [70, 70], [size[0] - 70, 70],
            [size[0] - 70, size[1] - 70], [70, size[1] - 70],
        ]
        marker_sizes = [46, 54, 62, 70]
        for (marker_x, marker_y), marker_size in zip(marker_centers, marker_sizes):
            draw.rectangle(
                (marker_x - marker_size // 2, marker_y - marker_size // 2,
                 marker_x + marker_size // 2, marker_y + marker_size // 2),
                fill="black",
            )
        draw.text((margin, 35), f"Inkform v1 {manifest_id} — page {page_num} — {page_ids[page_num - 1]}", fill="black", font=font)
        for cell in (c for c in cells if c["page"] == page_num):
            x = margin + (cell["cell"] % cols) * cell_w
            y = margin + label_h + (cell["cell"] // cols) * cell_h
            draw.text((x + 5, y + 3), f"{cell['character']}  variant {cell['variant']}", fill="black", font=font)
            draw.rectangle((x, y + label_h, x + cell_w - 12, y + cell_h - 8), outline="#555", width=2)
            baseline = y + label_h + int((cell_h - label_h) * 0.72)
            draw.line((x + 2, baseline, x + cell_w - 14, baseline), fill="#bbb", width=1)
            cell["box"] = [x + 10, y + label_h + 10, x + cell_w - 22, y + cell_h - 18]
            cell["baseline_y"] = baseline
        pages.append(image)
    pages[0].save(output_pdf, "PDF", resolution=300, save_all=True, append_images=pages[1:])
    return {
        "template_id": manifest_id,
        "template_version": 1,
        "project_id": project_id,
        "paper": paper,
        "page_ids": page_ids,
        "page_size": list(size),
        "registration_markers": marker_centers,
        "registration_marker_sizes": marker_sizes,
        "cell_grid": {"columns": cols, "rows": rows, "cell_width": cell_w, "cell_height": cell_h},
        "variants_per_character": variants_per_character,
        "cells": cells,
    }


def scan_cell(image_path: str | Path, box: tuple[int, int, int, int] | None = None) -> list[list[list[float]]]:
    """Turn a manually selected scan crop into row-run rectangle contours."""
    if Path(image_path).stat().st_size > 25 * 1024 * 1024:
        raise ValueError("Image exceeds the 25 MiB import limit")
    image = Image.open(image_path)
    if image.format not in {"PNG", "JPEG", "WEBP"}:
        raise ValueError("Only PNG, JPEG, and WebP scans are supported")
    if image.width * image.height > 20_000_000:
        raise ValueError("Image exceeds the 20-megapixel import limit")
    image = ImageOps.exif_transpose(image).convert("L")
    if box is not None:
        image = image.crop(box)
    strokes, _warnings, _quality = _trace_image(image)
    if not strokes:
        raise ValueError("No ink detected in selected crop")
    return strokes


def _trace_image(image: Image.Image, threshold: int = 180):
    image = image.convert("L")
    low, high = image.getextrema()
    if high - low < 6:
        return [], ["No handwriting detected"], 0.0
    image, ink = _local_ink_mask(image, threshold)
    width, height = image.size
    strokes, ink_pixels, touches_edge = [], 0, False
    for y in range(height):
        start = None
        for x in range(width + 1):
            is_ink = x < width and ink[y * width + x]
            if is_ink:
                ink_pixels += 1
                touches_edge = touches_edge or x == 0 or y == 0 or x == width - 1 or y == height - 1
            if is_ink and start is None:
                start = x
            elif not is_ink and start is not None:
                strokes.append([[start / width, y / height], [x / width, y / height],
                                [x / width, (y + 1) / height], [start / width, (y + 1) / height]])
                start = None
    warnings = []
    ratio = ink_pixels / max(width * height, 1)
    if not strokes:
        warnings.append("No handwriting detected")
    if touches_edge:
        warnings.append("Ink touches crop edge; handwriting may be clipped")
    if ratio > 0.35:
        warnings.append("High ink coverage; crop may include printed marks or noise")
    quality = round(max(0.0, min(1.0, 1.0 - abs(ratio - 0.12) * 2.5)), 2) if strokes else 0.0
    return strokes, warnings, quality


def _local_ink_mask(image: Image.Image, threshold: int, *, preserve_resolution: bool = False):
    """Apply the shared local-background contrast threshold used by scan tracing."""
    image = ImageOps.autocontrast(image.convert("L"))
    if not preserve_resolution:
        image.thumbnail((256, 256))
    background = image.filter(
        ImageFilter.GaussianBlur(max(2, min(image.size) / 18))
    )
    width, height = image.size
    contrast = (255 - threshold) * 0.45
    contrast_map = ImageChops.subtract(background, image).point(
        [int(value > contrast) for value in range(256)]
    )
    ink = bytearray(contrast_map.tobytes())
    return image, ink


def retrace_scanned_variant(
    project: dict[str, Any], character: str, variant_id: str, *, threshold: int = 180,
):
    """Re-extract a scanned glyph from preserved source pixels; caller can undo via snapshot."""
    if not 0 <= threshold <= 255:
        raise ValueError("threshold must be between zero and 255")
    character = unicodedata.normalize("NFC", character)
    validate_project(project)
    variant = next(
        (item for item in project["characters"][character]["variants"] if item["id"] == variant_id),
        None,
    )
    if variant is None or variant["source"] != "scanned" or not variant.get("source_image"):
        raise ValueError("Selected scanned variant has no preserved source image")
    image = _scanned_variant_image(variant)
    strokes, warnings, quality = _trace_image(image, threshold=threshold)
    if not strokes:
        raise ValueError("No handwriting detected at this threshold; original glyph was kept")
    variant["strokes"] = strokes
    return warnings, quality


def _scanned_variant(project: dict[str, Any], character: str, variant_id: str):
    character = unicodedata.normalize("NFC", character)
    validate_project(project)
    variant = next(
        (item for item in project["characters"][character]["variants"] if item["id"] == variant_id),
        None,
    )
    if variant is None or variant["source"] != "scanned" or not variant.get("source_image"):
        raise ValueError("Selected scanned variant has no preserved source image")
    return variant


def _scanned_variant_image(variant: dict[str, Any]) -> Image.Image:
    if len(variant["source_image"]) > 4 * 25 * 1024 * 1024:
        raise ValueError("Preserved source image exceeds the 25 MiB limit")
    from io import BytesIO
    try:
        image = Image.open(BytesIO(base64.b64decode(variant["source_image"], validate=True)))
    except (ValueError, OSError) as error:
        raise ValueError("Preserved source image could not be decoded") from error
    if image.format not in {"PNG", "JPEG", "WEBP"}:
        raise ValueError("Preserved source image format is unsupported")
    if image.width * image.height > 20_000_000:
        raise ValueError("Preserved source image exceeds the 20-megapixel limit")
    try:
        image = ImageOps.exif_transpose(image).convert("L")
    except (ValueError, OSError) as error:
        raise ValueError("Preserved source image could not be decoded") from error
    for crop_box in (variant.get("source_image_box"), variant.get("review_crop_box")):
        if crop_box is None:
            continue
        x1, y1, x2, y2 = crop_box
        if not (0 <= x1 < x2 <= image.width and 0 <= y1 < y2 <= image.height):
            raise ValueError("Preserved scan crop is outside the source image")
        image = image.crop((x1, y1, x2, y2))
    return image


def scanned_variant_image(project: dict[str, Any], character: str, variant_id: str) -> Image.Image:
    variant = _scanned_variant(project, character, variant_id)
    return _scanned_variant_image({**variant, "review_crop_box": None})


def set_scanned_variant_crop(
    project: dict[str, Any], character: str, variant_id: str,
    box: tuple[int, int, int, int],
) -> None:
    variant = _scanned_variant(project, character, variant_id)
    source = _scanned_variant_image({**variant, "review_crop_box": None})
    if not isinstance(box, (list, tuple)) or len(box) != 4 or any(type(value) is not int for value in box):
        raise ValueError("Crop coordinates must be four integers")
    x1, y1, x2, y2 = box
    if not (0 <= x1 < x2 <= source.width and 0 <= y1 < y2 <= source.height):
        raise ValueError("Crop must be a non-empty rectangle inside the preserved scan")
    variant["review_crop_box"] = [x1, y1, x2, y2]


def scanned_variant_components(
    project: dict[str, Any], character: str, variant_id: str, *, threshold: int = 180,
):
    """Return connected ink components with glyph-coordinate strokes and crop previews."""
    max_components = 256
    max_runs = 65_536
    if not 0 <= threshold <= 255:
        raise ValueError("threshold must be between zero and 255")
    variant = _scanned_variant(project, character, variant_id)
    image = _scanned_variant_image(variant)
    image, ink = _local_ink_mask(image, threshold, preserve_resolution=True)
    width, height = image.size
    components = []
    run_count = 0
    next_unvisited = 0
    while True:
        while next_unvisited < len(ink) and ink[next_unvisited] != 1:
            next_unvisited += 1
        if next_unvisited == len(ink):
            break
        if len(components) >= max_components:
            raise ValueError("More than 256 components; tighten crop or adjust threshold")
        start = next_unvisited
        next_unvisited += 1
        ink[start] = 2
        pending = deque([start])
        runs = []
        pixels = 0
        min_x, min_y = width, height
        max_x = max_y = 0
        while pending:
            index = pending.pop()
            if ink[index] == 0:
                continue
            x, y = index % width, index // width
            row = y * width
            left = x
            while left > 0 and ink[row + left - 1] != 0:
                left -= 1
            right = x
            while right + 1 < width and ink[row + right + 1] != 0:
                right += 1
            for run_x in range(left, right + 1):
                ink[row + run_x] = 0
            runs.append((y, left, right))
            run_count += 1
            if run_count > max_runs:
                raise ValueError("Too many ink runs; tighten crop or adjust threshold")
            pixels += right - left + 1
            min_x, max_x = min(min_x, left), max(max_x, right)
            min_y, max_y = min(min_y, y), max(max_y, y)

            for neighbor_y in (y - 1, y + 1):
                if not 0 <= neighbor_y < height:
                    continue
                neighbor_row = neighbor_y * width
                nx = max(0, left - 1)
                neighbor_end = min(width - 1, right + 1)
                while nx <= neighbor_end:
                    if ink[neighbor_row + nx] == 1:
                        if run_count + len(pending) >= max_runs:
                            raise ValueError("Too many ink runs; tighten crop or adjust threshold")
                        pending.append(neighbor_row + nx)
                        ink[neighbor_row + nx] = 2
                        nx += 1
                        while nx <= neighbor_end and ink[neighbor_row + nx] == 1:
                            ink[neighbor_row + nx] = 2
                            nx += 1
                    else:
                        nx += 1
        strokes = []
        for y, left, right in runs:
            strokes.append([
                [left / width, y / height],
                [(right + 1) / width, y / height],
                [(right + 1) / width, (y + 1) / height],
                [left / width, (y + 1) / height],
            ])
        preview = image.crop((min_x, min_y, max_x + 1, max_y + 1))
        components.append({
            "box": [min_x, min_y, max_x + 1, max_y + 1],
            "pixels": pixels,
            "strokes": strokes,
            "preview": preview,
        })
    return sorted(components, key=lambda item: (item["box"][1], item["box"][0]))


def trace_scan_crop(image: Image.Image, box: tuple[int, int, int, int], *, threshold: int = 180):
    if not 0 <= threshold <= 255:
        raise ValueError("threshold must be between zero and 255")
    if not isinstance(box, (list, tuple)) or len(box) != 4 or any(type(value) is not int for value in box):
        raise ValueError("Crop coordinates must be four integers")
    x1, y1, x2, y2 = box
    if not (0 <= x1 < x2 <= image.width and 0 <= y1 < y2 <= image.height):
        raise ValueError("Crop must be a non-empty rectangle inside the scan")
    return _trace_image(image.crop(box), threshold=threshold)


class ScanProcessingCancelled(Exception):
    """Raised when caller cancels a local scan-processing task."""


def render_scan_page(
    path: str | Path, page_number: int = 1, *,
    progress: Callable[[int, str], None] | None = None,
    cancelled: Callable[[], bool] | None = None,
) -> Image.Image:
    """Decode one bounded image/PDF page locally. PDF rasterization uses installed pdftoppm."""
    def check_cancelled():
        if cancelled and cancelled():
            raise ScanProcessingCancelled("Scan processing cancelled")

    def report(percent, message):
        if progress:
            progress(percent, message)

    check_cancelled()
    path = Path(path)
    if path.stat().st_size > 25 * 1024 * 1024:
        raise ValueError("Scan file exceeds the 25 MiB import limit")
    if path.suffix.lower() != ".pdf":
        if page_number != 1:
            raise ValueError("Image files contain only page 1")
        image = Image.open(path)
        if image.format not in {"PNG", "JPEG", "WEBP"}:
            raise ValueError("Only PNG, JPEG, WebP, and PDF scans are supported")
        if image.width * image.height > 20_000_000:
            raise ValueError("Image exceeds the 20-megapixel import limit")
        report(30, "Decoding image")
        result = ImageOps.exif_transpose(image).convert("RGB")
        check_cancelled()
        report(100, "Image ready")
        return result
    try:
        from pypdf import PdfReader
    except ImportError as error:
        raise RuntimeError("PDF scan import requires pypdf") from error
    reader = PdfReader(str(path), strict=True)
    if reader.is_encrypted:
        raise ValueError("Encrypted scan PDFs are not supported")
    if len(reader.pages) > 50:
        raise ValueError("PDF exceeds the 50-page import limit")
    if not 1 <= page_number <= len(reader.pages):
        raise ValueError("PDF page number is out of range")
    check_cancelled()
    report(15, "Preparing PDF page")
    renderer = shutil.which("pdftoppm")
    if not renderer:
        raise RuntimeError("PDF scan import requires the local pdftoppm utility")
    with tempfile.TemporaryDirectory(prefix="inkform-scan-") as directory:
        prefix = Path(directory) / "page"
        command = [
            renderer, "-f", str(page_number), "-l", str(page_number),
            "-singlefile", "-png", "-scale-to", "2500", str(path), str(prefix),
        ]
        try:
            process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        except OSError as error:
            raise RuntimeError("PDF page renderer could not be started") from error
        deadline = time.monotonic() + 60
        while True:
            if cancelled and cancelled():
                process.terminate()
                try:
                    process.communicate(timeout=2)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.communicate()
                raise ScanProcessingCancelled("Scan processing cancelled")
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                process.kill()
                process.communicate()
                raise ValueError("PDF page rendering exceeded the 60-second limit")
            try:
                _stdout, stderr = process.communicate(timeout=min(0.2, remaining))
                break
            except subprocess.TimeoutExpired:
                report(20, "Rendering PDF page")
        if process.returncode:
            detail = stderr.decode("utf-8", errors="replace")[-500:]
            raise ValueError(f"PDF page could not be rendered: {detail}")
        check_cancelled()
        report(90, "Decoding rendered page")
        image_path = prefix.with_suffix(".png")
        image = Image.open(image_path)
        image.load()
        result = image.convert("RGB")
        check_cancelled()
        report(100, "Scan page ready")
        return result


def _solve_linear_system(matrix: list[list[float]], values: list[float]) -> list[float]:
    augmented = [row[:] + [value] for row, value in zip(matrix, values)]
    size = len(values)
    for column in range(size):
        pivot = max(range(column, size), key=lambda row: abs(augmented[row][column]))
        if abs(augmented[pivot][column]) < 1e-10:
            raise ValueError("Registration markers do not define a stable page transform")
        augmented[column], augmented[pivot] = augmented[pivot], augmented[column]
        scale = augmented[column][column]
        augmented[column] = [value / scale for value in augmented[column]]
        for row in range(size):
            if row == column:
                continue
            factor = augmented[row][column]
            augmented[row] = [
                value - factor * pivot_value
                for value, pivot_value in zip(augmented[row], augmented[column])
            ]
    return [augmented[row][-1] for row in range(size)]


def detect_registration_markers(image: Image.Image, manifest: dict[str, Any]) -> list[list[float]]:
    """Find the four printed square fiducials near page corners."""
    target_w, target_h = manifest["page_size"]
    detector = image.convert("L")
    scale = min(1000 / detector.width, 1000 / detector.height, 1)
    resized = detector.resize((max(1, round(detector.width * scale)), max(1, round(detector.height * scale))))
    width, height = resized.size
    pixels = resized.load()
    visited = bytearray(width * height)
    expected_scale = min(image.width / target_w, image.height / target_h) * scale
    smallest_marker = min(manifest["registration_marker_sizes"])
    largest_marker = max(manifest["registration_marker_sizes"])
    minimum_area = max(8, round((smallest_marker * expected_scale) ** 2 * 0.35))
    max_side = max(12, round(largest_marker * expected_scale * 2.5))
    candidates = []
    for y in range(height):
        for x in range(width):
            start = y * width + x
            if visited[start] or pixels[x, y] >= 80:
                continue
            queue = [start]
            visited[start] = 1
            min_x = max_x = x
            min_y = max_y = y
            area = 0
            for index in queue:
                px, py = index % width, index // width
                area += 1
                min_x, max_x = min(min_x, px), max(max_x, px)
                min_y, max_y = min(min_y, py), max(max_y, py)
                for ny in range(max(0, py - 1), min(height, py + 2)):
                    for nx in range(max(0, px - 1), min(width, px + 2)):
                        ni = ny * width + nx
                        if not visited[ni] and pixels[nx, ny] < 80:
                            visited[ni] = 1
                            queue.append(ni)
            box_w, box_h = max_x - min_x + 1, max_y - min_y + 1
            if (minimum_area <= area <= max_side * max_side
                    and max(box_w, box_h) <= max_side
                    and 0.65 <= box_w / box_h <= 1.5):
                candidates.append(((min_x + max_x) / 2 / scale, (min_y + max_y) / 2 / scale, area))
    if len(candidates) < 4:
        raise ValueError("Could not detect all four template registration markers")
    remaining = list(candidates)
    corners = [None] * len(manifest["registration_markers"])
    for index in sorted(range(len(corners)), key=lambda i: manifest["registration_marker_sizes"][i]):
        target_x, target_y = manifest["registration_markers"][index]
        marker_size = manifest["registration_marker_sizes"][index]
        expected_side = marker_size * expected_scale
        if not remaining:
            raise ValueError("Could not detect all four template registration markers")
        chosen = min(remaining, key=lambda point: abs(math.sqrt(point[2]) - expected_side))
        if abs(math.sqrt(chosen[2]) - expected_side) > expected_side * 0.75:
            raise ValueError("Registration marker detection was ambiguous")
        remaining.remove(chosen)
        corners[index] = [chosen[0], chosen[1]]
    return corners


def rectify_template_page(
    image: Image.Image, manifest: dict[str, Any],
    source_markers: list[list[float]] | None = None,
) -> Image.Image:
    """Perspective-map four detected fiducials to the template's canonical page grid."""
    target_w, target_h = manifest["page_size"]
    source_points = source_markers or detect_registration_markers(image, manifest)
    if len(source_points) != 4 or any(
        len(point) != 2 or not all(math.isfinite(float(value)) for value in point)
        for point in source_points
    ):
        raise ValueError("Provide four finite registration-marker coordinates")
    target_points = manifest["registration_markers"]
    matrix, values = [], []
    for (x, y), (u, v) in zip(target_points, source_points):
        matrix.append([x, y, 1, 0, 0, 0, -u * x, -u * y])
        values.append(u)
        matrix.append([0, 0, 0, x, y, 1, -v * x, -v * y])
        values.append(v)
    coefficients = _solve_linear_system(matrix, values)
    return image.convert("RGB").transform(
        (target_w, target_h), Image.Transform.PERSPECTIVE, coefficients,
        resample=Image.Resampling.BICUBIC, fillcolor="white",
    )


def extract_template_page(
    image: Image.Image, manifest: dict[str, Any], page_number: int,
    *, threshold: int = 180, source_markers: list[list[float]] | None = None,
    progress: Callable[[int, str], None] | None = None,
    cancelled: Callable[[], bool] | None = None,
) -> list[dict[str, Any]]:
    """Rectify one mapped page and return cell previews, paths, and quality warnings."""
    cells = [cell for cell in manifest["cells"] if cell["page"] == page_number]
    if not cells:
        raise ValueError("Template page number is not present in manifest")
    if not 0 <= threshold <= 255:
        raise ValueError("threshold must be between zero and 255")
    if cancelled and cancelled():
        raise ScanProcessingCancelled("Scan processing cancelled")
    page = rectify_template_page(image, manifest, source_markers)
    extracted = []
    if progress:
        progress(10, "Rectifying template page")
    for index, cell in enumerate(cells):
        if cancelled and cancelled():
            raise ScanProcessingCancelled("Scan processing cancelled")
        x1, y1, x2, y2 = cell["box"]
        preview = page.crop((x1, y1, x2, y2))
        processed = preview.copy()
        guide_y = cell["baseline_y"] - y1
        draw = ImageDraw.Draw(processed)
        draw.rectangle((0, guide_y - 3, processed.width, guide_y + 3), fill="white")
        strokes, warnings, quality = _trace_image(processed, threshold=threshold)
        extracted.append({
            **cell, "strokes": strokes, "preview": preview,
            "source_image": processed.copy(),
            "warnings": warnings, "quality": quality,
        })
        if progress:
            progress(
                10 + round(90 * (index + 1) / len(cells)),
                f"Tracing cell {index + 1}/{len(cells)}",
            )
    return extracted


def import_template_candidate(
    project: dict[str, Any], candidate: dict[str, Any],
    replace_variant_id: str | None = None,
) -> str:
    if replace_variant_id:
        replace_variant(
            project, candidate["character"], replace_variant_id,
            candidate["strokes"], "scanned",
        )
        identifier = replace_variant_id
    else:
        identifier = add_variant(project, candidate["character"], candidate["strokes"], "scanned")
    preview = candidate.get("source_image", candidate["preview"]).convert("RGB")
    from io import BytesIO
    buffer = BytesIO()
    preview.save(buffer, format="PNG")
    variant = next(
        item for item in project["characters"][candidate["character"]]["variants"]
        if item["id"] == identifier
    )
    variant["source_image"] = base64.b64encode(buffer.getvalue()).decode("ascii")
    if candidate.get("review_crop_box") is not None:
        variant["review_crop_box"] = list(candidate["review_crop_box"])
    return identifier


def import_scanned_image(
    project: dict[str, Any], character: str, image_path: str | Path,
    box: tuple[int, int, int, int] | None = None,
) -> str:
    return add_scanned_image_data(
        project, character,
        prepare_scanned_image(image_path, box),
    )


def prepare_scanned_image(
    image_path: str | Path, box: tuple[int, int, int, int] | None = None,
    *, cancelled: Callable[[], bool] | None = None,
    progress: Callable[[int, str], None] | None = None,
) -> dict[str, Any]:
    if cancelled and cancelled():
        raise ScanProcessingCancelled("Scan processing cancelled")
    strokes = scan_cell(image_path, box)
    if cancelled and cancelled():
        raise ScanProcessingCancelled("Scan processing cancelled")
    source_bytes = Path(image_path).read_bytes()
    if len(source_bytes) > 25 * 1024 * 1024:
        raise ValueError("Image exceeds the 25 MiB import limit")
    if progress:
        progress(100, "Scanned glyph ready")
    return {
        "strokes": strokes,
        "source_image": base64.b64encode(source_bytes).decode("ascii"),
        "source_image_box": list(box) if box is not None else None,
    }


def add_scanned_image_data(
    project: dict[str, Any], character: str, scanned_data: dict[str, Any],
) -> str:
    character = unicodedata.normalize("NFC", character)
    identifier = add_variant(project, character, scanned_data["strokes"], "scanned")
    variant = project["characters"][character]["variants"][-1]
    variant["source_image"] = scanned_data["source_image"]
    if scanned_data.get("source_image_box") is not None:
        variant["source_image_box"] = scanned_data["source_image_box"]
    validate_project(project)
    return identifier


class ExportCancelled(Exception):
    """Raised when caller cancels font compilation before final file replacement."""


def _fonttools():
    try:
        from fontTools.fontBuilder import FontBuilder
        from fontTools.pens.ttGlyphPen import TTGlyphPen
        from fontTools.pens.t2CharStringPen import T2CharStringPen
        from fontTools.feaLib.builder import addOpenTypeFeaturesFromString
    except ImportError as error:
        raise RuntimeError("Font export requires fonttools; install pinned requirements-fonts.txt") from error
    return FontBuilder, TTGlyphPen, T2CharStringPen, addOpenTypeFeaturesFromString


def _draw_strokes(
    pen: Any, strokes: list[list[list[float]]], source: str,
    metrics: tuple[int, int, int] | None = None,
) -> None:
    for stroke in strokes:
        if metrics is None:
            points = [
                (round(point[0] * 700 + 100), round((1 - point[1]) * 700 + 150))
                for point in stroke
            ]
        else:
            advance, left_bearing, right_bearing = metrics
            content_width = advance - left_bearing - right_bearing
            points = [
                (
                    round(left_bearing + point[0] * content_width),
                    round((1 - point[1]) * 700 + 150),
                )
                for point in stroke
            ]
        if len(points) < 2:
            continue
        if source == "drawn":
            left, right = [], []
            for index, (x, y) in enumerate(points):
                before = points[max(0, index - 1)]
                after = points[min(len(points) - 1, index + 1)]
                dx, dy = after[0] - before[0], after[1] - before[1]
                length = max(math.hypot(dx, dy), 1)
                pressure = stroke[index][2] if len(stroke[index]) == 3 else 0.5
                half_width = 18 * (0.35 + 1.3 * pressure)
                nx, ny = -dy * half_width / length, dx * half_width / length
                left.append((round(x + nx), round(y + ny)))
                right.append((round(x - nx), round(y - ny)))
            points = left + right[::-1]
        pen.moveTo(points[0])
        for point in points[1:]:
            pen.lineTo(point)
        pen.closePath()


def _kerning_feature_rules(
    project: dict[str, Any], names: dict[tuple[str, str], str],
) -> list[str]:
    rules = []
    for pair in project.get("kerning_pairs", []):
        left_glyphs = [
            name for (character, _variant_id), name in names.items()
            if character == pair["left"]
        ]
        right_glyphs = [
            name for (character, _variant_id), name in names.items()
            if character == pair["right"]
        ]
        for left_name in left_glyphs:
            for right_name in right_glyphs:
                rules.append(f"pos {left_name} {right_name} {pair['value']};")
    return rules


def _draw_variant(pen: Any, variant: dict[str, Any]) -> None:
    strokes = transform_glyph_strokes(
        variant["strokes"], variant.get("transform", DEFAULT_GLYPH_TRANSFORM),
    )
    _draw_strokes(
        pen, strokes, variant["source"],
        (
            variant.get("advance_width", 800),
            variant.get("left_bearing", 50),
            variant.get("right_bearing", 50),
        ),
    )


def export_font(
    project: dict[str, Any], output_path: str | Path, outline: str = "ttf",
    *, progress: Callable[[int, str], None] | None = None,
    cancelled: Callable[[], bool] | None = None,
) -> None:
    """Compile captured vector paths into a TTF or CFF OTF with salt/calt GSUB."""
    def check_cancelled():
        if cancelled and cancelled():
            raise ExportCancelled("Font export cancelled")

    def report(percent, message):
        if progress:
            progress(percent, message)

    validate_project(project)
    if outline not in {"ttf", "otf"}:
        raise ValueError("outline must be ttf or otf")
    check_cancelled()
    report(0, "Preparing glyphs")
    FontBuilder, TTGlyphPen, T2CharStringPen, add_features = _fonttools()
    records: list[tuple[str, dict[str, Any], dict[str, Any]]] = []
    for char in sorted(project["characters"], key=ord):
        record = project["characters"][char]
        included = [v for v in record["variants"] if v.get("include", True) and v["strokes"]]
        if not included:
            continue
        default = next((v for v in included if v["id"] == record["default_variant_id"]), included[0])
        ordered = [default] + [v for v in included if v is not default]
        for i, variant in enumerate(ordered[:MAX_VARIANTS_PER_CHARACTER]):
            records.append((char, record, {"variant": variant, "index": i}))
    glyph_order = [".notdef", "space"]
    names: dict[tuple[str, str], str] = {}
    for char, _, item in records:
        name = f"uni{ord(char):04X}" if ord(char) <= 0xFFFF else f"u{ord(char):05X}"
        if item["index"]:
            name += f".alt{item['index']:03d}"
        names[(char, item["variant"]["id"])] = name
        glyph_order.append(name)
    glyph_order = list(dict.fromkeys(glyph_order))
    cmap = {0x20: "space"}
    for char, record in project["characters"].items():
        default = next((v for v in record["variants"] if v["id"] == record["default_variant_id"] and v.get("include", True) and v["strokes"]), None)
        if default is None:
            default = next((v for v in record["variants"] if v.get("include", True) and v["strokes"]), None)
        if default and (char, default["id"]) in names:
            cmap[ord(char)] = names[(char, default["id"])]
    metrics = {".notdef": (600, 0), "space": (300, 0)}
    for char, _, item in records:
        metrics[names[(char, item["variant"]["id"])]] = (
            item["variant"].get("advance_width", 800),
            item["variant"].get("left_bearing", 50),
        )
    if outline == "ttf":
        fb = FontBuilder(UNITS_PER_EM, isTTF=True)
        fb.setupGlyphOrder(glyph_order)
        fb.setupCharacterMap(cmap)
        fb.setupHead()
        glyphs, advances = {}, {}
        drawable = max(len(glyph_order), 1)
        for index, glyph_name in enumerate(glyph_order):
            check_cancelled()
            pen = TTGlyphPen(None)
            if glyph_name not in {".notdef", "space"}:
                variant = next(item["variant"] for char, _, item in records if names[(char, item["variant"]["id"])] == glyph_name)
                _draw_variant(pen, variant)
            glyphs[glyph_name] = pen.glyph()
            advances[glyph_name] = metrics.get(glyph_name, (800, 50))
            report(10 + round(70 * (index + 1) / drawable), f"Drawing glyph {index + 1}/{drawable}")
        fb.setupGlyf(glyphs)
        fb.setupHorizontalMetrics(advances)
        fb.setupHorizontalHeader(ascent=850, descent=-250)
    else:
        fb = FontBuilder(UNITS_PER_EM, isTTF=False)
        fb.setupGlyphOrder(glyph_order)
        fb.setupCharacterMap(cmap)
        fb.setupHead()
        charstrings = {}
        drawable = max(len(glyph_order), 1)
        for index, glyph_name in enumerate(glyph_order):
            check_cancelled()
            matching = next(
                ((char, item["variant"]) for char, _, item in records
                 if names[(char, item["variant"]["id"])] == glyph_name),
                None,
            )
            advance = metrics[glyph_name][0]
            pen = T2CharStringPen(advance, None)
            if glyph_name not in {".notdef", "space"}:
                variant = matching[1]
                _draw_variant(pen, variant)
            charstrings[glyph_name] = pen.getCharString()
            report(10 + round(70 * (index + 1) / drawable), f"Drawing glyph {index + 1}/{drawable}")
        metadata = project["metadata"]
        full_name = f"{metadata['family']} {metadata.get('style', 'Regular')}".strip()
        fb.setupCFF("Inkform", {"FullName": full_name, "FamilyName": metadata["family"], "Weight": metadata.get("style", "Regular")}, charstrings, {})
        fb.setupHorizontalMetrics({name: metrics.get(name, (800, 50)) for name in glyph_order})
        fb.setupHorizontalHeader(ascent=850, descent=-250)
    # Fixed OpenType epoch keeps identical project exports byte-for-byte reproducible.
    fb.font["head"].created = 2082844800
    fb.font["head"].modified = 2082844800
    metadata = project["metadata"]
    family = metadata["family"]
    style = metadata.get("style", "Regular")
    full_name = f"{family} {style}".strip()
    fb.setupNameTable({
        "familyName": family,
        "styleName": style,
        "fullName": full_name,
        "psName": f"{family}-{style}".replace(" ", "-"),
        "version": metadata.get("version", "1.000"),
        "copyright": metadata.get("copyright", ""),
        "designer": metadata.get("designer", ""),
        "licenseDescription": metadata.get("license", ""),
    })
    fb.setupOS2(sTypoAscender=850, sTypoDescender=-250, usWinAscent=850, usWinDescent=250)
    fb.setupPost()
    fb.setupMaxp()
    font = fb.font
    substitution_pairs = []
    for char, record in project["characters"].items():
        variants = [v for v in record["variants"] if (char, v["id"]) in names and v.get("include", True) and v["strokes"]]
        if len(variants) < 2:
            continue
        default = next((v for v in variants if v["id"] == record["default_variant_id"]), variants[0])
        alternates = [v for v in variants if v is not default]
        base = names[(char, default["id"])]
        alt_names = [names[(char, v["id"])] for v in alternates]
        substitution_pairs.append((base, alt_names))
    feature = ["languagesystem DFLT dflt;"]
    contextual_rules = []
    random_rules = []
    stylistic_rules: dict[int, list[str]] = {index: [] for index in range(1, 5)}
    base_characters = {
        names[(char, record["default_variant_id"])]: char
        for char, record in project["characters"].items()
        if (char, record.get("default_variant_id")) in names
    }
    for base, alternates in substitution_pairs:
        feature.append(f"feature salt {{ sub {base} from [{ ' '.join(alternates) }]; }} salt;")
        random_rules.append(f"sub {base} from [{ ' '.join(alternates) }];")
        # Repeated characters alternate, while distinct neighboring letters also
        # select deterministic alternates across ordinary words.
        # Alternate the current glyph based on the already-shaped left
        # neighbor. These contextual substitutions work left-to-right.
        contextual_rules.append(f"sub {base} {base}' by {alternates[0]};")
        contextual_rules.append(f"sub {alternates[0]} {base}' by {base};")
        current_char = base_characters[base]
        for previous, previous_base in base_characters.items():
            if previous_base == current_char:
                continue
            alternate = alternates[ord(previous_base) % len(alternates)]
            contextual_rules.append(f"sub {previous} {base}' by {alternate};")
        for index, alternate in enumerate(alternates, 1):
            if index <= 4:
                stylistic_rules[index].append(f"sub {base} by {alternate};")
    if contextual_rules:
        feature.append(f"feature calt {{ {' '.join(dict.fromkeys(contextual_rules))} }} calt;")
    if random_rules:
        feature.append(f"feature rand {{ {' '.join(random_rules)} }} rand;")
    for index, rules in stylistic_rules.items():
        if rules:
            feature.append(f"feature ss{index:02d} {{ {' '.join(rules)} }} ss{index:02d};")
    kerning_rules = _kerning_feature_rules(project, names)
    if kerning_rules:
        feature.append(f"feature kern {{ {' '.join(kerning_rules)} }} kern;")
    output = Path(output_path)
    temporary = output.with_name(f".{output.name}.{uuid.uuid4().hex}.tmp")
    try:
        try:
            check_cancelled()
            report(85, "Building OpenType features")
            if substitution_pairs or kerning_rules:
                add_features(font, "\n".join(feature))
                # `rand` is optional, not a default shaping feature. Keeping
                # it out of LangSys prevents its substitution from masking
                # the core contextual alternates in default shaping.
                gsub = font["GSUB"].table
                rand_index = next(
                    (
                        index
                        for index, record in enumerate(gsub.FeatureList.FeatureRecord)
                        if record.FeatureTag == "rand"
                    ),
                    None,
                )
                if rand_index is not None:
                    for script_record in gsub.ScriptList.ScriptRecord:
                        script = script_record.Script
                        lang_systems = [script.DefaultLangSys] + [
                            record.LangSys for record in script.LangSysRecord
                        ]
                        for lang_system in lang_systems:
                            if lang_system is not None:
                                lang_system.FeatureIndex = [
                                    index
                                    for index in lang_system.FeatureIndex
                                    if index != rand_index
                                ]
            check_cancelled()
            report(92, "Writing font")
            font.save(str(temporary))
            check_cancelled()
        finally:
            font.close()
        os.replace(temporary, output)
        report(100, "Export complete")
    finally:
        temporary.unlink(missing_ok=True)

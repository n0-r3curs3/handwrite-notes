import io
import json
import math
import re

from fontTools.feaLib.builder import addOpenTypeFeaturesFromString
from fontTools.fontBuilder import FontBuilder
from fontTools.pens.t2CharStringPen import T2CharStringPen
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import TTFont


UNITS_PER_EM = 1000
MAX_VARIANTS_PER_CHARACTER = 5
DEFAULT_TRANSFORM = {
    "scale_x": 1.0,
    "scale_y": 1.0,
    "offset_x": 0.0,
    "offset_y": 0.0,
    "rotation_degrees": 0.0,
}


def _clean_name(value):
    value = re.sub(r"[^A-Za-z0-9_.-]+", "-", value)
    return value[:63] or "Inkform"


def _checksum(data, tag):
    if tag == "head":
        data = data[:8] + b"\0\0\0\0" + data[12:]
    data += b"\0" * (-len(data) % 4)
    return sum(int.from_bytes(data[offset:offset + 4], "big")
               for offset in range(0, len(data), 4)) & 0xFFFFFFFF


def _draw_variant(pen, variant):
    transform = variant.get("transform", DEFAULT_TRANSFORM)
    angle = math.radians(transform["rotation_degrees"])
    cosine, sine = math.cos(angle), math.sin(angle)
    advance = variant.get("advance_width", 800)
    left = variant.get("left_bearing", 50)
    right = variant.get("right_bearing", 50)
    content_width = advance - left - right
    for stroke in variant["strokes"]:
        points = []
        for point in stroke:
            dx = (point[0] - 0.5) * transform["scale_x"]
            dy = (point[1] - 0.5) * transform["scale_y"]
            x = 0.5 + dx * cosine - dy * sine + transform["offset_x"] / 700
            y = 0.5 + dx * sine + dy * cosine - transform["offset_y"] / 700
            points.append((
                round(left + x * content_width),
                round((1 - y) * 700 + 150),
                point[2] if len(point) == 3 else 0.5,
            ))
        if len(points) < 2:
            continue
        if variant["source"] == "drawn":
            left_points, right_points = [], []
            for index, (x, y, pressure) in enumerate(points):
                before = points[max(0, index - 1)]
                after = points[min(len(points) - 1, index + 1)]
                dx, dy = after[0] - before[0], after[1] - before[1]
                length = max(math.hypot(dx, dy), 1)
                half_width = 18 * (0.35 + 1.3 * pressure)
                nx, ny = -dy * half_width / length, dx * half_width / length
                left_points.append((round(x + nx), round(y + ny)))
                right_points.append((round(x - nx), round(y - ny)))
            points = left_points + right_points[::-1]
        else:
            points = [(point[0], point[1]) for point in points]
        pen.moveTo(points[0])
        for point in points[1:]:
            pen.lineTo(point)
        pen.closePath()


def compile_font(project_json, outline):
    project = json.loads(project_json)
    if project.get("schema_version") != 7 or not isinstance(project.get("characters"), dict):
        raise ValueError("Browser export requires a valid schema-v7 project")
    if outline not in ("ttf", "otf"):
        raise ValueError("Choose TTF or OTF")
    records = []
    for char in sorted(project["characters"], key=ord):
        record = project["characters"][char]
        variants = record.get("variants", [])
        if len(variants) > MAX_VARIANTS_PER_CHARACTER:
            raise ValueError(f"{char} exceeds the five-variant limit")
        included = [v for v in variants if v.get("include", True) and v.get("strokes")]
        default = next((v for v in included if v["id"] == record.get("default_variant_id")), None)
        default = default or (included[0] if included else None)
        ordered = ([default] + [v for v in included if v is not default]) if default else []
        for index, variant in enumerate(ordered):
            records.append((char, record, variant, index))

    glyph_order = [".notdef", "space"]
    names = {}
    for char, _record, variant, index in records:
        name = f"uni{ord(char):04X}" if ord(char) <= 0xFFFF else f"u{ord(char):05X}"
        if index:
            name += f".alt{index:03d}"
        names[(char, variant["id"])] = name
        glyph_order.append(name)
    glyph_order = list(dict.fromkeys(glyph_order))
    cmap = {0x20: "space"}
    for char, record in project["characters"].items():
        included = [v for v in record.get("variants", []) if v.get("include", True) and v.get("strokes")]
        default = next((v for v in included if v["id"] == record.get("default_variant_id")), None)
        default = default or (included[0] if included else None)
        if default and (char, default["id"]) in names:
            cmap[ord(char)] = names[(char, default["id"])]
    metrics = {".notdef": (600, 0), "space": (300, 0)}
    variants_by_name = {}
    for char, _record, variant, _index in records:
        name = names[(char, variant["id"])]
        metrics[name] = (variant.get("advance_width", 800), variant.get("left_bearing", 50))
        variants_by_name[name] = variant

    fb = FontBuilder(UNITS_PER_EM, isTTF=outline == "ttf")
    fb.setupGlyphOrder(glyph_order)
    fb.setupCharacterMap(cmap)
    fb.setupHead()
    if outline == "ttf":
        glyphs, advances = {}, {}
        for name in glyph_order:
            pen = TTGlyphPen(None)
            if name in variants_by_name:
                _draw_variant(pen, variants_by_name[name])
            glyphs[name] = pen.glyph()
            advances[name] = metrics.get(name, (800, 50))
        fb.setupGlyf(glyphs)
        fb.setupHorizontalMetrics(advances)
    else:
        charstrings = {}
        for name in glyph_order:
            advance = metrics.get(name, (800, 50))[0]
            pen = T2CharStringPen(advance, None)
            if name in variants_by_name:
                _draw_variant(pen, variants_by_name[name])
            charstrings[name] = pen.getCharString()
        metadata = project["metadata"]
        full_name = f"{metadata['family']} {metadata.get('style', 'Regular')}".strip()
        fb.setupCFF("Inkform", {
            "FullName": full_name,
            "FamilyName": metadata["family"],
            "Weight": metadata.get("style", "Regular"),
        }, charstrings, {})
        fb.setupHorizontalMetrics({name: metrics.get(name, (800, 50)) for name in glyph_order})
    fb.setupHorizontalHeader(ascent=850, descent=-250)

    metadata = project["metadata"]
    family = metadata["family"]
    style = metadata.get("style", "Regular")
    full_name = f"{family} {style}".strip()
    fb.font["head"].created = 2082844800
    fb.font["head"].modified = 2082844800
    fb.setupNameTable({
        "familyName": family,
        "styleName": style,
        "fullName": full_name,
        "psName": _clean_name(f"{family}-{style}"),
        "version": metadata.get("version", "1.000"),
        "copyright": metadata.get("copyright", ""),
        "designer": metadata.get("designer", ""),
        "licenseDescription": metadata.get("license", ""),
    })
    fb.setupOS2(sTypoAscender=850, sTypoDescender=-250, usWinAscent=850, usWinDescent=250)
    fb.setupPost()
    fb.setupMaxp()
    font = fb.font

    substitutions = []
    for char, record in project["characters"].items():
        variants = [v for v in record.get("variants", [])
                    if (char, v["id"]) in names and v.get("include", True) and v.get("strokes")]
        if len(variants) < 2:
            continue
        default = next((v for v in variants if v["id"] == record.get("default_variant_id")), variants[0])
        substitutions.append((names[(char, default["id"])],
                               [names[(char, v["id"])] for v in variants if v is not default]))
    feature = ["languagesystem DFLT dflt;"]
    contextual, random_rules = [], []
    stylistic = {index: [] for index in range(1, 5)}
    base_characters = {
        names[(char, record["default_variant_id"])]: char
        for char, record in project["characters"].items()
        if (char, record.get("default_variant_id")) in names
    }
    for base, alternates in substitutions:
        feature.append(f"feature salt {{ sub {base} from [{' '.join(alternates)}]; }} salt;")
        random_rules.append(f"sub {base} from [{' '.join(alternates)}];")
        contextual.extend([
            f"sub {base} {base}' by {alternates[0]};",
            f"sub {alternates[0]} {base}' by {base};",
        ])
        for previous, previous_char in base_characters.items():
            if previous_char != base_characters[base]:
                alternate = alternates[ord(previous_char) % len(alternates)]
                contextual.append(f"sub {previous} {base}' by {alternate};")
        for index, alternate in enumerate(alternates, 1):
            if index <= 4:
                stylistic[index].append(f"sub {base} by {alternate};")
    if contextual:
        feature.append(f"feature calt {{ {' '.join(dict.fromkeys(contextual))} }} calt;")
    if random_rules:
        feature.append(f"feature rand {{ {' '.join(random_rules)} }} rand;")
    for index, rules in stylistic.items():
        if rules:
            feature.append(f"feature ss{index:02d} {{ {' '.join(rules)} }} ss{index:02d};")
    kerning = []
    for pair in project.get("kerning_pairs", []):
        left = [name for (char, _variant_id), name in names.items() if char == pair["left"]]
        right = [name for (char, _variant_id), name in names.items() if char == pair["right"]]
        kerning.extend(f"pos {a} {b} {pair['value']};" for a in left for b in right)
    if kerning:
        feature.append(f"feature kern {{ {' '.join(kerning)} }} kern;")
    if substitutions or kerning:
        addOpenTypeFeaturesFromString(font, "\n".join(feature))
        gsub = font["GSUB"].table
        rand_index = next((i for i, item in enumerate(gsub.FeatureList.FeatureRecord)
                           if item.FeatureTag == "rand"), None)
        if rand_index is not None:
            for script_record in gsub.ScriptList.ScriptRecord:
                script = script_record.Script
                systems = [script.DefaultLangSys] + [item.LangSys for item in script.LangSysRecord]
                for system in systems:
                    if system is not None:
                        system.FeatureIndex = [i for i in system.FeatureIndex if i != rand_index]

    output = io.BytesIO()
    font.save(output)
    data = output.getvalue()
    checked = TTFont(io.BytesIO(data), recalcBBoxes=True, recalcTimestamp=False)
    tags = set(checked.keys())
    expected_outline = "glyf" if outline == "ttf" else "CFF "
    if expected_outline not in tags or ("CFF " in tags) == (outline == "ttf"):
        raise ValueError("Exported outline format did not match requested format")
    if "GSUB" not in tags and substitutions:
        raise ValueError("Exported font lost its GSUB substitutions")
    checksum_mismatches = [
        tag for tag, table in checked.reader.tables.items()
        if _checksum(checked.reader[tag], tag) != table.checkSum
    ]
    if checksum_mismatches:
        raise ValueError(f"Exported font has invalid table checksums: {checksum_mismatches}")
    if any(len(record.get("variants", [])) > MAX_VARIANTS_PER_CHARACTER
           for record in project["characters"].values()):
        raise ValueError("Exported project exceeds the five-variant limit")
    if substitutions and not checked["GSUB"].table.LookupList.Lookup:
        raise ValueError("Exported GSUB table contains no substitution lookups")
    feature_tags = sorted({item.FeatureTag for item in checked["GSUB"].table.FeatureList.FeatureRecord}) if "GSUB" in tags else []
    report = {
        "format": outline.upper(),
        "outline_table": expected_outline.strip(),
        "glyph_count": len(checked.getGlyphOrder()),
        "unicode_codepoints": sorted(checked.getBestCmap()),
        "gsub_features": feature_tags,
        "table_checksums_valid": True,
        "tables": sorted(tags),
    }
    checked.close()
    return data, report

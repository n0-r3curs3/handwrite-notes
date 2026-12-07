"""Independent local structural inspection for an Inkform font export."""

import json
import sys
from pathlib import Path


def _table_checksum(data: bytes, tag: str) -> int:
    """Return OpenType table checksum, zeroing head.checkSumAdjustment as required."""
    if tag == "head":
        data = data[:8] + b"\0\0\0\0" + data[12:]
    padded = data + b"\0" * (-len(data) % 4)
    return sum(
        int.from_bytes(padded[offset:offset + 4], "big")
        for offset in range(0, len(padded), 4)
    ) & 0xFFFFFFFF


def _table_checksum_mismatches(reader) -> list[dict[str, str]]:
    mismatches = []
    for tag, table in reader.tables.items():
        actual = _table_checksum(reader[tag], tag)
        if actual != table.checkSum:
            mismatches.append({
                "table": tag,
                "recorded": f"{table.checkSum:08x}",
                "actual": f"{actual:08x}",
            })
    return mismatches


def inspect(path: str) -> dict:
    try:
        from fontTools.ttLib import TTFont
    except ImportError as error:
        raise RuntimeError("Install fonttools to inspect generated font binaries") from error
    font = TTFont(path, recalcBBoxes=True, recalcTimestamp=False)
    tables = sorted(font.keys())
    cmap = font.getBestCmap() or {}
    outlines = "glyf" if "glyf" in font else ("CFF " if "CFF " in font else None)
    feature_tags = []
    gpos_feature_tags = []
    if "GSUB" in font:
        feature_tags = sorted({
            record.FeatureTag
            for record in font["GSUB"].table.FeatureList.FeatureRecord
        })
    if "GPOS" in font:
        gpos_feature_tags = sorted({
            record.FeatureTag
            for record in font["GPOS"].table.FeatureList.FeatureRecord
        })
    checksum_records = {
        tag: f"{table.checkSum:08x}" for tag, table in font.reader.tables.items()
    }
    checksum_mismatches = _table_checksum_mismatches(font.reader)
    if checksum_mismatches:
        font.close()
        raise ValueError(f"Font table checksum mismatch: {checksum_mismatches}")
    result = {
        "path": str(Path(path)),
        "tables": tables,
        "outline_table": outlines,
        "glyph_count": len(font.getGlyphOrder()),
        "unicode_codepoints": sorted(cmap),
        "gsub_features": feature_tags,
        "gpos_features": gpos_feature_tags,
        "name_records": {
            str(name_id): font["name"].getDebugName(name_id)
            for name_id in (0, 1, 2, 4, 5, 9, 13)
            if "name" in font and font["name"].getDebugName(name_id) is not None
        },
        "directory_checksum_records": checksum_records,
        "table_checksums_valid": True,
    }
    font.close()
    return result


if __name__ == "__main__":
    try:
        print(json.dumps(inspect(sys.argv[1]), ensure_ascii=False, indent=2))
    except (IndexError, RuntimeError, OSError, KeyError) as error:
        print(f"Validation unavailable or failed: {error}", file=sys.stderr)
        sys.exit(1)

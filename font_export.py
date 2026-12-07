"""Build and independently validate the checked-in synthetic font examples."""

import json
import argparse
from pathlib import Path

from inkform import export_font, load_project
from validate_font import inspect


ROOT = Path(__file__).parent
PROJECT = ROOT / "examples" / "font_export_project.json"


def build_examples(output_dir: Path) -> None:
    project = load_project(PROJECT)
    output_dir = Path(output_dir)
    outputs = [
        (
            output_dir / f"sample_font.{extension}",
            output_dir / f"sample_font.{extension}.validation.json",
            extension,
        )
        for extension in ("ttf", "otf")
    ]
    if any(output.exists() or report_path.exists() for output, report_path, _ in outputs):
        raise FileExistsError(
            f"Refusing to overwrite existing font or report in {output_dir}"
        )
    output_dir.mkdir(parents=True, exist_ok=True)
    for output, report_path, extension in outputs:
        export_font(project, output, extension)
        report = inspect(str(output))
        report["path"] = output.name
        report["source_project"] = str(PROJECT.relative_to(ROOT))
        report["sha256"] = __import__("hashlib").sha256(output.read_bytes()).hexdigest()
        report_path.write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Build synthetic font examples without overwriting existing artifacts."
    )
    parser.add_argument(
        "--output-dir",
        required=True,
        type=Path,
        help="new or empty directory for generated fonts and reports",
    )
    build_examples(parser.parse_args().output_dir)

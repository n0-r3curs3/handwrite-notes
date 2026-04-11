import copy
import os
import tempfile
from pathlib import Path

from flask import Flask, flash, redirect, render_template, request, send_file, url_for
from werkzeug.utils import secure_filename

import config

BASE_DIR = Path(__file__).resolve().parent
ALLOWED_EXTENSIONS = {".txt", ".docx", ".pdf"}

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 16 * 1024 * 1024  # 16 MB upload cap
app.secret_key = os.environ.get("FLASK_SECRET_KEY", "change-me-in-production")


def _allowed_file(filename: str) -> bool:
    return Path(filename).suffix.lower() in ALLOWED_EXTENSIONS


def _discover_fonts() -> list[str]:
    local_fonts = [str(p) for p in BASE_DIR.glob("*.ttf")]
    if local_fonts:
        return local_fonts

    fallback_candidates = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/dejavu/DejaVuSans.ttf",
        "/Library/Fonts/Arial.ttf",
        "C:\\Windows\\Fonts\\arial.ttf",
    ]
    for candidate in fallback_candidates:
        if os.path.exists(candidate):
            return [candidate]

    raise FileNotFoundError(
        "No .ttf font found. Upload a .ttf to the project folder or install a system font."
    )


@app.route("/", methods=["GET"])
def index():
    return render_template("index.html")


@app.route("/generate", methods=["POST"])
def generate():
    # Lazy import keeps app booting even if generator deps are missing,
    # which helps cPanel/Passenger mark the app as reachable.
    try:
        from handwriter import HandwritingGenerator
    except Exception as exc:
        flash(f"Generator module load failed: {exc}")
        return redirect(url_for("index"))

    uploaded = request.files.get("input_file")
    if not uploaded or not uploaded.filename:
        flash("Please choose a .txt, .docx, or .pdf file.")
        return redirect(url_for("index"))

    if not _allowed_file(uploaded.filename):
        flash("Unsupported file type. Use .txt, .docx, or .pdf.")
        return redirect(url_for("index"))

    try:
        base_font_size = float(request.form.get("base_font_size", config.BASE_FONT_SIZE))
        line_spacing = float(request.form.get("line_spacing", config.LINE_SPACING))
    except ValueError:
        flash("Invalid number input. Check font size and line spacing.")
        return redirect(url_for("index"))

    variance = copy.deepcopy(config.VARIANCE)

    try:
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_path = Path(tmp_dir)

            filename = secure_filename(uploaded.filename)
            input_path = tmp_path / filename
            uploaded.save(input_path)

            output_name = f"{input_path.stem}_handwritten.pdf"
            output_path = tmp_path / output_name

            generator = HandwritingGenerator(
                font_paths=_discover_fonts(),
                base_font_size=base_font_size,
                canvas_size=config.CANVAS_SIZE,
                dpi=config.DPI,
                margins=config.MARGINS,
                line_spacing=line_spacing,
                variance=variance,
            )
            generator.convert_file_to_pdf(str(input_path), str(output_path))

            # Read bytes before temp dir cleanup.
            pdf_bytes = output_path.read_bytes()

        temp_output = tempfile.NamedTemporaryFile(delete=False, suffix=".pdf")
        temp_output.write(pdf_bytes)
        temp_output.flush()
        temp_output.close()

        return send_file(
            temp_output.name,
            as_attachment=True,
            download_name=output_name,
            mimetype="application/pdf",
        )
    except Exception as exc:
        flash(f"Failed to generate PDF: {exc}")
        return redirect(url_for("index"))


if __name__ == "__main__":
    app.run(debug=True)

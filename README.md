# Handwriting Generator

A local Tkinter app that converts `.txt`, Word (`.docx`), and text-extractable PDF (`.pdf`) files into a new handwriting-style PDF. The bundled `fonts/Better20-Regular.ttf` (font family **Better 20 Regular**) is the only local TTF included. The app selects all TTF files it finds in the `fonts/` directory by default and randomly chooses among selected fonts for each character, so mixed-font output appears when multiple fonts are available and selected. You can add other TTF files to `fonts/`.

### Features and limitations

* Randomizes font size, letter and word spacing, line indentation, character rotation, word and character vertical position, line drift, and ink pressure. There is no random-seed control.
* PDF pages are reflowed from extracted text; the source layout is not preserved. There is no OCR, so scanned image PDFs will not yield text.
* DOCX paragraph and list text is extracted, but DOCX tables are not.
* If no local TTF is found, the app uses a system-font fallback; it does not discover all system fonts.

## Prerequisites

*   **Python 3.x**: Make sure Python is installed on your system.

## Installation

1.  Open your Terminal (macOS) or Command Prompt (Windows).
2.  Navigate to the project folder.
3.  Install the required libraries by running:

    ```bash
    pip install Pillow python-docx pypdf
    ```

    *(Note: If you are on macOS and `pip` command is not found, try `pip3`)*

    Optional glyph-level alternates require `fonttools` and `freetype-py`:

    ```bash
    pip install -r requirements-glyphs.txt
    ```

## How to Run

### macOS

**Option 1: Clickable Launcher (Recommended)**
1.  **First time setup only**: You need to grant permission to the launcher script. Open Terminal, navigate to this folder, and run:
    ```bash
    chmod +x run_gui.command
    ```
2.  Double-click **`run_gui.command`** in Finder.

**Option 2: Via Terminal**
Run the following command in the project folder:
```bash
python3 gui.py
```

### Windows

**Option 1: Clickable Launcher**
Double-click **`run_gui.bat`**.

**Option 2: Via Command Prompt**
Run the following command in the project folder:
```bash
python gui.py
```

## Usage

1.  **Input File**: Select a `.txt`, `.docx`, or `.pdf` file containing the text you want to convert.
2.  **Settings**: Adjust page/layout settings and handwriting variation. Variance sliders have editable value entries. Base font size, line spacing, DPI, margins, canvas size, and ink pressure are entries rather than sliders; paper size and fonts are selectors. The settings area scrolls, while the action buttons and status stay outside it.
3.  **Glyph variation**: Choose `font_only`, `glyph_only`, or `both`. `font_only` randomly chooses among selected fonts that support each character. `glyph_only` uses the first selected font that supports each character and varies glyphs through supported OpenType alternates. `both` randomizes font selection and uses glyph alternates. If no selected font supports a character, the app tries its system-font fallback. Alternates are read from `salt`, `aalt`, and `ss01`–`ss20` features; fonts without applicable alternates render normally. Glyph alternates require optional dependencies and supported font features.
4.  **Generate**: Click "Generate PDF". You will be asked where to save the output file.

To run focused glyph-mode tests:

```bash
python -m unittest test_glyph_modes
```

### Page and layout controls

| Control | Default | What it does |
| --- | --- | --- |
| Paper size | A4 | Select A4, A5, or Custom. |
| Canvas size | 2480 × 3508 px | Output canvas dimensions; this is A4 at 300 DPI. |
| DPI | 300 | Output resolution. |
| Margins (left / top / right / bottom) | 0.5 / 0.25 / 0.5 / 0.25 in | Set the page margins on each side. |
| Base font size | 13.5 pt | Sets the nominal character size. |
| Line spacing | 1.3× | Sets spacing between lines as a multiplier of the font size. |
| Fonts | All discovered local TTF files selected | The bundled font is Better 20 Regular. The app discovers TTF files in `fonts/`, not all system fonts. Each character randomly uses a selected font; multiple selected/available fonts can produce mixed-font handwriting. If no local font is found, a system fallback is used. |

### Handwriting variation controls

These controls set the amount or range of random variation around the layout settings. Their defaults are:

| Control | Default | What it changes |
| --- | ---: | --- |
| Letter Spacing Sigma | 1 | Variation in spacing between letters. |
| Word Spacing Sigma | 15 | Variation in spacing between words. |
| Line Indent Sigma | 5 | Variation in each line's starting indentation. |
| Font Size Sigma | 2 | Variation in character size around the base font size. |
| Rotation Sigma | 1.5 | Variation in character angle, in degrees. |
| Word Vertical Jitter | 2 | Up/down movement of words relative to their line. |
| Character Vertical Jitter | 1 | Up/down movement of individual characters. |
| Line Drift Amplitude | 2 | Amount of whole-line vertical waviness. |
| Line Drift Frequency | 0.002 | Frequency of the whole-line vertical wave. |
| Min / Max Word Space Scale | 1 / 1.5 | Lower and upper multipliers for word-space width. |
| Min / Max Letter Space Scale | 1 / 1.25 | Lower and upper multipliers for letter-space width. |
| Ink Pressure Range | 0–60 | Range of randomized ink-pressure values. |

There is no single “messiness” control: adjust the individual variance settings to change particular effects. Save Config writes the settings and selected font basenames to JSON. Load Config applies recognized fields; fields missing from the file are left unchanged. Reset Defaults restores the config defaults and selects all available fonts.

## Demo / Screenshots

**Interface**

![Handwriting Generator interface](gh-imgs/UI.png)

**Sample input**

![Sample input text](gh-imgs/input.png)

**Generated output**

Latest generated example: a short text-extraction test document with section headings and body paragraphs.

![Handwritten “Notes Render Sample” introducing a short document for testing text extraction and note rendering. “Morning Notes” describes the community garden opening early Saturday, volunteers watering seedlings, and labeling herb beds. “Project Update” describes the reading room’s quiet corner by the window and a small shelf for shared notebooks planned for next week. It concludes that leaving room for questions and discoveries is a good plan and asks readers to bring ideas to the next meeting.](gh-imgs/output.png)

# Handwriting Generator

A Python tool that extracts text from ``.txt``, Word (``.docx``), and PDF (``.pdf``) files and turns it into handwriting-style PDF notes. It varies spacing, rotation, and vertical position to simulate handwriting. PDF input is text extraction only; scanned images are not processed with OCR.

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
2.  **Settings**: Adjust font size, spacing, and "messiness" (variance) using the sliders. Line spacing defaults to 1.3× the font size. The Fonts menu starts with all available `.ttf` fonts selected (for mixed handwriting); choose any subset to restrict generation to those fonts.
3.  **Generate**: Click "Generate PDF". You will be asked where to save the output file.

## Demo / Screenshots

**Interface**

![Handwriting Generator interface](gh-imgs/UI.png)

**Sample input**

![Sample input text](gh-imgs/input.png)

**Generated output**

![Generated handwriting output](gh-imgs/output.png)

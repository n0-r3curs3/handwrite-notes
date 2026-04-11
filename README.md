# Handwriting Generator

A Python tool that converts text files (``.txt``), Word documents (``.docx``), or PDF documents (``.pdf``) into realistic-looking handwritten PDF notes. It uses random variations in spacing, rotation, and vertical jitter to simulate human handwriting.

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
2.  **Settings**: Adjust font size, spacing, and "messiness" (variance) using the sliders.
3.  **Generate**: Click "Generate PDF". You will be asked where to save the output file.

## Web App (Flask)

This project now includes a web version using Flask:

- `app.py` - Flask app
- `templates/index.html` - Upload page
- `passenger_wsgi.py` - cPanel/Passenger entrypoint
- `requirements.txt` - Python dependencies

### Run Locally

1. Create and activate a virtual environment:
   ```bash
   python3 -m venv venv
   source venv/bin/activate
   ```
2. Install dependencies:
   ```bash
   pip install -r requirements.txt
   ```
3. Start the app:
   ```bash
   python3 app.py
   ```
4. Open `http://127.0.0.1:5000`.

### Deploy on Namecheap cPanel (Setup Python App)

1. Upload this project to your hosting account (for example via File Manager or SFTP).
2. In cPanel, open **Setup Python App** and create an app:
   - Python version: `3.x`
   - Application root: your project folder
   - Application URL: your domain or subdomain
   - Application startup file: `passenger_wsgi.py`
   - Application Entry point: `application`
3. Open the app's terminal/command section and install packages:
   ```bash
   pip install -r requirements.txt
   ```
4. Ensure at least one font is available:
   - Upload a `.ttf` font file into the project root, or
   - Make sure system fonts exist on the server.
5. Restart the Python app from cPanel.

After restart, your domain should load the upload page.
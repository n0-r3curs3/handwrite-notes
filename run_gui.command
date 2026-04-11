#!/bin/bash
cd "$(dirname "$0")"
python3 gui.py
osascript -e 'tell application "Terminal" to close front window'
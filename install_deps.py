import os
import sys
import subprocess

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
req = os.path.join(BASE_DIR, "requirements.txt")

print("Python:", sys.executable)
subprocess.check_call([sys.executable, "-m", "pip", "install", "-r", req])
print("Done.")
"""Wait until the API answers /health, then open /docs in the browser (used by Run Backend.bat)."""
from __future__ import annotations

import sys
import time
import urllib.request
import webbrowser

base = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000"
for _ in range(180):
    try:
        urllib.request.urlopen(base + "/health", timeout=2)
        webbrowser.open(base + "/docs")
        break
    except Exception:
        time.sleep(1)

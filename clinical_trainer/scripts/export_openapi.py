"""Write the backend's OpenAPI schema to frontend-contract/openapi.json (no server needed).

    python -m scripts.export_openapi
"""
from __future__ import annotations

import json

from app.backend.main import create_backend_app
from app.config import ROOT


def main() -> None:
    out = ROOT / "frontend-contract" / "openapi.json"
    out.write_text(json.dumps(create_backend_app().openapi(), indent=2) + "\n", encoding="utf-8")
    print(f"wrote {out}")


if __name__ == "__main__":
    main()

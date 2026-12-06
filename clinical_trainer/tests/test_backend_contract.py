"""The frontend contract (frontend-contract/openapi.json) must match the code."""
import json

from app.backend.main import create_backend_app
from app.config import ROOT


def test_openapi_file_is_up_to_date():
    saved = json.loads((ROOT / "frontend-contract" / "openapi.json").read_text(encoding="utf-8"))
    assert saved == json.loads(json.dumps(create_backend_app().openapi())), (
        "API changed: run  python -m scripts.export_openapi  and regenerate api-types.ts (Regenerate Types.bat)"
    )

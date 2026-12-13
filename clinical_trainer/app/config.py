"""Central configuration, read from environment / .env."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

try:  # optional
    from dotenv import load_dotenv

    load_dotenv()
except Exception:  # pragma: no cover
    pass

ROOT = Path(__file__).resolve().parent.parent


@dataclass
class Settings:
    openrouter_api_key: str = field(default_factory=lambda: os.getenv("OPENROUTER_API_KEY", ""))
    model_id: str = field(default_factory=lambda: os.getenv("MODEL_ID", "deepseek/deepseek-v4-flash-0731:free"))
    fallback_model_id: str = field(default_factory=lambda: os.getenv("FALLBACK_MODEL_ID", "openrouter/free"))
    output_mode: str = field(default_factory=lambda: os.getenv("OUTPUT_MODE", "prompted"))  # prompted | tool
    embedder: str = field(default_factory=lambda: os.getenv("EMBEDDER", "default"))  # default | hash
    kb_dir: Path = field(default_factory=lambda: ROOT / os.getenv("KB_DIR", "data/kb"))  # chunks.json + vectors
    lectures_dir: Path = ROOT / "data" / "lectures"
    case_dir: Path = ROOT / "data" / "case"
    placement_questions: int = 10
    llm_timeout_s: float = 60.0


settings = Settings()

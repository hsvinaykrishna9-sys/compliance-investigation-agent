"""Runtime settings, read from environment variables (or a local .env file)."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

try:  # optional: load a local .env if python-dotenv is installed
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:  # pragma: no cover
    pass

ROOT = Path(__file__).resolve().parents[1]


def _api_key() -> str | None:
    # langchain-google-genai reads GOOGLE_API_KEY; accept GEMINI_API_KEY too.
    key = os.getenv("GOOGLE_API_KEY") or os.getenv("GEMINI_API_KEY")
    if key and not os.getenv("GOOGLE_API_KEY"):
        os.environ["GOOGLE_API_KEY"] = key
    return key


@dataclass(frozen=True)
class Settings:
    policies_dir: Path = Path(os.getenv("POLICIES_DIR", ROOT / "data" / "policies"))
    db_path: Path = Path(os.getenv("DB_PATH", ROOT / "data" / "transactions.db"))
    index_dir: Path = Path(os.getenv("INDEX_DIR", ROOT / ".index"))
    # gemini | openai
    llm_provider: str = os.getenv("LLM_PROVIDER", "gemini")
    llm_model: str = os.getenv("LLM_MODEL", "gemini-2.5-flash")
    # local (TF-IDF, no API key needed) | gemini | openai
    embeddings: str = os.getenv("EMBEDDINGS", "local")
    embedding_model: str = os.getenv("EMBEDDING_MODEL", "models/gemini-embedding-001")
    top_k: int = int(os.getenv("TOP_K", "4"))
    max_tool_steps: int = int(os.getenv("MAX_TOOL_STEPS", "8"))


def get_settings() -> Settings:
    _api_key()
    return Settings()


def has_llm_key() -> bool:
    return bool(_api_key() or os.getenv("OPENAI_API_KEY"))

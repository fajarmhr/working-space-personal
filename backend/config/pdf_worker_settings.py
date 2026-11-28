"""File locations for document workers that do not need the HTTP server settings."""
import os
from pathlib import Path


BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("RUANG_DATA_DIR", BASE_DIR.parent / "data")).resolve()

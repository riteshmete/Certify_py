"""Where the project's files are."""

from pathlib import Path

PROJECT_DIR = Path(__file__).parents[2]
ENV_FILE = PROJECT_DIR / ".env"
STATIC_DIR = PROJECT_DIR / "app" / "static"

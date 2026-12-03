

import os
from pathlib import Path
from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(PROJECT_ROOT / ".env")


class Settings:
    APP_NAME = "Repolense"
    GITHUB_TOKEN = os.getenv("GITHUB_TOKEN")
    GITHUB_API_URL = "https://api.github.com"
    CORS_ORIGINS = [
        origin.strip()
        for origin in os.getenv(
            "CORS_ORIGINS",
            "http://localhost:5173",
        ).split(",")
        if origin.strip()
    ]

    MAX_FILES = 3000
    MAX_FILE_SIZE = 1_000_000

    IGNORED_DIRECTORIES = {
        ".git", ".venv", "venv", "__pycache__", "node_modules",
        "dist", "build", ".idea", ".vscode", "coverage",
        ".pytest_cache",
    }

    IGNORED_FILES = {
        "package-lock.json", "yarn.lock", "pnpm-lock.yaml",
        "poetry.lock", "uv.lock",
    }


settings = Settings()

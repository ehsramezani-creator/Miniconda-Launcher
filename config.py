"""Application metadata, settings persistence, and file locations."""

from __future__ import annotations

import contextlib
import json
import os
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

PROJECT_NAME = "Miniconda Launcher Pro"
VERSION = "2.1.0"
AUTHOR = "Ehsan"

MAX_RECENT_FOLDERS = 8
THEMES = ("light", "dark")


def config_dir() -> Path:
    """Return the per-user directory used for settings and error logs."""
    base = os.environ.get("APPDATA")
    root = Path(base) if base else Path.home() / "AppData" / "Roaming"
    return root / "MinicondaLauncher"


def settings_path() -> Path:
    return config_dir() / "settings.json"


def log_dir() -> Path:
    """Return the directory used for per-program launch logs."""
    base = os.environ.get("LOCALAPPDATA")
    root = Path(base) if base else Path.home() / "AppData" / "Local"
    return root / "MinicondaLauncher" / "logs"


def _folder_key(folder: str) -> str:
    return os.path.normcase(os.path.normpath(folder))


def add_recent_folder(
    folders: list[str], folder: str, limit: int = MAX_RECENT_FOLDERS
) -> list[str]:
    """Return a new recent-folder list with ``folder`` first and duplicates removed."""
    folder = os.path.normpath(folder)
    key = _folder_key(folder)
    unique = [item for item in folders if item and _folder_key(item) != key]
    return [folder, *unique][:limit]


@dataclass
class AppSettings:
    """User preferences stored in ``%APPDATA%\\MinicondaLauncher\\settings.json``."""

    conda_executable: str = ""
    project_folder: str = ""
    recent_folders: list[str] = field(default_factory=list)
    selected_prefix: str = ""
    theme: str = "light"
    window_geometry: str = ""

    def remember_folder(self, folder: str) -> None:
        folder = os.path.normpath(folder)
        self.project_folder = folder
        self.recent_folders = add_recent_folder(self.recent_folders, folder)


def _coerce_settings(data: Any) -> AppSettings:
    if not isinstance(data, dict):
        return AppSettings()

    def text(name: str) -> str:
        value = data.get(name)
        return value if isinstance(value, str) else ""

    theme = text("theme")
    if theme not in THEMES:
        theme = "light"

    recent: list[str] = []
    seen: set[str] = set()
    raw_recent = data.get("recent_folders")
    if isinstance(raw_recent, list):
        for item in raw_recent:
            if not (isinstance(item, str) and item.strip()):
                continue
            folder = os.path.normpath(item)
            key = _folder_key(folder)
            if key in seen:
                continue
            seen.add(key)
            recent.append(folder)
            if len(recent) >= MAX_RECENT_FOLDERS:
                break

    return AppSettings(
        conda_executable=text("conda_executable"),
        project_folder=text("project_folder"),
        recent_folders=recent,
        selected_prefix=text("selected_prefix"),
        theme=theme,
        window_geometry=text("window_geometry"),
    )


def load_settings(path: Path | None = None) -> AppSettings:
    """Load settings, falling back to defaults when the file is missing or invalid."""
    path = Path(path) if path is not None else settings_path()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, UnicodeError):
        return AppSettings()
    return _coerce_settings(data)


def save_settings(settings: AppSettings, path: Path | None = None) -> bool:
    """Atomically write settings. Returns False instead of raising on I/O errors."""
    path = Path(path) if path is not None else settings_path()
    temporary = path.with_name(f"{path.name}.tmp")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary.write_text(
            json.dumps(asdict(settings), indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        os.replace(temporary, path)
        return True
    except OSError:
        with contextlib.suppress(OSError):
            temporary.unlink(missing_ok=True)
        return False

"""Conda discovery and environment information for the launcher."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path
from typing import Any


class CondaError(RuntimeError):
    """Raised when Conda cannot be found or returns unusable data."""


class CondaManager:
    def __init__(self, conda_executable: str | None = None) -> None:
        self.info: dict[str, Any] = {}
        self.selected_environment = "base"
        self.conda_executable = conda_executable or self.find_conda_executable()
        self.last_error = ""

    @staticmethod
    def find_conda_executable() -> str | None:
        """Find a real Conda executable instead of relying on a shell alias."""
        candidates = [os.environ.get("CONDA_EXE"), shutil.which("conda")]
        for root in (os.environ.get("CONDA_ROOT"), r"C:\ProgramData\miniconda3"):
            if root:
                candidates.append(str(Path(root) / "Scripts" / "conda.exe"))

        for candidate in candidates:
            if candidate and Path(candidate).is_file():
                return candidate
        return None

    def run(self, *arguments: str, timeout: int = 20) -> subprocess.CompletedProcess[str]:
        if not self.conda_executable:
            raise CondaError(
                "Conda was not found. Set CONDA_EXE or install Miniconda/Anaconda."
            )

        try:
            return subprocess.run(
                [self.conda_executable, *arguments],
                capture_output=True,
                text=True,
                timeout=timeout,
                check=False,
            )
        except OSError as error:
            raise CondaError(f"Could not start Conda: {error}") from error
        except subprocess.TimeoutExpired as error:
            raise CondaError("Conda did not respond within 20 seconds.") from error

    def refresh(self) -> bool:
        """Load Conda information. Returns False and stores a user-safe error on failure."""
        self.last_error = ""
        try:
            result = self.run("info", "--json")
            if result.returncode:
                message = result.stderr.strip() or result.stdout.strip() or "unknown error"
                raise CondaError(f"Conda info failed: {message}")
            data = json.loads(result.stdout)
            if not isinstance(data, dict):
                raise CondaError("Conda returned an unexpected information format.")
        except (CondaError, json.JSONDecodeError) as error:
            self.info = {}
            self.last_error = str(error)
            return False

        self.info = data
        available = {environment["name"] for environment in self.get_environments()}
        active = data.get("active_prefix_name") or "base"
        if self.selected_environment not in available:
            self.selected_environment = active if active in available else "base"
        return True

    def get_conda_version(self) -> str:
        return str(self.info.get("conda_version", ""))

    def get_python_version(self) -> str:
        return str(self.info.get("python_version", ""))

    def get_active_environment(self) -> str:
        return str(self.info.get("active_prefix_name", ""))

    def get_selected_environment(self) -> str:
        return self.selected_environment

    def set_selected_environment(self, name: str) -> None:
        self.selected_environment = name

    def get_environments(self) -> list[dict[str, object]]:
        """Return environments from both current and older Conda JSON formats."""
        names: list[str] = []
        details = self.info.get("envs_details")
        if isinstance(details, dict):
            names.extend(
                str(item.get("name"))
                for item in details.values()
                if isinstance(item, dict) and item.get("name")
            )
        elif isinstance(details, list):
            names.extend(
                str(item.get("name"))
                for item in details
                if isinstance(item, dict) and item.get("name")
            )

        if not names:
            root_prefix = self.info.get("root_prefix")
            for prefix in self.info.get("envs", []):
                if not isinstance(prefix, str):
                    continue
                names.append("base" if prefix == root_prefix else Path(prefix).name)

        # Preserve Conda's ordering while avoiding duplicate names.
        unique_names = list(dict.fromkeys(name for name in names if name))
        return [
            {"name": name, "selected": name == self.selected_environment}
            for name in unique_names
        ]

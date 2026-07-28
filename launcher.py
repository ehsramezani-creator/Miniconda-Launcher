"""Safe process launching for programs associated with a Conda environment."""

from __future__ import annotations

import subprocess
import time
from pathlib import Path


class LauncherError(RuntimeError):
    """Raised when a program cannot be started."""


class Launcher:
    def __init__(self, conda_executable: str | None) -> None:
        self.environment = "base"
        self.conda_executable = conda_executable
        self.processes: dict[str, subprocess.Popen[object]] = {}
        self._vs_code_running = False
        self._vs_code_checked_at = 0.0

    def set_environment(self, environment: str) -> None:
        self.environment = environment

    def execute(self, command: list[str]) -> subprocess.Popen[object]:
        if not self.conda_executable:
            raise LauncherError("Conda is unavailable; select a valid Conda installation first.")
        return self._start([self.conda_executable, "run", "-n", self.environment, *command])

    @staticmethod
    def _start(command: list[str], *, new_console: bool = False) -> subprocess.Popen[object]:
        try:
            # GUI launches must not allocate a visible Command Prompt window.
            # PowerShell is the only command that intentionally needs its own console.
            flags = (
                subprocess.CREATE_NEW_CONSOLE
                if new_console
                else subprocess.CREATE_NO_WINDOW
            )
            return subprocess.Popen(command, creationflags=flags)
        except OSError as error:
            raise LauncherError(f"Could not launch {' '.join(command)}: {error}") from error

    def _launch_conda_program(self, name: str, command: list[str]) -> None:
        self.processes[name] = self.execute(command)

    def launch_jupyterlab(self) -> None:
        self._launch_conda_program("JupyterLab", ["jupyter", "lab"])

    def launch_notebook(self) -> None:
        self._launch_conda_program("Notebook", ["jupyter", "notebook"])

    def launch_vscode(self) -> None:
        self._launch_conda_program("VS Code", ["code", "."])

    def launch_powershell(self) -> None:
        self.processes["PowerShell"] = self._start(["powershell.exe"], new_console=True)

    def launch_anaconda_powershell(self) -> None:
        """Open an interactive PowerShell with the selected Conda environment active."""
        if not self.conda_executable:
            raise LauncherError("Conda is unavailable; select a valid Conda installation first.")

        conda_root = Path(self.conda_executable).parent.parent
        hook = conda_root / "shell" / "condabin" / "conda-hook.ps1"
        if not hook.is_file():
            raise LauncherError(f"Conda PowerShell hook was not found: {hook}")

        # PowerShell single-quoted strings escape an apostrophe by doubling it.
        hook_text = str(hook).replace("'", "''")
        environment = self.environment.replace("'", "''")
        command = f"& '{hook_text}'; conda activate '{environment}'"
        self.processes["Anaconda PowerShell"] = self._start(
            ["powershell.exe", "-NoExit", "-Command", command], new_console=True
        )

    def is_program_running(self, name: str) -> bool:
        if name == "VS Code":
            return self.is_vscode_running()
        process = self.processes.get(name)
        return process is not None and process.poll() is None

    def is_vscode_running(self) -> bool:
        """Check the detached VS Code process at most once every five seconds."""
        if "VS Code" not in self.processes and not self._vs_code_running:
            return False

        now = time.monotonic()
        if now - self._vs_code_checked_at >= 5:
            self._vs_code_running = self.is_process_running("Code.exe")
            self._vs_code_checked_at = now
            process = self.processes.get("VS Code")
            if not self._vs_code_running and process is not None and process.poll() is not None:
                # Do not keep querying tasklist after a launched VS Code instance is closed.
                self.processes.pop("VS Code", None)
        return self._vs_code_running

    @staticmethod
    def is_process_running(image_name: str) -> bool:
        """Check Windows' process table for programs that detach from their launcher."""
        try:
            result = subprocess.run(
                ["tasklist", "/FI", f"IMAGENAME eq {image_name}", "/FO", "CSV", "/NH"],
                capture_output=True,
                text=True,
                check=False,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
        except OSError:
            return False

        # With no match, tasklist reports an INFO line; matching rows begin with the image name.
        return any(
            line.lstrip().lower().startswith(f'"{image_name.lower()}"')
            for line in result.stdout.splitlines()
        )

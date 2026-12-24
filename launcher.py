"""Program launching, log capture, and process tracking for the launcher."""

from __future__ import annotations

import contextlib
import os
import shutil
import subprocess
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import IO, Literal

from conda_manager import CondaEnvironment
from config import log_dir as default_log_dir

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
NEW_CONSOLE = getattr(subprocess, "CREATE_NEW_CONSOLE", 0)

Kind = Literal["conda", "vscode", "powershell"]


class LauncherError(RuntimeError):
    """Raised when a program cannot be launched."""


class ProgramState(str, Enum):
    NOT_STARTED = "Not started"
    RUNNING = "Running"
    STOPPED = "Stopped"
    FAILED = "Failed"


@dataclass(frozen=True)
class ProgramSpec:
    key: str
    label: str
    description: str
    kind: Kind
    command: tuple[str, ...] = ()
    icon: str = ""


PROGRAMS: tuple[ProgramSpec, ...] = (
    ProgramSpec(
        key="jupyterlab",
        label="JupyterLab",
        description="Notebooks and consoles in your browser",
        kind="conda",
        command=("jupyter", "lab"),
        icon="jupyter.png",
    ),
    ProgramSpec(
        key="notebook",
        label="Jupyter Notebook",
        description="Classic notebook interface in your browser",
        kind="conda",
        command=("jupyter", "notebook"),
        icon="jupyter.png",
    ),
    ProgramSpec(
        key="vscode",
        label="VS Code",
        description="Open the project folder in a new window",
        kind="vscode",
        icon="vscode.png",
    ),
    ProgramSpec(
        key="powershell",
        label="PowerShell",
        description="New PowerShell with this environment active",
        kind="powershell",
        icon="powershell.png",
    ),
)

PROGRAM_BY_KEY: dict[str, ProgramSpec] = {program.key: program for program in PROGRAMS}


@dataclass(frozen=True)
class ExitEvent:
    """Emitted once when a tracked program exits without a user-requested stop."""

    key: str
    label: str
    returncode: int
    log_path: Path | None
    stopped_by_user: bool = False


@dataclass
class ManagedProcess:
    spec: ProgramSpec
    process: subprocess.Popen[bytes]
    log_path: Path | None = None
    log_handle: IO[bytes] | None = None
    started_at: float = 0.0
    stop_requested: bool = False
    exit_reported: bool = False


def _ps_quote(value: object) -> str:
    """Quote a value as a PowerShell single-quoted string."""
    return "'" + str(value).replace("'", "''") + "'"


def find_vscode_command() -> str | None:
    """Locate the VS Code CLI (``code``) on PATH or in standard install folders."""
    candidates: list[str] = []
    for name in ("code", "code.cmd"):
        found = shutil.which(name)
        if found:
            candidates.append(found)

    env = os.environ
    local_app_data = env.get("LOCALAPPDATA")
    program_files = env.get("ProgramFiles")
    program_files_x86 = env.get("ProgramFiles(x86)")
    roots: list[str] = []
    if local_app_data:
        roots.append(str(Path(local_app_data) / "Programs" / "Microsoft VS Code"))
    if program_files:
        roots.append(str(Path(program_files) / "Microsoft VS Code"))
    if program_files_x86:
        roots.append(str(Path(program_files_x86) / "Microsoft VS Code"))
    for root in roots:
        candidates.extend([str(Path(root) / "bin" / "code.cmd"), str(Path(root) / "Code.exe")])

    for candidate in candidates:
        if candidate and Path(candidate).is_file():
            return candidate
    return None


class Launcher:
    """Launch programs in the selected environment and track their processes."""

    def __init__(
        self,
        conda_executable: str | None = None,
        log_dir: Path | None = None,
        folder: Path | str | None = None,
    ) -> None:
        self.conda_executable = conda_executable
        self.environment: CondaEnvironment | None = None
        self.log_dir = Path(log_dir) if log_dir is not None else default_log_dir()
        self.folder = Path(folder) if folder is not None else Path.home()
        self._managed: dict[str, ManagedProcess] = {}

    def set_conda_executable(self, conda_executable: str | None) -> None:
        self.conda_executable = conda_executable

    def set_environment(self, environment: CondaEnvironment | None) -> None:
        self.environment = environment

    def set_folder(self, folder: Path | str) -> None:
        self.folder = Path(folder)

    @staticmethod
    def _spec(key: str) -> ProgramSpec:
        try:
            return PROGRAM_BY_KEY[key]
        except KeyError as error:
            raise LauncherError(f"Unknown program: {key}") from error

    def _conda_hook(self) -> Path | None:
        if not self.conda_executable:
            return None
        hook = Path(self.conda_executable).parent.parent / "shell" / "condabin" / "conda-hook.ps1"
        return hook if hook.is_file() else None

    def _require_conda(self) -> str:
        if not self.conda_executable:
            raise LauncherError("Conda is unavailable. Locate conda.exe in Settings and try again.")
        if not Path(self.conda_executable).is_file():
            raise LauncherError(f"Conda executable was not found: {self.conda_executable}")
        return self.conda_executable

    def _require_environment(self) -> CondaEnvironment:
        if self.environment is None:
            raise LauncherError("Select a Conda environment first.")
        if not Path(self.environment.prefix).is_dir():
            raise LauncherError(f"Environment folder was not found: {self.environment.prefix}")
        return self.environment

    def availability(self, key: str) -> str:
        """Return an empty string when launch prerequisites are met, else a short reason."""
        spec = self._spec(key)
        if spec.kind in ("conda", "powershell"):
            if not self.conda_executable:
                return "Conda not configured"
            if not Path(self.conda_executable).is_file():
                return "Conda executable not found"
            if self.environment is None:
                return "Select an environment first"
            if not Path(self.environment.prefix).is_dir():
                return "Environment folder is missing"
            if spec.kind == "powershell":
                return "" if self._conda_hook() is not None else "Conda PowerShell hook not found"

            scripts = Path(self.environment.prefix) / "Scripts"
            if spec.key == "jupyterlab":
                names = ("jupyter-lab.exe", "jupyter.exe")
                label = "JupyterLab"
            else:
                names = ("jupyter-notebook.exe", "jupyter.exe")
                label = "Jupyter Notebook"
            if not any((scripts / name).is_file() for name in names):
                return f"{label} is not installed in this environment"
            return ""

        if spec.kind == "vscode":
            return "" if find_vscode_command() else "VS Code command not found on PATH"
        return f"Unsupported program type: {spec.kind}"

    def build_command(self, key: str) -> tuple[list[str], bool]:
        """Return ``(argv, new_console)`` for a launch without starting it."""
        spec = self._spec(key)
        if not self.folder.is_dir():
            raise LauncherError(f"Project folder was not found: {self.folder}")

        if spec.kind == "conda":
            conda = self._require_conda()
            environment = self._require_environment()
            return (
                [
                    conda,
                    "run",
                    "--no-capture-output",
                    "-p",
                    environment.prefix,
                    *spec.command,
                ],
                False,
            )

        if spec.kind == "vscode":
            code = find_vscode_command()
            if not code:
                raise LauncherError(
                    "VS Code command (code) was not found. Install VS Code or add its "
                    "bin folder to PATH."
                )
            return [code, "--new-window", "--wait", str(self.folder)], False

        if spec.kind == "powershell":
            conda = self._require_conda()
            environment = self._require_environment()
            hook = self._conda_hook()
            if hook is None:
                raise LauncherError(
                    "Conda PowerShell hook was not found under "
                    f"{Path(conda).parent.parent / 'shell' / 'condabin'}"
                )
            script = "; ".join(
                [
                    f"& {_ps_quote(hook)}",
                    f"conda activate {_ps_quote(environment.prefix)}",
                    f"Set-Location -LiteralPath {_ps_quote(self.folder)}",
                ]
            )
            return (
                ["powershell.exe", "-NoLogo", "-NoExit", "-Command", script],
                True,
            )

        raise LauncherError(f"Unsupported program type: {spec.kind}")

    def _open_log(self, spec: ProgramSpec, command: list[str]) -> tuple[Path, IO[bytes]]:
        try:
            self.log_dir.mkdir(parents=True, exist_ok=True)
        except OSError as error:
            raise LauncherError(f"Could not create log folder: {error}") from error
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        counter = 1
        while True:
            suffix = "" if counter == 1 else f"-{counter}"
            path = self.log_dir / f"{spec.key}-{stamp}{suffix}.log"
            try:
                handle = path.open("xb")
                break
            except FileExistsError:
                counter += 1
            except OSError as error:
                raise LauncherError(f"Could not create log file: {error}") from error
        environment = self.environment
        environment_line = (
            f"{environment.label} ({environment.prefix})" if environment is not None else "(none)"
        )
        header = "\n".join(
            [
                "Miniconda Launcher Pro",
                f"Program     : {spec.label}",
                f"Started     : {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
                f"Folder      : {self.folder}",
                f"Environment : {environment_line}",
                f"Command     : {subprocess.list2cmdline(command)}",
                "-" * 68,
                "",
            ]
        )
        try:
            handle.write(header.encode("utf-8"))
            handle.flush()
        except OSError as error:
            with contextlib.suppress(OSError):
                handle.close()
            with contextlib.suppress(OSError):
                path.unlink(missing_ok=True)
            raise LauncherError(f"Could not write log file: {error}") from error
        return path, handle

    @staticmethod
    def _close_handle(managed: ManagedProcess) -> None:
        if managed.log_handle is not None:
            with contextlib.suppress(OSError):
                managed.log_handle.close()
            managed.log_handle = None

    def launch(self, key: str) -> ManagedProcess:
        """Start a program and return its managed process entry."""
        spec = self._spec(key)
        existing = self._managed.get(key)
        if existing is not None:
            if existing.process.poll() is None:
                raise LauncherError(f"{spec.label} is already running. Stop it first.")
            self._close_handle(existing)

        command, new_console = self.build_command(key)
        log_path: Path | None = None
        log_handle: IO[bytes] | None = None
        if new_console:
            popen_kwargs: dict[str, object] = {
                "cwd": str(self.folder),
                "creationflags": NEW_CONSOLE,
            }
        else:
            log_path, log_handle = self._open_log(spec, command)
            popen_kwargs = {
                "cwd": str(self.folder),
                "creationflags": NO_WINDOW,
                "stdin": subprocess.DEVNULL,
                "stdout": log_handle,
                "stderr": subprocess.STDOUT,
            }

        try:
            process = subprocess.Popen(command, **popen_kwargs)
        except OSError as error:
            if log_handle is not None:
                try:
                    log_handle.write(f"Launch error: {error}\n".encode())
                    log_handle.flush()
                except OSError:
                    pass
                with contextlib.suppress(OSError):
                    log_handle.close()
            raise LauncherError(f"Could not launch {spec.label}: {error}") from error

        managed = ManagedProcess(
            spec=spec,
            process=process,
            log_path=log_path,
            log_handle=log_handle,
            started_at=datetime.now().timestamp(),
        )
        self._managed[key] = managed
        return managed

    def poll(self) -> list[ExitEvent]:
        """Close finished logs and return events for newly exited, non-stopped programs."""
        events: list[ExitEvent] = []
        for managed in self._managed.values():
            if managed.exit_reported:
                continue
            code = managed.process.poll()
            if code is None:
                continue
            managed.exit_reported = True
            self._close_handle(managed)
            if not managed.stop_requested:
                events.append(
                    ExitEvent(
                        key=managed.spec.key,
                        label=managed.spec.label,
                        returncode=code,
                        log_path=managed.log_path,
                    )
                )
        return events

    def get_state(self, key: str) -> ProgramState:
        managed = self._managed.get(key)
        if managed is None:
            return ProgramState.NOT_STARTED
        code = managed.process.poll()
        if code is None:
            return ProgramState.RUNNING
        if managed.stop_requested or code == 0:
            return ProgramState.STOPPED
        return ProgramState.FAILED

    def get_managed(self, key: str) -> ManagedProcess | None:
        return self._managed.get(key)

    def get_log_path(self, key: str) -> Path | None:
        managed = self._managed.get(key)
        return managed.log_path if managed is not None else None

    def read_log(self, key: str, limit: int | None = None) -> str:
        """Read a program log, optionally returning only its last ``limit`` characters."""
        managed = self._managed.get(key)
        if managed is None or managed.log_path is None:
            return ""
        try:
            text = managed.log_path.read_text(encoding="utf-8", errors="replace")
        except OSError as error:
            return f"Could not read log file: {error}"
        if limit is not None and len(text) > limit:
            return "…\n" + text[-limit:]
        return text

    def log_tail(self, key: str, max_lines: int = 10, max_chars: int = 1400) -> str:
        text = self.read_log(key)
        if not text.strip():
            return ""
        lines = text.rstrip().splitlines()
        tail = "\n".join(lines[-max_lines:])
        if len(tail) > max_chars:
            tail = "…" + tail[-(max_chars - 1) :]
        return tail

    def stop(self, key: str) -> bool:
        """Force-stop a running program and its child processes."""
        managed = self._managed.get(key)
        if managed is None or managed.process.poll() is not None:
            return False
        managed.stop_requested = True
        pid = managed.process.pid
        with contextlib.suppress(OSError, subprocess.SubprocessError):
            subprocess.run(
                ["taskkill", "/PID", str(pid), "/T", "/F"],
                capture_output=True,
                text=True,
                check=False,
                timeout=10,
                creationflags=NO_WINDOW,
            )
        try:
            if managed.process.poll() is None:
                managed.process.terminate()
        except OSError:
            pass
        return True

    def shutdown(self) -> None:
        """Close log handles without stopping programs that are still running."""
        for managed in self._managed.values():
            self._close_handle(managed)

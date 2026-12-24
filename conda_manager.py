"""Conda discovery, environment metadata, and refresh snapshots."""

from __future__ import annotations

import json
import ntpath
import os
import shutil
import subprocess
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


class CondaError(RuntimeError):
    """Raised when Conda cannot be found or returns unusable data."""


def prefix_key(prefix: str) -> str:
    """Return a case-insensitive comparison key for an environment prefix."""
    return ntpath.normcase(ntpath.normpath(prefix))


@dataclass(frozen=True)
class CondaEnvironment:
    """A Conda environment identified by its unique prefix directory."""

    name: str
    prefix: str
    is_base: bool = False
    active: bool = False
    label: str = ""

    def __post_init__(self) -> None:
        if not self.label:
            default_label = "base (root)" if self.is_base else self.name
            object.__setattr__(self, "label", default_label)


@dataclass(frozen=True)
class CondaSnapshot:
    """The result of querying Conda, produced without mutating manager state."""

    ok: bool
    conda_executable: str | None = None
    info: dict[str, Any] = field(default_factory=dict)
    environments: tuple[CondaEnvironment, ...] = ()
    error: str = ""

    @property
    def active_prefix(self) -> str:
        if not self.ok:
            return ""
        for environment in self.environments:
            if environment.active:
                return environment.prefix
        return ""


def _basename(prefix: str) -> str:
    return ntpath.basename(ntpath.normpath(prefix))


def _looks_like_path(value: str) -> bool:
    return bool(value) and (ntpath.isabs(value) or "\\" in value or "/" in value)


def _clean_error(message: str, limit: int = 700) -> str:
    cleaned = " ".join(message.split())
    if len(cleaned) > limit:
        return cleaned[: limit - 1] + "…"
    return cleaned


def parse_environments(info: Mapping[str, Any]) -> tuple[CondaEnvironment, ...]:
    """Build environments from current and legacy ``conda info --json`` formats."""
    root = info.get("root_prefix")
    root = root if isinstance(root, str) else ""
    root_key = prefix_key(root) if root else ""

    def is_root(prefix: str) -> bool:
        return bool(root_key and prefix and prefix_key(prefix) == root_key)

    def name_from_prefix(prefix: str) -> str:
        if is_root(prefix):
            return "base"
        return _basename(prefix) or prefix

    raw_envs = info.get("envs")
    envs_list = (
        [item for item in raw_envs if isinstance(item, str) and item]
        if isinstance(raw_envs, list)
        else []
    )

    raw: list[tuple[str, str, bool, bool]] = []
    details = info.get("envs_details")

    if isinstance(details, dict):
        for index, (key, item) in enumerate(details.items()):
            if not isinstance(item, dict):
                continue
            prefix_value = item.get("prefix") or item.get("path")
            prefix = prefix_value if isinstance(prefix_value, str) else ""
            if not prefix and isinstance(key, str):
                if _looks_like_path(key):
                    prefix = key
                elif index < len(envs_list):
                    prefix = envs_list[index]
                else:
                    prefix = key
            name_value = item.get("name")
            name = name_value if isinstance(name_value, str) and name_value else ""
            base_flag = bool(item.get("base")) or name == "base" or is_root(prefix)
            if base_flag:
                name = "base"
            elif not name:
                name = name_from_prefix(prefix)
            if prefix:
                raw.append((name, prefix, base_flag, bool(item.get("active"))))
    elif isinstance(details, list):
        for index, item in enumerate(details):
            if not isinstance(item, dict):
                continue
            prefix_value = item.get("prefix") or item.get("path")
            prefix = prefix_value if isinstance(prefix_value, str) else ""
            if not prefix and index < len(envs_list):
                prefix = envs_list[index]
            name_value = item.get("name")
            name = name_value if isinstance(name_value, str) and name_value else ""
            base_flag = bool(item.get("base")) or name == "base" or is_root(prefix)
            if base_flag:
                name = "base"
            elif not name:
                name = name_from_prefix(prefix)
            if name and prefix:
                raw.append((name, prefix, base_flag, bool(item.get("active"))))

    seen = {prefix_key(prefix) for _name, prefix, _base, _active in raw}
    for prefix in envs_list:
        if prefix_key(prefix) in seen:
            continue
        seen.add(prefix_key(prefix))
        raw.append((name_from_prefix(prefix), prefix, is_root(prefix), False))

    deduped: list[tuple[str, str, bool, bool]] = []
    seen.clear()
    for name, prefix, base_flag, active_flag in raw:
        key = prefix_key(prefix)
        if key in seen:
            continue
        seen.add(key)
        deduped.append((name, prefix, base_flag, active_flag))

    generic_parents = {"envs", "env"}

    def _name_for_label(prefix: str) -> str:
        """Pick the nearest meaningful parent folder to disambiguate a duplicate."""
        normalized = ntpath.normpath(prefix).replace("/", "\\")
        parent_parts = [part for part in normalized.split("\\") if part][:-1]
        for part in reversed(parent_parts):
            if part.casefold() not in generic_parents:
                return part
        return ""

    duplicate_names: dict[str, list[str]] = {}
    for name, prefix, base_flag, _active_flag in deduped:
        if not base_flag:
            duplicate_names.setdefault(name, []).append(prefix)

    disambiguated: dict[str, str] = {}
    for prefixes in duplicate_names.values():
        if len(prefixes) < 2:
            continue
        proposed = [_name_for_label(prefix) for prefix in prefixes]
        counts: dict[str, int] = {}
        for item in proposed:
            key = item.casefold()
            counts[key] = counts.get(key, 0) + 1
        for prefix, item in zip(prefixes, proposed, strict=False):
            if item and counts.get(item.casefold()) == 1:
                disambiguated[prefix_key(prefix)] = item
            else:
                disambiguated[prefix_key(prefix)] = ntpath.normpath(prefix)

    environments: list[CondaEnvironment] = []
    for name, prefix, base_flag, active_flag in deduped:
        if base_flag:
            label = "base (root)"
        elif prefix_key(prefix) in disambiguated:
            label = f"{name} ({disambiguated[prefix_key(prefix)]})"
        else:
            label = name
        environments.append(
            CondaEnvironment(
                name=name,
                prefix=prefix,
                is_base=base_flag,
                active=active_flag,
                label=label,
            )
        )

    active_prefix = info.get("active_prefix")
    active_prefix = active_prefix if isinstance(active_prefix, str) else ""
    active_name = info.get("active_prefix_name")
    active_name = active_name if isinstance(active_name, str) else ""

    if not environments:
        return ()

    # ``active_prefix`` (and older ``active_prefix_name``) is authoritative.
    active_key = prefix_key(active_prefix) if active_prefix else ""
    if active_key or active_name:
        marked: list[CondaEnvironment] = []
        for environment in environments:
            is_active = bool(
                (active_key and prefix_key(environment.prefix) == active_key)
                or (not active_key and active_name and environment.name == active_name)
            )
            if is_active != environment.active:
                environment = CondaEnvironment(
                    name=environment.name,
                    prefix=environment.prefix,
                    is_base=environment.is_base,
                    active=is_active,
                    label=environment.label,
                )
            marked.append(environment)
        environments = marked

    return tuple(environments)


class CondaManager:
    """Discovers Conda and stores the currently loaded environments."""

    def __init__(self, conda_executable: str | None = None, timeout: int = 30) -> None:
        self.conda_executable: str | None = conda_executable or self.find_conda_executable()
        self.timeout = timeout
        self.info: dict[str, Any] = {}
        self.environments: list[CondaEnvironment] = []
        self.selected_prefix: str = ""
        self.last_error: str = ""
        self.last_refresh_succeeded = False

    @staticmethod
    def find_conda_executable(
        environ: Mapping[str, str] | None = None,
        which: Any = None,
        is_file: Any = None,
    ) -> str | None:
        """Locate ``conda.exe`` in a standard install, falling back to ``PATH``."""
        env = os.environ if environ is None else environ
        which = shutil.which if which is None else which
        is_file = os.path.isfile if is_file is None else is_file

        candidates: list[str] = []
        conda_exe = env.get("CONDA_EXE")
        if conda_exe:
            candidates.append(conda_exe)

        conda_root = (env.get("CONDA_ROOT") or "").strip()
        if conda_root:
            candidates.append(str(Path(conda_root) / "Scripts" / "conda.exe"))

        found_on_path = which("conda")
        if found_on_path:
            candidates.append(found_on_path)

        roots: list[str] = []
        user_profile = env.get("USERPROFILE")
        local_app_data = env.get("LOCALAPPDATA")
        program_data = env.get("PROGRAMDATA") or r"C:\ProgramData"
        program_files = env.get("ProgramFiles")

        if user_profile:
            roots.extend(
                [
                    str(Path(user_profile) / "miniconda3"),
                    str(Path(user_profile) / "anaconda3"),
                    str(Path(user_profile) / "Miniconda3"),
                    str(Path(user_profile) / "Anaconda3"),
                ]
            )
        if local_app_data:
            roots.extend(
                [
                    str(Path(local_app_data) / "miniconda3"),
                    str(Path(local_app_data) / "anaconda3"),
                    str(Path(local_app_data) / "Continuum" / "anaconda3"),
                ]
            )
        roots.extend(
            [
                str(Path(program_data) / "miniconda3"),
                str(Path(program_data) / "anaconda3"),
                r"C:\Miniconda3",
                r"C:\Anaconda3",
            ]
        )
        if program_files:
            roots.extend(
                [
                    str(Path(program_files) / "miniconda3"),
                    str(Path(program_files) / "anaconda3"),
                ]
            )

        for root in roots:
            candidates.append(str(Path(root) / "Scripts" / "conda.exe"))

        checked: set[str] = set()
        for candidate in candidates:
            if not candidate:
                continue
            key = os.path.normcase(os.path.normpath(candidate))
            if key in checked:
                continue
            checked.add(key)
            if is_file(candidate):
                return candidate
        return None

    def _run(
        self, executable: str, *arguments: str, timeout: int | None = None
    ) -> subprocess.CompletedProcess[str]:
        timeout = self.timeout if timeout is None else timeout
        try:
            return subprocess.run(
                [executable, *arguments],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout,
                check=False,
                stdin=subprocess.DEVNULL,
                creationflags=NO_WINDOW,
            )
        except OSError as error:
            raise CondaError(f"Could not start Conda: {error}") from error
        except subprocess.TimeoutExpired as error:
            raise CondaError(f"Conda did not respond within {timeout} seconds.") from error

    def run(self, *arguments: str, timeout: int | None = None) -> subprocess.CompletedProcess[str]:
        """Run the configured Conda executable, raising CondaError on failure."""
        executable = self.conda_executable
        if not executable:
            raise CondaError(
                "Conda was not found. Install Miniconda/Anaconda or choose conda.exe in Settings."
            )
        return self._run(executable, *arguments, timeout=timeout)

    def query_snapshot(self) -> CondaSnapshot:
        """Query Conda and return a snapshot without mutating this manager."""
        executable = self.conda_executable
        if executable:
            if not os.path.isfile(executable):
                return CondaSnapshot(
                    ok=False,
                    conda_executable=executable,
                    error=f"Configured Conda executable was not found: {executable}",
                )
        else:
            executable = self.find_conda_executable()
            if not executable:
                return CondaSnapshot(
                    ok=False,
                    conda_executable=None,
                    error=(
                        "Conda was not found. Install Miniconda/Anaconda or choose "
                        "conda.exe in Settings."
                    ),
                )

        try:
            result = self._run(executable, "info", "--json")
            if result.returncode:
                message = (
                    (result.stderr or "").strip()
                    or (result.stdout or "").strip()
                    or "unknown error"
                )
                raise CondaError(f"Conda info failed: {_clean_error(message)}")
            try:
                data = json.loads(result.stdout)
            except json.JSONDecodeError as error:
                raise CondaError("Conda returned invalid JSON information.") from error
            if not isinstance(data, dict):
                raise CondaError("Conda returned an unexpected information format.")
        except CondaError as error:
            return CondaSnapshot(ok=False, conda_executable=executable, error=str(error))

        return CondaSnapshot(
            ok=True,
            conda_executable=executable,
            info=data,
            environments=parse_environments(data),
        )

    def apply_snapshot(self, snapshot: CondaSnapshot, preferred_prefix: str | None = None) -> bool:
        """Apply a snapshot on the UI thread, keeping previous data on failure."""
        if not snapshot.ok:
            self.last_error = snapshot.error or "Conda refresh failed."
            self.last_refresh_succeeded = False
            return False

        self.last_error = ""
        self.last_refresh_succeeded = True
        self.conda_executable = snapshot.conda_executable or self.conda_executable
        self.info = dict(snapshot.info)
        self.environments = list(snapshot.environments)

        available = {prefix_key(env.prefix): env for env in self.environments}
        candidates = [preferred_prefix or "", self.selected_prefix, snapshot.active_prefix]
        selected = ""
        for candidate in candidates:
            if candidate and prefix_key(candidate) in available:
                selected = available[prefix_key(candidate)].prefix
                break
        if not selected and self.environments:
            selected = self.environments[0].prefix
        self.selected_prefix = selected
        return True

    def refresh(self) -> bool:
        """Synchronously refresh Conda data. Prefer query_snapshot off the UI thread."""
        return self.apply_snapshot(self.query_snapshot())

    def set_conda_executable(self, executable: str | None) -> bool:
        """Set the Conda executable (or None for auto-detection). Returns True if changed."""
        executable = executable or None
        if executable == self.conda_executable:
            return False
        self.conda_executable = executable
        self.info = {}
        self.environments = []
        self.selected_prefix = ""
        self.last_error = ""
        self.last_refresh_succeeded = False
        return True

    def get_conda_version(self) -> str:
        return str(self.info.get("conda_version", ""))

    def get_python_version(self) -> str:
        return str(self.info.get("python_version", ""))

    def get_environments(self) -> list[CondaEnvironment]:
        return list(self.environments)

    @property
    def selected_environment(self) -> CondaEnvironment | None:
        if not self.selected_prefix:
            return None
        for environment in self.environments:
            if environment.prefix == self.selected_prefix:
                return environment
        return None

    @property
    def active_environment(self) -> CondaEnvironment | None:
        for environment in self.environments:
            if environment.active:
                return environment
        return None

    def get_active_environment(self) -> CondaEnvironment | None:
        return self.active_environment

    def select_environment(self, prefix: str) -> CondaEnvironment:
        """Select an environment by prefix. Raises CondaError if it is unknown."""
        key = prefix_key(prefix)
        for environment in self.environments:
            if prefix_key(environment.prefix) == key:
                self.selected_prefix = environment.prefix
                return environment
        raise CondaError(f"Environment was not found: {prefix}")

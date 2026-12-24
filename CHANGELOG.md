# Changelog

All notable changes to this project are documented in this file.

## [2.1.0] - 2026-12-24

### Added

- Settings dialog for choosing a `conda.exe` path or returning to automatic
  detection.
- Conda discovery for per-user and system installations (`CONDA_EXE`,
  `CONDA_ROOT`, `PATH`, `%USERPROFILE%`, `%LOCALAPPDATA%`, `%PROGRAMDATA%`,
  `%ProgramFiles%`).
- Prefix-based environment identity, duplicate-name disambiguation, and an
  `active` badge for the currently active environment.
- Environment filter and a selected-environment detail card in the sidebar.
- Project folder picker with recent folders; every launch uses the chosen folder
  as its working directory.
- Program cards with live `Stopped` / `Running` / `Failed` status, availability
  messages, **Launch**, **Stop**, and **Log** controls.
- Per-program launch logs under `%LOCALAPPDATA%\MinicondaLauncher\logs`, a log
  viewer window, and an exit dialog with the log tail and path on failure.
- Light and dark themes, persistent settings, saved window geometry, and an
  `errors.log` for unexpected UI callback exceptions.
- Unit tests for settings, Conda discovery/parsing/snapshots, and the launcher;
  GitHub Actions CI across Python 3.10–3.14; Ruff lint/format configuration.
- MIT `LICENSE`, project metadata in `pyproject.toml`, and expanded
  documentation.

### Changed

- The program list is now JupyterLab, Jupyter Notebook, VS Code, and PowerShell.
  Jupyter programs run through
  `conda run --no-capture-output -p <prefix> <command>`.
- VS Code launches with `code --new-window --wait <folder>`, so its status
  tracks the VS Code window and **Stop** can close it.
- Conda metadata parsing supports current `envs_details` output (dictionary or
  list) and falls back to the older `envs` list format.
- The interface was rebuilt with a header, themed Tk/ttk styles, sidebar, and
  status bar.
- Unused icon files were removed; only the four program icons and the app icon
  remain.

### Fixed

- Per-user Conda installations were not found when only system locations were
  searched.
- Environments with the same name collided because they were tracked by name
  instead of prefix.
- Background refresh could block or leave the UI stuck on loading, and an
  exception in the worker produced no usable error state.
- Failed refreshes discarded the previously loaded environment list.
- VS Code running state was wrong because it relied on a global `tasklist`
  check; status is now tied to the launched process.
- Launched Jupyter processes had no captured output or early-failure reporting.
- Program launches ignored the project folder and could pick the wrong
  environment.
- Settings and window state were not persisted between sessions.

## [2.0.0] - 2026-07-28

### Added

- A `main.pyw` entry point for GUI-only Windows execution.
- Conda refresh control and user-facing error feedback.
- Unit tests for Conda environment parsing.
- GitHub-ready documentation and repository configuration.

### Changed

- Conda discovery now uses an explicit executable instead of a shell alias.
- Launcher commands no longer use `shell=True` or a hard-coded Conda root path.
- Conda refresh now runs in a background worker.
- Process status polling is less frequent and VS Code checks are cached.
- Jupyter and VS Code launch without visible Command Prompt windows.

### Fixed

- Anaconda PowerShell now remains open with the selected environment activated.
- VS Code status is based on the actual `Code.exe` process.

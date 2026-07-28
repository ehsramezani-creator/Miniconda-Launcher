# Changelog

All notable changes to this project are documented in this file.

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

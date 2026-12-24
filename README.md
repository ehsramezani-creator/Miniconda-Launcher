# Miniconda Launcher Pro

A Windows desktop dashboard for browsing Conda environments and launching
JupyterLab, Jupyter Notebook, VS Code, and an activated PowerShell in a selected
environment and project folder.

Version **2.1.0** · Windows · Python 3.10+ · standard library only

## Features

- **Reliable Conda discovery** — finds Miniconda and Anaconda installed for the
  current user or for all users, and lets you point the app at any `conda.exe`
  from **Settings**.
- **Environment selection by prefix** — each environment is identified by its
  unique prefix path, so environments with the same name in different locations
  no longer overwrite each other. Duplicate names are disambiguated in the list.
- **Non-blocking refresh** — Conda is queried on a background thread. The
  interface stays responsive, exceptions in the worker are contained, and a
  failed refresh keeps the environments that were already loaded.
- **Environment search and details** — filter the sidebar list and see the
  selected environment's prefix and an `active` badge when applicable.
- **Project folder picker** — choose a working folder once (or pick from recent
  folders); every launched program starts in that folder.
- **Live program cards** — each program has a status badge (`Stopped`,
  `Running`, or `Failed`), **Launch**, **Stop**, and **Log** controls.
  Unavailable programs explain what is missing instead of failing at launch.
- **Stop child processes** — **Stop** terminates the tracked process tree with
  `taskkill /PID <pid> /T /F`, with a terminate fallback.
- **Per-program logs** — JupyterLab, Jupyter Notebook, and VS Code output is
  captured to per-run log files and can be viewed in a log window. A non-zero
  exit shows a dialog with the last lines of output.
- **Light and dark themes** — switch in the header; the choice is saved.
- **Persistent settings** — theme, Conda location, project folder, recent
  folders, last selected environment, and window geometry are stored between
  sessions.
- **Error reporting** — unexpected Tkinter callback exceptions are written to an
  error log and shown in a dialog instead of disappearing silently.

## Requirements

- Windows 10 or Windows 11
- Python 3.10 or newer with Tkinter (included in the python.org Windows
  installer)
- Miniconda or Anaconda

Optional launch targets:

| Program | Requirement |
| --- | --- |
| JupyterLab | `jupyter-lab.exe` or `jupyter.exe` in the selected environment's `Scripts` folder |
| Jupyter Notebook | `jupyter-notebook.exe` or `jupyter.exe` in the selected environment's `Scripts` folder |
| VS Code | the `code` / `code.cmd` CLI on `PATH` or a standard VS Code installation |
| PowerShell | `powershell.exe` (built into Windows) and Conda's `shell\condabin\conda-hook.ps1` |

There are no third-party runtime dependencies; `requirements.txt` is
intentionally empty.

## Getting started

```powershell
git clone https://github.com/ehsramezani-creator/Miniconda-Launcher.git
cd Miniconda-Launcher
```

Run the app with either:

- **File Explorer:** double-click `main.pyw` (no console window appears), or
- **Terminal:** `python main.py`

You can create a Windows shortcut to `main.pyw` if you want it on the desktop or
Start menu.

## Using the launcher

1. **Choose an environment.** Click **Refresh** to reload environments from
   Conda. Select an environment in the sidebar. The detail card shows its
   prefix and marks the currently active Conda environment.
2. **Choose a project folder.** Type or paste a path in the folder box, pick a
   previous folder from the drop-down, or click **Browse...**. Programs start
   with this folder as their working directory.
3. **Launch a program.** Click **Launch** on a program card. While it runs, the
   card shows `Running`, **Launch** is disabled, and **Stop** is available.
   Closing a program normally returns it to `Stopped`.
4. **Inspect or stop a run.** Click **Log** to open the captured output for the
   most recent Jupyter or VS Code run. Click **Stop** to end the program and its
   child processes.
5. **Adjust settings.** Click **Settings** to choose a specific `conda.exe`, or
   leave the field blank for automatic detection. Use **Dark mode** /
   **Light mode** in the header to switch themes.

## How Conda is discovered

When no custom executable is saved, Conda is searched in this order:

1. `%CONDA_EXE%`
2. `%CONDA_ROOT%\Scripts\conda.exe`
3. `conda` on `PATH`
4. `%USERPROFILE%\miniconda3`, `anaconda3`, `Miniconda3`, `Anaconda3`
5. `%LOCALAPPDATA%\miniconda3`, `anaconda3`, `Continuum\anaconda3`
6. `%PROGRAMDATA%\miniconda3`, `anaconda3`
7. `C:\Miniconda3`, `C:\Anaconda3`
8. `%ProgramFiles%\miniconda3`, `anaconda3`

In each standard root, `<root>\Scripts\conda.exe` is checked. If detection
still fails, open **Settings** and select your `conda.exe` directly.

## Data locations

| What | Location |
| --- | --- |
| Settings | `%APPDATA%\MinicondaLauncher\settings.json` |
| Unexpected error log | `%APPDATA%\MinicondaLauncher\errors.log` |
| Program run logs | `%LOCALAPPDATA%\MinicondaLauncher\logs\<program>-<timestamp>.log` |

Settings are written atomically. If the settings file is missing, unreadable, or
malformed, the app falls back to defaults without crashing.

## Troubleshooting

- **"Conda was not found"** — set the `CONDA_EXE` environment variable to your
  `conda.exe`, or use **Settings → Browse...** to select it. A saved Settings
  path always takes priority over auto-detection.
- **"JupyterLab is not installed in this environment"** — install it into the
  selected environment, for example
  `conda install -n <env> jupyterlab` or `conda install -n <env> notebook`.
- **"VS Code command not found on PATH"** — install VS Code and make sure the
  `code` command is available (VS Code's *Shell Command: Install 'code' command
  in PATH* command), or use a standard per-user/system installation path.
- **"Conda PowerShell hook not found"** — the selected `conda.exe` does not have
  `shell\condabin\conda-hook.ps1` next to it. Verify the Conda location in
  **Settings**.
- **A refresh failed** — the message and dialog show the Conda error. Previously
  loaded environments remain usable; fix the installation and click **Refresh**.
- **Unexpected error dialog** — the traceback is appended to
  `%APPDATA%\MinicondaLauncher\errors.log`; include that file when reporting an
  issue.

## Development

Project layout:

| File | Purpose |
| --- | --- |
| `main.py`, `main.pyw` | Entry points (`.pyw` starts without a console) |
| `config.py` | App constants, settings persistence, data paths |
| `theme.py` | Light/dark palettes, fonts, layout constants |
| `conda_manager.py` | Conda discovery, `info --json` querying, environment parsing |
| `launcher.py` | Command building, launch, log capture, process tracking, Stop |
| `ui.py` | Tkinter interface (`MainWindow`, `ProgramRow`, dialogs, log viewer) |
| `tests/` | `unittest` test suite |
| `docs/` | Idea backlog |

Commands (from the repository root):

```powershell
python -m unittest discover -s tests -p "test_*.py" -v
python -m compileall -q .
python -m pip install ruff==0.17.8
python -m ruff check .
python -m ruff format --check .
```

The GitHub Actions workflow runs the lint checks and the test suite on Python
3.10 through 3.14.

## Limitations

- Windows only; the UI uses Tkinter and process control uses Windows tools.
- Only environments reported by `conda info --json` are shown; creating,
  deleting, cloning, or package management are not part of the app.
- PowerShell runs in a visible console window, so its output is not captured to
  a log file; the other programs are logged.
- Log files are kept per run and are not rotated or deleted automatically.
- Closing the launcher does not stop programs that are already running; it only
  closes the app's log handles.
- The app does not auto-update.

## License

Released under the [MIT License](LICENSE).

See [CHANGELOG.md](CHANGELOG.md) for release history.

# Miniconda Launcher Pro

A Windows Tkinter application for viewing Conda environments and launching JupyterLab, Jupyter Notebook, VS Code, and PowerShell in a selected environment.

## Requirements

- Windows and Python 3.10+
- Miniconda or Anaconda
- `psutil` is no longer required by the application
- Optional launch targets installed in the selected environment: `jupyter`, `code`

The launcher discovers Conda through `CONDA_EXE`, `CONDA_ROOT`, the system PATH, or the standard `C:\ProgramData\miniconda3` installation. Set `CONDA_EXE` to the full path of `Scripts\conda.exe` if discovery does not find your installation.

## Run

For the normal Windows GUI experience (without a Command Prompt window), double-click
`main.pyw` in File Explorer. You can also create a shortcut to that file.

For development from PowerShell, use:

```powershell
python main.py
```

## Test

```powershell
python -m unittest -v
```

The app reports Conda failures in its status bar and remains open so the installation can be fixed and refreshed.

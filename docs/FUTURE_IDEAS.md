# Future Ideas

Checklist of longer-term ideas. Items marked `[x]` shipped in version 2.1.0.

## Environment Management

- [ ] Create, delete, rename, and clone environments.
- [ ] Import and export `environment.yml` files.
- [ ] Select a Python version while creating an environment.

## Package Management

- [ ] Install, remove, update, and search packages through conda-forge.
- [ ] List installed packages.
- [ ] Install dependencies from `requirements.txt` and `environment.yml` files.

## Additional Launchers

- [ ] Spyder
- [ ] Qt Designer
- [x] JupyterLab
- [x] Jupyter Notebook
- [x] VS Code
- [x] Activated PowerShell
- [ ] Anaconda PowerShell (dedicated launcher)
- [ ] IPython
- [ ] Python Console
- [ ] Other programs installed in an environment
- [ ] User-defined custom launchers

## Project Management

- [x] Choose project folders.
- [x] Show recent projects.
- [ ] Save a default environment for each project.

## Monitoring

- [x] Show program running/stopped/failed state.
- [x] Stop programs from the launcher, including child processes.
- [ ] Show process IDs and CPU/memory usage for each program.

## Environment Details

- [x] Show the Conda location, selected environment prefix, and currently active
  environment.
- [x] Show the Conda version and Conda's Python version in the status bar.
- [ ] Show each environment's own Python version, installed packages, disk
  size, and creation date.

## Logs and Diagnostics

- [x] Capture Jupyter and VS Code output to per-run log files.
- [x] Log viewer window and failure dialog with the log tail.
- [x] Unexpected UI error log (`errors.log`).
- [ ] Conda command history and log export.

## Settings and Tools

- [x] Conda/Minconda location and automatic detection.
- [x] Remember the last selected environment.
- [x] Appearance setting (light/dark theme) and saved window geometry.
- [ ] Startup settings.
- [ ] Graphical package manager.
- [ ] Built-in terminal.
- [ ] Plugin system.

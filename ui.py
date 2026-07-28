"""Tkinter user interface for Miniconda Launcher Pro."""

from __future__ import annotations

import tkinter as tk
from queue import Empty, Queue
from threading import Thread
from tkinter import messagebox
from typing import Callable

from conda_manager import CondaManager
from launcher import Launcher, LauncherError
from theme import *


class MainWindow:
    def __init__(self) -> None:
        self.manager = CondaManager()
        self.launcher = Launcher(self.manager.conda_executable)
        self.launcher.set_environment(self.manager.get_selected_environment())
        self.refresh_results: Queue[bool] = Queue()
        self.refresh_in_progress = False
        self.root = tk.Tk()
        self.selected_env = self.manager.get_selected_environment()
        self.program_status: dict[str, tk.Label] = {}
        self.configure_window()
        self.create_layout()
        self.status.config(text="Loading Conda environments...")
        self.root.after(10, self.refresh_conda)

    def configure_window(self) -> None:
        self.root.title("Miniconda Launcher Pro")
        self.root.geometry(f"{WINDOW_WIDTH}x{WINDOW_HEIGHT}")
        self.root.minsize(MIN_WIDTH, MIN_HEIGHT)

    def create_layout(self) -> None:
        self.create_header()
        self.create_main()
        self.create_button_bar()
        self.create_status_bar()

    def create_header(self) -> None:
        header = tk.Frame(self.root, height=60, bg=HEADER_BG)
        header.pack(fill="x")
        tk.Label(header, text="Miniconda Launcher Pro", bg=HEADER_BG, fg=TITLE_COLOR,
                 font=TITLE_FONT).pack(pady=15)

    def create_main(self) -> None:
        main = tk.Frame(self.root)
        main.pack(fill="both", expand=True)
        self.create_left_panel(main)
        self.create_right_panel(main)

    def create_left_panel(self, parent: tk.Widget) -> None:
        self.left = tk.Frame(parent, width=250, bg=LEFT_PANEL_BG)
        self.left.pack(side="left", fill="y")
        self.left.pack_propagate(False)
        tk.Label(self.left, text="Environments", bg=LEFT_PANEL_BG,
                 font=("Segoe UI", 11, "bold")).pack(pady=(10, 5))
        tk.Button(self.left, text="Refresh", command=self.refresh_conda).pack(pady=(0, 8))
        self.environment_frame = tk.Frame(self.left, bg=LEFT_PANEL_BG)
        self.environment_frame.pack(fill="both", expand=True)
        self.refresh_environment_list()

    def refresh_environment_list(self) -> None:
        for widget in self.environment_frame.winfo_children():
            widget.destroy()
        environments = self.manager.get_environments()
        if not environments:
            tk.Label(self.environment_frame, text="No environments found", bg=LEFT_PANEL_BG,
                     anchor="w").pack(fill="x", padx=20, pady=4)
            return
        for environment in environments:
            name = str(environment["name"])
            prefix = "* " if environment["selected"] else "  "
            label = tk.Label(self.environment_frame, text=prefix + name, bg=LEFT_PANEL_BG,
                             anchor="w", cursor="hand2")
            label.pack(fill="x", padx=20, pady=2)
            label.bind("<Button-1>", lambda _event, value=name: self.select_environment(value))

    def create_right_panel(self, parent: tk.Widget) -> None:
        right = tk.Frame(parent, bg=RIGHT_PANEL_BG)
        right.pack(side="right", fill="both", expand=True, padx=20, pady=20)
        tk.Label(right, text="Programs", bg=RIGHT_PANEL_BG,
                 font=("Segoe UI", 13, "bold")).pack(anchor="w", pady=(0, 20))
        program_frame = tk.Frame(right, bg=RIGHT_PANEL_BG)
        program_frame.pack(fill="x")
        self.create_program_row(program_frame, "JupyterLab", self.launcher.launch_jupyterlab)
        self.create_program_row(program_frame, "Notebook", self.launcher.launch_notebook)
        self.create_program_row(program_frame, "VS Code", self.launcher.launch_vscode)
        self.create_program_row(program_frame, "PowerShell", self.launcher.launch_powershell)
        self.create_program_row(program_frame, "Anaconda PowerShell", self.launcher.launch_anaconda_powershell)
        self.update_program_status()

    def create_program_row(self, parent: tk.Widget, name: str, command: Callable[[], None]) -> None:
        row = tk.Frame(parent, bg=RIGHT_PANEL_BG)
        row.pack(fill="x", pady=4)
        tk.Button(row, text=name, width=22,
                  command=lambda: self.launch_program(name, command)).pack(side="left")
        status = tk.Label(row, text="Stopped", width=15, anchor="w", bg=RIGHT_PANEL_BG, fg="red")
        status.pack(side="left", padx=15)
        self.program_status[name] = status

    def create_button_bar(self) -> None:
        tk.Frame(self.root, height=8, bg=BUTTON_BAR_BG).pack(fill="x")

    def create_status_bar(self) -> None:
        self.status = tk.Label(self.root, text="Ready", bg=STATUS_BG, anchor="w", padx=10,
                               font=STATUS_FONT)
        self.status.pack(fill="x")

    def refresh_conda(self) -> None:
        """Refresh Conda data in a worker so the UI never freezes."""
        if self.refresh_in_progress:
            return
        self.refresh_in_progress = True
        self.status.config(text="Loading Conda environments...")
        Thread(target=self._refresh_conda_worker, daemon=True).start()
        self.root.after(50, self.finish_conda_refresh)

    def _refresh_conda_worker(self) -> None:
        self.refresh_results.put(self.manager.refresh())

    def finish_conda_refresh(self) -> None:
        try:
            success = self.refresh_results.get_nowait()
        except Empty:
            self.root.after(50, self.finish_conda_refresh)
            return

        self.refresh_in_progress = False
        if success:
            self.launcher.conda_executable = self.manager.conda_executable
            self.select_environment(self.manager.get_selected_environment(), announce=False)
        self.refresh_environment_list()
        self.show_conda_state()

    def show_conda_state(self) -> None:
        if self.manager.last_error:
            self.status.config(text=f"Conda unavailable: {self.manager.last_error}")
        else:
            self.status.config(text=f"Ready — environment: {self.manager.get_selected_environment()}")

    def select_environment(self, name: str, announce: bool = True) -> None:
        self.selected_env = name
        self.manager.set_selected_environment(name)
        self.launcher.set_environment(name)
        self.refresh_environment_list()
        if announce:
            self.status.config(text=f"Selected environment: {name}")

    def launch_program(self, name: str, command: Callable[[], None]) -> None:
        try:
            command()
        except LauncherError as error:
            self.status.config(text=str(error))
            messagebox.showerror("Launch failed", str(error), parent=self.root)
            return
        self.status.config(text=f"Started {name} in {self.launcher.environment}")

    def update_program_status(self) -> None:
        for name, label in self.program_status.items():
            running = self.launcher.is_program_running(name)
            label.config(text="Running" if running else "Stopped", fg="green" if running else "red")
        # A two-second cadence keeps status responsive without unnecessary wakeups.
        self.root.after(2000, self.update_program_status)

    def run(self) -> None:
        self.root.mainloop()

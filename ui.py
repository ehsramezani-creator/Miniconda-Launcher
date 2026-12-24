"""Tkinter interface for Miniconda Launcher Pro."""

from __future__ import annotations

import contextlib
import ctypes
import queue
import threading
import tkinter as tk
import traceback
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from typing import Literal

from conda_manager import (
    CondaEnvironment,
    CondaError,
    CondaManager,
    CondaSnapshot,
)
from config import (
    PROJECT_NAME,
    VERSION,
    config_dir,
    load_settings,
    save_settings,
)
from launcher import (
    PROGRAM_BY_KEY,
    PROGRAMS,
    ExitEvent,
    Launcher,
    LauncherError,
    ProgramSpec,
    ProgramState,
)
from theme import (
    FONT_BODY,
    FONT_BODY_BOLD,
    FONT_CARD_TITLE,
    FONT_MONO,
    FONT_SECTION,
    FONT_SMALL,
    FONT_SMALL_BOLD,
    FONT_SUBTITLE,
    FONT_TINY_BOLD,
    FONT_TITLE,
    MIN_HEIGHT,
    MIN_WIDTH,
    SIDEBAR_WIDTH,
    WINDOW_HEIGHT,
    WINDOW_WIDTH,
    Palette,
    get_palette,
)

ICON_DIR = Path(__file__).resolve().parent / "icons"
SEARCH_PLACEHOLDER = "Filter environments..."
_CANCELLED = object()
StatusKind = Literal["info", "success", "error"]


def enable_dpi_awareness() -> None:
    """Ask Windows to render the Tk interface sharply on high-DPI displays."""
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        with contextlib.suppress(Exception):
            ctypes.windll.user32.SetProcessDPIAware()


def _center_window(window: tk.Toplevel, parent: tk.Misc, width: int, height: int) -> None:
    window.update_idletasks()
    try:
        parent_x = parent.winfo_rootx()
        parent_y = parent.winfo_rooty()
        parent_w = parent.winfo_width()
        parent_h = parent.winfo_height()
        x = parent_x + max(0, (parent_w - width) // 2)
        y = parent_y + max(0, (parent_h - height) // 2)
    except tk.TclError:
        x = y = 80
    window.geometry(f"{width}x{height}+{x}+{y}")


class ProgramRow:
    """One card in the Programs list with status, launch, stop, and log controls."""

    def __init__(
        self,
        parent: tk.Widget,
        spec: ProgramSpec,
        palette: Palette,
        icon: tk.PhotoImage | None,
        *,
        on_launch: Callable[[], None],
        on_stop: Callable[[], None],
        on_log: Callable[[], None],
    ) -> None:
        self.spec = spec
        self.palette = palette
        self._signature: tuple[object, ...] | None = None
        p = palette

        self.frame = tk.Frame(
            parent, bg=p.surface, highlightbackground=p.border, highlightthickness=1
        )
        body = tk.Frame(self.frame, bg=p.surface)
        body.pack(fill="x", padx=12, pady=10)

        if icon is not None:
            tk.Label(body, image=icon, bg=p.surface).pack(side="left", padx=(0, 12))
        else:
            tk.Label(
                body,
                text=spec.label[:1],
                width=3,
                height=1,
                bg=p.accent,
                fg=p.accent_text,
                font=FONT_SECTION,
            ).pack(side="left", padx=(0, 12))

        controls = tk.Frame(body, bg=p.surface)
        controls.pack(side="right")
        self.status_label = tk.Label(
            controls,
            text="Stopped",
            bg=p.neutral_bg,
            fg=p.neutral_text,
            font=FONT_TINY_BOLD,
            padx=10,
            pady=4,
        )
        self.status_label.pack(side="left", padx=(0, 10))
        self.launch_button = ttk.Button(
            controls, text="Launch", style="Accent.TButton", width=8, command=on_launch
        )
        self.launch_button.pack(side="left", padx=(0, 6))
        self.stop_button = ttk.Button(
            controls,
            text="Stop",
            style="Small.TButton",
            width=5,
            command=on_stop,
            state="disabled",
        )
        self.stop_button.pack(side="left", padx=(0, 6))
        self.log_button = ttk.Button(
            controls,
            text="Log",
            style="Small.TButton",
            width=4,
            command=on_log,
            state="disabled",
        )
        self.log_button.pack(side="left")

        text_frame = tk.Frame(body, bg=p.surface)
        text_frame.pack(side="left", fill="x", expand=True)
        self.name_label = tk.Label(
            text_frame,
            text=spec.label,
            bg=p.surface,
            fg=p.text,
            font=FONT_CARD_TITLE,
            anchor="w",
        )
        self.name_label.pack(fill="x")
        self.detail_label = tk.Label(
            text_frame,
            text=spec.description,
            bg=p.surface,
            fg=p.muted,
            font=FONT_SMALL,
            anchor="w",
            justify="left",
            wraplength=300,
        )
        self.detail_label.pack(fill="x", pady=(2, 0))

    def update(
        self,
        *,
        state: ProgramState,
        availability: str,
        can_launch: bool,
        log_available: bool,
    ) -> None:
        signature = (state, availability, can_launch, log_available)
        if signature == self._signature:
            return
        self._signature = signature
        p = self.palette

        if state == ProgramState.RUNNING:
            status_text, status_bg, status_fg = "Running", p.success_bg, p.success
        elif state == ProgramState.FAILED:
            status_text, status_bg, status_fg = "Failed", p.danger_bg, p.danger
        else:
            status_text, status_bg, status_fg = "Stopped", p.neutral_bg, p.neutral_text

        self.status_label.configure(text=status_text, bg=status_bg, fg=status_fg)
        self.launch_button.configure(
            state="normal" if (can_launch and state != ProgramState.RUNNING) else "disabled"
        )
        self.stop_button.configure(state="normal" if state == ProgramState.RUNNING else "disabled")
        self.log_button.configure(state="normal" if log_available else "disabled")

        if availability and state != ProgramState.RUNNING:
            self.detail_label.configure(text=availability, fg=p.warning)
        else:
            self.detail_label.configure(text=self.spec.description, fg=p.muted)


class SettingsDialog(tk.Toplevel):
    """Modal dialog for choosing the Conda executable."""

    def __init__(
        self,
        parent: tk.Misc,
        palette: Palette,
        current_setting: str,
        detected: str | None,
    ) -> None:
        super().__init__(parent)
        self.palette = palette
        self.result: object = _CANCELLED
        self.title("Settings")
        self.configure(bg=palette.bg)
        self.resizable(False, False)
        self.transient(parent)
        self.conda_var = tk.StringVar(master=self, value=current_setting)
        self._build(current_setting, detected)
        self.protocol("WM_DELETE_WINDOW", self._cancel)
        self.bind("<Escape>", lambda _event: self._cancel())
        self.bind("<Return>", lambda _event: self._save())
        width = max(600, self.winfo_reqwidth())
        height = self.winfo_reqheight()
        _center_window(self, parent, width, height)
        self.grab_set()

    def _build(self, current_setting: str, detected: str | None) -> None:
        p = self.palette
        outer = tk.Frame(self, bg=p.bg)
        outer.pack(fill="both", expand=True, padx=24, pady=20)

        tk.Label(outer, text="Settings", bg=p.bg, fg=p.text, font=FONT_SECTION).pack(anchor="w")
        tk.Label(
            outer,
            text="Leave the field blank to detect Miniconda or Anaconda automatically.",
            bg=p.bg,
            fg=p.muted,
            font=FONT_SMALL,
            wraplength=560,
            justify="left",
        ).pack(anchor="w", pady=(4, 14))

        tk.Label(
            outer,
            text="Conda executable (conda.exe)",
            bg=p.bg,
            fg=p.text,
            font=FONT_SMALL_BOLD,
        ).pack(anchor="w")
        row = tk.Frame(outer, bg=p.bg)
        row.pack(fill="x", pady=(6, 8))
        entry = ttk.Entry(row, textvariable=self.conda_var, width=52)
        entry.pack(side="left", fill="x", expand=True)
        ttk.Button(row, text="Browse...", style="Small.TButton", command=self._browse).pack(
            side="left", padx=(8, 0)
        )
        ttk.Button(
            row,
            text="Use auto-detect",
            style="Small.TButton",
            command=lambda: self.conda_var.set(""),
        ).pack(side="left", padx=(6, 0))

        if detected:
            detected_text = f"Auto-detected: {detected}"
            if current_setting:
                detected_text += " (saved path above takes priority)"
        else:
            detected_text = "No Conda installation was detected automatically."
        tk.Label(
            outer,
            text=detected_text,
            bg=p.bg,
            fg=p.muted,
            font=FONT_SMALL,
            wraplength=560,
            justify="left",
        ).pack(anchor="w")

        footer = tk.Frame(outer, bg=p.bg)
        footer.pack(fill="x", pady=(20, 0))
        ttk.Button(footer, text="Cancel", style="Small.TButton", command=self._cancel).pack(
            side="right"
        )
        ttk.Button(footer, text="Save", style="Accent.TButton", command=self._save).pack(
            side="right", padx=(0, 8)
        )
        entry.focus_set()
        entry.icursor("end")

    def _browse(self) -> None:
        filename = filedialog.askopenfilename(
            parent=self,
            title="Select conda.exe",
            filetypes=[
                ("Conda executable", "conda.exe"),
                ("Command scripts", "*.bat *.cmd"),
                ("All files", "*.*"),
            ],
        )
        if filename:
            self.conda_var.set(str(Path(filename)))

    def _save(self) -> None:
        raw = self.conda_var.get().strip().strip('"')
        if raw:
            path = Path(raw).expanduser()
            if not path.is_file():
                messagebox.showerror(
                    "Invalid Conda path",
                    f"The selected file does not exist:\n{path}",
                    parent=self,
                )
                return
            self.result = str(path)
        else:
            self.result = None
        self.destroy()

    def _cancel(self) -> None:
        self.result = _CANCELLED
        self.destroy()


class LogWindow(tk.Toplevel):
    """Non-modal viewer for a captured program log."""

    def __init__(
        self,
        parent: tk.Misc,
        palette: Palette,
        title: str,
        log_path: Path,
        text: str,
    ) -> None:
        super().__init__(parent)
        self.palette = palette
        self.title(title)
        self.configure(bg=palette.bg)
        self.minsize(560, 320)
        self.transient(parent)

        p = palette
        outer = tk.Frame(self, bg=p.bg)
        outer.pack(fill="both", expand=True, padx=18, pady=16)
        tk.Label(outer, text=title, bg=p.bg, fg=p.text, font=FONT_CARD_TITLE).pack(anchor="w")
        tk.Label(
            outer,
            text=str(log_path),
            bg=p.bg,
            fg=p.muted,
            font=FONT_SMALL,
            anchor="w",
            justify="left",
            wraplength=740,
        ).pack(fill="x", pady=(2, 10))

        text_frame = tk.Frame(
            outer, bg=p.surface, highlightbackground=p.border, highlightthickness=1
        )
        text_frame.pack(fill="both", expand=True)
        scrollbar = ttk.Scrollbar(text_frame, orient="vertical")
        scrollbar.pack(side="right", fill="y")
        viewer = tk.Text(
            text_frame,
            wrap="word",
            bg=p.log_bg,
            fg=p.log_text,
            insertbackground=p.log_text,
            selectbackground=p.accent,
            selectforeground=p.accent_text,
            relief="flat",
            borderwidth=0,
            highlightthickness=0,
            font=FONT_MONO,
            padx=12,
            pady=10,
            state="normal",
            yscrollcommand=scrollbar.set,
        )
        scrollbar.configure(command=viewer.yview)
        viewer.pack(side="left", fill="both", expand=True)
        viewer.insert("1.0", text if text.strip() else "(The log is empty.)")
        viewer.configure(state="disabled")
        viewer.see("end")

        footer = tk.Frame(outer, bg=p.bg)
        footer.pack(fill="x", pady=(12, 0))
        ttk.Button(footer, text="Close", style="Small.TButton", command=self.destroy).pack(
            side="right"
        )
        self.bind("<Escape>", lambda _event: self.destroy())
        _center_window(self, parent, 820, 540)


class MainWindow:
    def __init__(self) -> None:
        enable_dpi_awareness()
        self.settings = load_settings()
        self.palette = get_palette(self.settings.theme)
        self.manager = CondaManager(conda_executable=self.settings.conda_executable or None)

        folder = (
            Path(self.settings.project_folder).expanduser()
            if self.settings.project_folder
            else Path.home()
        )
        if not folder.is_dir():
            folder = Path.home()
        self.folder = folder
        self.launcher = Launcher(self.manager.conda_executable, folder=self.folder)

        self.root = tk.Tk()
        self.root.title(f"{PROJECT_NAME} {VERSION}")
        self.root.configure(bg=self.palette.bg)
        self._set_initial_geometry()
        self.root.minsize(MIN_WIDTH, MIN_HEIGHT)
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        self.root.report_callback_exception = self._report_callback_exception
        self._set_app_icon()

        self._images: dict[str, tk.PhotoImage] = {}
        self._rows: dict[str, ProgramRow] = {}
        self._visible_envs: list[CondaEnvironment] = []
        self._updating_env_list = False
        self._refresh_results: queue.Queue[CondaSnapshot] = queue.Queue()
        self._refresh_in_progress = False
        self._refresh_manual = False
        self._closing = False
        self._loading = True
        self._status_text = "Starting..."
        self._status_kind: StatusKind = "info"
        self._search_query = ""
        self._search_has_placeholder = True
        self._overlay_action: Callable[[], None] | None = None

        self._build_ui()
        self.root.after(80, self.refresh_conda)
        self.root.after(500, self._poll_processes)

    # ------------------------------------------------------------------ setup

    def _set_initial_geometry(self) -> None:
        saved = self.settings.window_geometry.strip()
        if saved:
            try:
                self.root.geometry(saved)
                return
            except tk.TclError:
                pass
        screen_w = self.root.winfo_screenwidth()
        screen_h = self.root.winfo_screenheight()
        x = max(0, (screen_w - WINDOW_WIDTH) // 2)
        y = max(0, (screen_h - WINDOW_HEIGHT) // 3)
        self.root.geometry(f"{WINDOW_WIDTH}x{WINDOW_HEIGHT}+{x}+{y}")

    def _set_app_icon(self) -> None:
        icon_path = ICON_DIR / "app.png"
        if not icon_path.is_file():
            return
        try:
            big = tk.PhotoImage(master=self.root, file=str(icon_path)).subsample(8)
            small = tk.PhotoImage(master=self.root, file=str(icon_path)).subsample(16)
        except tk.TclError:
            return
        self._app_icon_refs = (big, small)
        with contextlib.suppress(tk.TclError):
            self.root.iconphoto(True, big, small)

    def _load_icon(self, name: str, subsample: int) -> tk.PhotoImage | None:
        if not name:
            return None
        cache_key = f"{name}:{subsample}"
        if cache_key in self._images:
            return self._images[cache_key]
        path = ICON_DIR / name
        if not path.is_file():
            return None
        try:
            image = tk.PhotoImage(master=self.root, file=str(path))
            if subsample > 1:
                image = image.subsample(subsample)
        except tk.TclError:
            return None
        self._images[cache_key] = image
        return image

    def _build_ui(self) -> None:
        p = self.palette
        for child in self.root.winfo_children():
            child.destroy()
        self._rows = {}
        self._images = {}
        self.root.configure(bg=p.bg)
        self._configure_styles()

        header = tk.Frame(self.root, bg=p.header)
        header.pack(side="top", fill="x")
        self._build_header(header)
        tk.Frame(self.root, bg=p.border, height=1).pack(side="top", fill="x")

        self._build_status_bar()
        tk.Frame(self.root, bg=p.border, height=1).pack(side="bottom", fill="x")

        body = tk.Frame(self.root, bg=p.bg)
        body.pack(fill="both", expand=True)
        self._build_sidebar(body)
        tk.Frame(body, bg=p.border, width=1).pack(side="left", fill="y")
        self._build_main(body)

        self._update_conda_info()
        self._refresh_env_view()
        self._update_program_context()
        self._update_program_rows()
        self._apply_status_style()

    def _configure_styles(self) -> None:
        p = self.palette
        style = ttk.Style(self.root)
        with contextlib.suppress(tk.TclError):
            style.theme_use("clam")

        style.configure("TFrame", background=p.bg)
        style.configure("TLabel", background=p.bg, foreground=p.text, font=FONT_BODY)

        style.configure(
            "TButton",
            background=p.button_bg,
            foreground=p.text,
            bordercolor=p.input_border,
            lightcolor=p.button_bg,
            darkcolor=p.button_bg,
            focuscolor=p.accent,
            padding=(12, 6),
            font=FONT_SMALL_BOLD,
            relief="flat",
        )
        style.map(
            "TButton",
            background=[
                ("disabled", p.surface_alt),
                ("pressed", p.button_hover),
                ("active", p.button_hover),
            ],
            foreground=[("disabled", p.muted)],
            bordercolor=[("disabled", p.border), ("active", p.accent)],
            lightcolor=[
                ("disabled", p.surface_alt),
                ("pressed", p.button_hover),
                ("active", p.button_hover),
            ],
            darkcolor=[
                ("disabled", p.surface_alt),
                ("pressed", p.button_hover),
                ("active", p.button_hover),
            ],
        )
        style.configure("Small.TButton", padding=(10, 5), font=FONT_SMALL_BOLD)

        style.configure(
            "Accent.TButton",
            background=p.accent,
            foreground=p.accent_text,
            bordercolor=p.accent,
            lightcolor=p.accent,
            darkcolor=p.accent,
            focuscolor=p.accent,
            padding=(14, 6),
            font=FONT_SMALL_BOLD,
            relief="flat",
        )
        style.map(
            "Accent.TButton",
            background=[
                ("disabled", p.neutral_bg),
                ("pressed", p.accent_pressed),
                ("active", p.accent_hover),
            ],
            foreground=[("disabled", p.muted)],
            bordercolor=[
                ("disabled", p.neutral_bg),
                ("pressed", p.accent_pressed),
                ("active", p.accent_hover),
            ],
            lightcolor=[
                ("disabled", p.neutral_bg),
                ("pressed", p.accent_pressed),
                ("active", p.accent_hover),
            ],
            darkcolor=[
                ("disabled", p.neutral_bg),
                ("pressed", p.accent_pressed),
                ("active", p.accent_hover),
            ],
        )

        style.configure(
            "Header.TButton",
            background=p.header_button_bg,
            foreground=p.header_text,
            bordercolor=p.header_button_bg,
            lightcolor=p.header_button_bg,
            darkcolor=p.header_button_bg,
            focuscolor=p.header_button_bg,
            padding=(12, 6),
            font=FONT_SMALL_BOLD,
            relief="flat",
        )
        style.map(
            "Header.TButton",
            background=[
                ("disabled", p.header_button_bg),
                ("pressed", p.header_button_hover),
                ("active", p.header_button_hover),
            ],
            foreground=[("disabled", p.header_muted)],
            bordercolor=[
                ("pressed", p.header_button_hover),
                ("active", p.header_button_hover),
            ],
            lightcolor=[
                ("pressed", p.header_button_hover),
                ("active", p.header_button_hover),
            ],
            darkcolor=[
                ("pressed", p.header_button_hover),
                ("active", p.header_button_hover),
            ],
        )

        style.configure(
            "TEntry",
            fieldbackground=p.input_bg,
            foreground=p.text,
            insertcolor=p.text,
            bordercolor=p.input_border,
            lightcolor=p.input_border,
            darkcolor=p.input_border,
            padding=(9, 6),
            font=FONT_BODY,
        )
        style.map(
            "TEntry",
            bordercolor=[("focus", p.accent)],
            lightcolor=[("focus", p.accent)],
            darkcolor=[("focus", p.accent)],
            fieldbackground=[("disabled", p.surface_alt)],
            foreground=[("disabled", p.muted)],
        )
        style.configure(
            "Placeholder.TEntry",
            foreground=p.muted,
            fieldbackground=p.input_bg,
            bordercolor=p.input_border,
            lightcolor=p.input_border,
            darkcolor=p.input_border,
        )

        style.configure(
            "TCombobox",
            fieldbackground=p.input_bg,
            background=p.button_bg,
            foreground=p.text,
            arrowcolor=p.muted,
            bordercolor=p.input_border,
            lightcolor=p.input_border,
            darkcolor=p.input_border,
            padding=(9, 6),
            arrowsize=14,
            font=FONT_BODY,
        )
        style.map(
            "TCombobox",
            fieldbackground=[("readonly", p.input_bg)],
            foreground=[("readonly", p.text)],
            selectbackground=[("readonly", p.input_bg)],
            selectforeground=[("readonly", p.text)],
            bordercolor=[("focus", p.accent)],
            lightcolor=[("focus", p.accent)],
            darkcolor=[("focus", p.accent)],
            background=[("active", p.button_hover), ("pressed", p.button_hover)],
        )

        style.configure(
            "Vertical.TScrollbar",
            background=p.scrollbar,
            troughcolor=p.surface,
            bordercolor=p.surface,
            darkcolor=p.scrollbar,
            lightcolor=p.scrollbar,
            arrowcolor=p.muted,
            gripcount=0,
        )
        style.map(
            "Vertical.TScrollbar",
            background=[("active", p.scrollbar_hover), ("pressed", p.scrollbar_hover)],
        )

        for option, value in (
            ("*TCombobox*Listbox.background", p.surface),
            ("*TCombobox*Listbox.foreground", p.text),
            ("*TCombobox*Listbox.selectBackground", p.accent),
            ("*TCombobox*Listbox.selectForeground", p.accent_text),
            ("*TCombobox*Listbox.font", "{Segoe UI} 10"),
        ):
            self.root.option_add(option, value)

    # ----------------------------------------------------------------- header

    def _build_header(self, header: tk.Frame) -> None:
        p = self.palette
        left = tk.Frame(header, bg=p.header)
        left.pack(side="left", padx=22, pady=11)
        title_row = tk.Frame(left, bg=p.header)
        title_row.pack(anchor="w")
        tk.Label(title_row, text=PROJECT_NAME, bg=p.header, fg=p.header_text, font=FONT_TITLE).pack(
            side="left"
        )
        tk.Label(
            title_row,
            text=f"v{VERSION}",
            bg=p.header_button_bg,
            fg=p.header_muted,
            font=FONT_TINY_BOLD,
            padx=7,
            pady=2,
        ).pack(side="left", padx=(10, 0))
        tk.Label(
            left,
            text="Conda environments and project launchers",
            bg=p.header,
            fg=p.header_muted,
            font=FONT_SUBTITLE,
        ).pack(anchor="w", pady=(2, 0))

        right = tk.Frame(header, bg=p.header)
        right.pack(side="right", padx=22)
        self.theme_button = ttk.Button(
            right,
            text="Light mode" if p.name == "dark" else "Dark mode",
            style="Header.TButton",
            command=self._on_theme_toggle,
        )
        self.theme_button.pack(side="right")
        self.settings_button = ttk.Button(
            right,
            text="Settings",
            style="Header.TButton",
            command=self._open_settings,
        )
        self.settings_button.pack(side="right", padx=(0, 8))
        self._sync_loading_controls()

    # ---------------------------------------------------------------- sidebar

    def _build_sidebar(self, parent: tk.Widget) -> None:
        p = self.palette
        panel = tk.Frame(parent, width=SIDEBAR_WIDTH, bg=p.sidebar)
        panel.pack(side="left", fill="y")
        panel.pack_propagate(False)
        inner = tk.Frame(panel, bg=p.sidebar)
        inner.pack(fill="both", expand=True, padx=18, pady=(18, 14))

        head = tk.Frame(inner, bg=p.sidebar)
        head.pack(fill="x")
        tk.Label(head, text="Environments", bg=p.sidebar, fg=p.text, font=FONT_SECTION).pack(
            side="left"
        )
        self.refresh_button = ttk.Button(
            head,
            text="Refresh",
            style="Small.TButton",
            command=lambda: self.refresh_conda(manual=True),
        )
        self.refresh_button.pack(side="right")
        self.env_count_label = tk.Label(
            inner, text="", bg=p.sidebar, fg=p.muted, font=FONT_SMALL, anchor="w"
        )
        self.env_count_label.pack(fill="x", pady=(4, 10))

        self.env_search_var = tk.StringVar(master=self.root)
        self.search_entry = ttk.Entry(inner, textvariable=self.env_search_var, style="TEntry")
        self.search_entry.pack(fill="x")
        if self._search_query:
            self._search_has_placeholder = False
            self.env_search_var.set(self._search_query)
            self.search_entry.configure(style="TEntry")
        else:
            self._search_has_placeholder = True
            self.env_search_var.set(SEARCH_PLACEHOLDER)
            self.search_entry.configure(style="Placeholder.TEntry")
        self.search_entry.bind("<FocusIn>", self._on_search_focus_in)
        self.search_entry.bind("<FocusOut>", self._on_search_focus_out)
        self.env_search_var.trace_add("write", self._on_search_var_changed)

        list_border = tk.Frame(
            inner, bg=p.surface, highlightbackground=p.border, highlightthickness=1
        )
        list_border.pack(fill="both", expand=True, pady=(10, 0))
        list_border.grid_rowconfigure(0, weight=1)
        list_border.grid_columnconfigure(0, weight=1)
        self.env_list = tk.Listbox(
            list_border,
            bg=p.surface,
            fg=p.text,
            selectbackground=p.accent,
            selectforeground=p.accent_text,
            activestyle="none",
            borderwidth=0,
            highlightthickness=0,
            exportselection=False,
            font=FONT_BODY,
            selectmode="browse",
        )
        self.env_scroll = ttk.Scrollbar(list_border, orient="vertical", command=self.env_list.yview)
        self.env_list.configure(yscrollcommand=self._on_env_list_yscroll)
        self.env_list.grid(row=0, column=0, sticky="nsew", padx=(6, 2), pady=6)
        self.env_scroll.grid(row=0, column=1, sticky="ns", padx=(0, 3), pady=3)
        self.env_list.bind("<<ListboxSelect>>", self._on_env_selected)

        self.env_overlay = tk.Frame(list_border, bg=p.surface)
        self.env_overlay.grid_rowconfigure(0, weight=1)
        self.env_overlay.grid_columnconfigure(0, weight=1)
        overlay_content = tk.Frame(self.env_overlay, bg=p.surface)
        overlay_content.grid(row=0, column=0)
        self.env_overlay_label = tk.Label(
            overlay_content,
            text="",
            bg=p.surface,
            fg=p.muted,
            font=FONT_SMALL,
            wraplength=220,
            justify="center",
        )
        self.env_overlay_label.pack(padx=16)
        self.env_overlay_button = ttk.Button(
            overlay_content,
            text="",
            style="Small.TButton",
            command=self._run_overlay_action,
        )

        detail = tk.Frame(
            inner, bg=p.surface_alt, highlightbackground=p.border, highlightthickness=1
        )
        detail.pack(fill="x", pady=(10, 0))
        detail_body = tk.Frame(detail, bg=p.surface_alt)
        detail_body.pack(fill="x", padx=12, pady=10)
        top = tk.Frame(detail_body, bg=p.surface_alt)
        top.pack(fill="x")
        self.env_detail_name = tk.Label(
            top,
            text="No environment selected",
            bg=p.surface_alt,
            fg=p.text,
            font=FONT_BODY_BOLD,
            anchor="w",
        )
        self.env_detail_name.pack(side="left")
        self.env_active_badge = tk.Label(
            top,
            text="active",
            bg=p.success_bg,
            fg=p.success,
            font=FONT_TINY_BOLD,
            padx=6,
            pady=2,
        )
        self.env_detail_path = tk.Label(
            detail_body,
            text="",
            bg=p.surface_alt,
            fg=p.muted,
            font=FONT_SMALL,
            anchor="w",
            justify="left",
            wraplength=235,
        )
        self.env_detail_path.pack(fill="x", pady=(4, 0))
        self._sync_loading_controls()

    def _on_env_list_yscroll(self, first: str, last: str) -> None:
        self.env_scroll.set(first, last)
        if float(first) <= 0.0 and float(last) >= 1.0:
            self.env_scroll.grid_remove()
        else:
            self.env_scroll.grid()

    def _sync_loading_controls(self) -> None:
        for widget, name in (
            (getattr(self, "refresh_button", None), "refresh"),
            (getattr(self, "settings_button", None), "settings"),
        ):
            if widget is None:
                continue
            try:
                if name == "refresh":
                    widget.configure(
                        text="Refreshing..." if self._loading else "Refresh",
                        state="disabled" if self._loading else "normal",
                    )
                else:
                    widget.configure(state="disabled" if self._loading else "normal")
            except tk.TclError:
                pass

    def _on_search_focus_in(self, _event: tk.Event | None = None) -> None:
        if self._search_has_placeholder:
            self._search_has_placeholder = False
            if self.search_entry.winfo_exists():
                self.search_entry.configure(style="TEntry")
            self.env_search_var.set("")

    def _on_search_focus_out(self, _event: tk.Event | None = None) -> None:
        if not self.env_search_var.get() and not self._search_query:
            self._search_has_placeholder = True
            self.env_search_var.set(SEARCH_PLACEHOLDER)
            with contextlib.suppress(tk.TclError):
                self.search_entry.configure(style="Placeholder.TEntry")

    def _on_search_var_changed(self, *_args: object) -> None:
        if self._search_has_placeholder:
            return
        self._search_query = self.env_search_var.get().strip()
        self._refresh_env_view()

    def _run_overlay_action(self) -> None:
        action = self._overlay_action
        if action is not None:
            action()

    def _show_env_overlay(
        self,
        message: str,
        button_text: str | None = None,
        action: Callable[[], None] | None = None,
    ) -> None:
        self._overlay_action = action
        self.env_overlay_label.configure(text=message)
        if button_text and action is not None:
            self.env_overlay_button.configure(text=button_text)
            self.env_overlay_button.pack(pady=(10, 0))
        else:
            self.env_overlay_button.pack_forget()
        self.env_overlay.place(relx=0, rely=0, relwidth=1, relheight=1)

    def _hide_env_overlay(self) -> None:
        self.env_overlay.place_forget()

    def _refresh_env_view(self) -> None:
        if not hasattr(self, "env_list"):
            return
        envs = self.manager.environments
        query = self._search_query.lower()
        if query:
            visible = [
                environment
                for environment in envs
                if query in environment.name.lower()
                or query in environment.label.lower()
                or query in environment.prefix.lower()
            ]
        else:
            visible = list(envs)
        self._visible_envs = visible

        self._updating_env_list = True
        try:
            self.env_list.delete(0, "end")
            for environment in visible:
                self.env_list.insert("end", f"  {environment.label}")
            selected_index = next(
                (
                    index
                    for index, environment in enumerate(visible)
                    if environment.prefix == self.manager.selected_prefix
                ),
                None,
            )
            if selected_index is not None:
                self.env_list.selection_set(selected_index)
                self.env_list.activate(selected_index)
                self.env_list.see(selected_index)
        finally:
            self._updating_env_list = False

        total = len(envs)
        if self._loading and total == 0:
            self.env_count_label.configure(text="Loading...")
        elif total == 0:
            self.env_count_label.configure(text="No environments loaded")
        else:
            noun = "environment" if total == 1 else "environments"
            text = f"{total} {noun}"
            if query:
                text += f" · {len(visible)} shown"
            self.env_count_label.configure(text=text)

        if self._loading and total == 0:
            self._show_env_overlay("Loading environments...")
        elif total == 0:
            if self.manager.last_error:
                self._show_env_overlay(
                    "Conda could not be loaded.\nCheck Settings or refresh.",
                    "Locate conda.exe...",
                    self._open_settings,
                )
            else:
                self._show_env_overlay(
                    "No Conda environments found.",
                    "Refresh",
                    lambda: self.refresh_conda(manual=True),
                )
        elif not visible:
            self._show_env_overlay(f'No environments match "{self._search_query}".')
        else:
            self._hide_env_overlay()
        self._update_env_detail()

    def _update_env_detail(self) -> None:
        if not hasattr(self, "env_detail_name"):
            return
        environment = self.manager.selected_environment
        if environment is None:
            self.env_detail_name.configure(text="No environment selected")
            self.env_detail_path.configure(text="Select an environment to launch programs.")
            self.env_active_badge.pack_forget()
            return
        self.env_detail_name.configure(text=environment.label)
        self.env_detail_path.configure(text=environment.prefix)
        if environment.active:
            self.env_active_badge.pack(side="right")
        else:
            self.env_active_badge.pack_forget()

    def _on_env_selected(self, _event: tk.Event | None = None) -> None:
        if self._updating_env_list:
            return
        selection = self.env_list.curselection()
        if not selection:
            return
        index = selection[0]
        if index >= len(self._visible_envs):
            return
        environment = self._visible_envs[index]
        if environment.prefix == self.manager.selected_prefix:
            self._update_env_detail()
            return
        try:
            selected = self.manager.select_environment(environment.prefix)
        except CondaError as error:
            self._set_status(str(error), "error")
            return
        self.launcher.set_environment(selected)
        self.settings.selected_prefix = selected.prefix
        self._persist_settings()
        self._set_status(f"Using {selected.label} for launches.", "info")
        self._update_env_detail()
        self._update_program_context()
        self._update_program_rows()

    # ------------------------------------------------------------------- main

    def _recent_folder_values(self) -> list[str]:
        values: list[str] = []
        seen: set[str] = set()
        for folder in [str(self.folder), *self.settings.recent_folders]:
            if not folder:
                continue
            key = str(Path(folder)).casefold()
            if key in seen:
                continue
            seen.add(key)
            values.append(folder)
        return values

    def _build_main(self, parent: tk.Widget) -> None:
        p = self.palette
        main = tk.Frame(parent, bg=p.bg)
        main.pack(side="right", fill="both", expand=True)
        inner = tk.Frame(main, bg=p.bg)
        inner.pack(fill="both", expand=True, padx=22, pady=(18, 14))

        card = tk.Frame(inner, bg=p.surface, highlightbackground=p.border, highlightthickness=1)
        card.pack(fill="x")
        card_body = tk.Frame(card, bg=p.surface)
        card_body.pack(fill="x", padx=14, pady=12)
        card_head = tk.Frame(card_body, bg=p.surface)
        card_head.pack(fill="x")
        tk.Label(
            card_head, text="Project folder", bg=p.surface, fg=p.text, font=FONT_CARD_TITLE
        ).pack(side="left")
        tk.Label(
            card_head,
            text="Programs start in this folder",
            bg=p.surface,
            fg=p.muted,
            font=FONT_SMALL,
        ).pack(side="right")
        row = tk.Frame(card_body, bg=p.surface)
        row.pack(fill="x", pady=(8, 0))
        self.project_var = tk.StringVar(master=self.root, value=str(self.folder))
        self.project_box = ttk.Combobox(
            row,
            textvariable=self.project_var,
            values=self._recent_folder_values(),
            state="readonly",
            font=FONT_BODY,
        )
        self.project_box.pack(side="left", fill="x", expand=True)
        self.project_box.bind("<<ComboboxSelected>>", self._on_project_selected)
        ttk.Button(
            row,
            text="Browse...",
            style="Small.TButton",
            command=self._browse_project_folder,
        ).pack(side="left", padx=(8, 0))

        section = tk.Frame(inner, bg=p.bg)
        section.pack(fill="x", pady=(18, 10))
        tk.Label(section, text="Programs", bg=p.bg, fg=p.text, font=FONT_SECTION).pack(side="left")
        self.program_context_label = tk.Label(
            section, text="", bg=p.bg, fg=p.muted, font=FONT_SMALL, anchor="e"
        )
        self.program_context_label.pack(side="right", fill="x", expand=True, padx=(12, 0))

        rows_frame = tk.Frame(inner, bg=p.bg)
        rows_frame.pack(fill="x")
        for spec in PROGRAMS:
            icon = self._load_icon(spec.icon, 13) if spec.icon else None
            program_row = ProgramRow(
                rows_frame,
                spec,
                p,
                icon,
                on_launch=lambda key=spec.key: self._launch_program(key),
                on_stop=lambda key=spec.key: self._stop_program(key),
                on_log=lambda key=spec.key: self._show_log(key),
            )
            program_row.frame.pack(fill="x", pady=(0, 10))
            self._rows[spec.key] = program_row

        tk.Label(
            inner,
            text=(
                "Logs are captured for Jupyter and VS Code. Stop ends the program "
                "and its child processes."
            ),
            bg=p.bg,
            fg=p.muted,
            font=FONT_SMALL,
            anchor="w",
            justify="left",
            wraplength=640,
        ).pack(fill="x", pady=(4, 0))

    def _on_project_selected(self, _event: tk.Event | None = None) -> None:
        value = self.project_var.get().strip()
        if value:
            self._set_project_folder(Path(value))

    def _browse_project_folder(self) -> None:
        initial = str(self.folder) if self.folder.is_dir() else str(Path.home())
        chosen = filedialog.askdirectory(
            parent=self.root,
            title="Choose project folder",
            initialdir=initial,
            mustexist=True,
        )
        if chosen:
            self._set_project_folder(Path(chosen))

    def _set_project_folder(self, folder: Path) -> None:
        folder = folder.expanduser()
        with contextlib.suppress(OSError):
            folder = folder.resolve()
        if not folder.is_dir():
            messagebox.showerror(
                "Folder not found",
                f"The selected folder does not exist:\n{folder}",
                parent=self.root,
            )
            self.project_var.set(str(self.folder))
            return
        self.folder = folder
        self.launcher.set_folder(folder)
        self.settings.remember_folder(str(folder))
        self.project_var.set(str(folder))
        if hasattr(self, "project_box"):
            self.project_box.configure(values=self._recent_folder_values())
        self._persist_settings()
        self._set_status(f"Project folder set to {folder}", "info")

    def _update_program_context(self) -> None:
        if not hasattr(self, "program_context_label"):
            return
        environment = self.manager.selected_environment
        if environment is None:
            text = "Select an environment to launch programs"
        else:
            text = f"Launching in {environment.label}"
        self.program_context_label.configure(text=text)

    def _update_conda_info(self) -> None:
        if not hasattr(self, "conda_info_label"):
            return
        p = self.palette
        version = self.manager.get_conda_version()
        python = self.manager.get_python_version()
        if version:
            python_short = python.split(".final")[0] if python else ""
            text = f"Conda {version}"
            if python_short:
                text += f" · Python {python_short}"
        elif self._loading:
            text = "Loading Conda..."
        elif self.manager.conda_executable:
            text = "Conda not loaded"
        else:
            text = "Conda not found"
        self.conda_info_label.configure(text=text, bg=p.status_bg, fg=p.muted)

    # --------------------------------------------------------------- status

    def _build_status_bar(self) -> None:
        p = self.palette
        bar = tk.Frame(self.root, bg=p.status_bg)
        bar.pack(side="bottom", fill="x")
        self.status_label = tk.Label(
            bar,
            text=self._status_text,
            bg=p.status_bg,
            fg=p.text,
            anchor="w",
            font=FONT_SMALL,
        )
        self.status_label.pack(side="left", fill="x", expand=True, padx=(16, 8), pady=7)
        self.conda_info_label = tk.Label(
            bar, text="", bg=p.status_bg, fg=p.muted, anchor="e", font=FONT_SMALL
        )
        self.conda_info_label.pack(side="right", padx=(8, 16), pady=7)

    def _apply_status_style(self) -> None:
        if not hasattr(self, "status_label"):
            return
        p = self.palette
        color = {
            "info": p.text,
            "success": p.success,
            "error": p.danger,
        }.get(self._status_kind, p.text)
        with contextlib.suppress(tk.TclError):
            self.status_label.configure(text=self._status_text, fg=color, bg=p.status_bg)

    def _set_status(self, text: str, kind: StatusKind = "info") -> None:
        text = " ".join(text.split())
        if len(text) > 180:
            text = text[:177] + "..."
        self._status_text = text
        self._status_kind = kind
        self._apply_status_style()

    def _set_loading(self, loading: bool) -> None:
        self._loading = loading
        self._sync_loading_controls()
        self._update_conda_info()

    # -------------------------------------------------------------- programs

    def _availability_for(self, key: str) -> str:
        if self._loading and not self.manager.environments:
            return "Loading environments..."
        try:
            return self.launcher.availability(key)
        except LauncherError as error:
            return str(error)

    def _update_program_rows(self) -> None:
        if not self._rows:
            return
        for key, program_row in self._rows.items():
            state = self.launcher.get_state(key)
            availability = self._availability_for(key)
            log_available = self.launcher.get_log_path(key) is not None
            program_row.update(
                state=state,
                availability=availability,
                can_launch=not availability,
                log_available=log_available,
            )

    def _launch_program(self, key: str) -> None:
        spec = PROGRAM_BY_KEY[key]
        try:
            self.launcher.launch(key)
        except LauncherError as error:
            self._set_status(str(error), "error")
            messagebox.showerror("Launch failed", str(error), parent=self.root)
            self._update_program_rows()
            return
        self._set_status(f"Started {spec.label}.", "success")
        self._update_program_rows()

    def _stop_program(self, key: str) -> None:
        spec = PROGRAM_BY_KEY[key]
        if self.launcher.stop(key):
            self._set_status(f"Stopping {spec.label}...", "info")
        self._update_program_rows()

    def _show_log(self, key: str) -> None:
        spec = PROGRAM_BY_KEY[key]
        managed = self.launcher.get_managed(key)
        if managed is None or managed.log_path is None:
            self._set_status(f"No log is available for {spec.label}.", "info")
            return
        text = self.launcher.read_log(key, limit=200_000)
        LogWindow(self.root, self.palette, f"{spec.label} - Log", managed.log_path, text)

    def _handle_exit_event(self, event: ExitEvent) -> None:
        self._set_status(f"{event.label} exited with code {event.returncode}.", "error")
        if event.log_path is None:
            # Console programs such as PowerShell are visible to the user directly.
            return
        tail = self.launcher.log_tail(event.key)
        detail = f"{event.label} exited with code {event.returncode}."
        if tail:
            detail += f"\n\nLast output:\n{tail}"
        detail += f"\n\nFull log:\n{event.log_path}"
        messagebox.showerror(f"{event.label} exited", detail, parent=self.root)

    def _poll_processes(self) -> None:
        if self._closing:
            return
        try:
            events = self.launcher.poll()
        except Exception as error:
            events = []
            self._set_status(f"Could not update process status: {error}", "error")
        self._update_program_rows()
        for event in events:
            if event.returncode != 0:
                self._handle_exit_event(event)
        if not self._closing:
            self.root.after(750, self._poll_processes)

    # ---------------------------------------------------------------- refresh

    def refresh_conda(self, manual: bool = False) -> None:
        """Refresh Conda data in a worker thread so the UI never blocks."""
        if self._refresh_in_progress or self._closing:
            return
        self._refresh_in_progress = True
        self._refresh_manual = manual
        self._set_loading(True)
        self._set_status("Loading Conda environments...", "info")
        self._refresh_env_view()
        self._update_program_context()
        self._update_program_rows()
        threading.Thread(target=self._refresh_worker, name="conda-refresh", daemon=True).start()
        self.root.after(50, self._finish_refresh)

    def _refresh_worker(self) -> None:
        try:
            snapshot = self.manager.query_snapshot()
        except Exception as error:  # the worker must always produce a result
            snapshot = CondaSnapshot(
                ok=False,
                conda_executable=self.manager.conda_executable,
                error=f"Unexpected error while loading Conda: {error}",
            )
        self._refresh_results.put(snapshot)

    def _finish_refresh(self) -> None:
        if self._closing:
            return
        try:
            snapshot = self._refresh_results.get_nowait()
        except queue.Empty:
            if not self._closing:
                self.root.after(50, self._finish_refresh)
            return

        self._refresh_in_progress = False
        manual = self._refresh_manual
        self._refresh_manual = False
        preferred = self.manager.selected_prefix or self.settings.selected_prefix

        if snapshot.ok:
            self.manager.apply_snapshot(snapshot, preferred_prefix=preferred)
            self.launcher.set_conda_executable(self.manager.conda_executable)
            self.launcher.set_environment(self.manager.selected_environment)
            self.settings.selected_prefix = self.manager.selected_prefix
            self._set_loading(False)
            environment = self.manager.selected_environment
            if environment is not None:
                version = self.manager.get_conda_version()
                message = f"Ready · {environment.label}"
                if version:
                    message += f" · Conda {version}"
                self._set_status(message, "success")
            else:
                self._set_status("Conda loaded, but no environments were found.", "info")
            self._persist_settings()
        else:
            self.manager.apply_snapshot(snapshot)
            self._set_loading(False)
            error = self.manager.last_error or "Conda refresh failed."
            if self.manager.environments:
                self._set_status(f"Refresh failed: {error}", "error")
            else:
                self._set_status(f"Conda unavailable: {error}", "error")
            if manual:
                messagebox.showerror("Conda refresh failed", error, parent=self.root)

        self._refresh_env_view()
        self._update_conda_info()
        self._update_program_context()
        self._update_program_rows()

    # --------------------------------------------------------------- settings

    def _open_settings(self) -> None:
        if self._refresh_in_progress:
            self._set_status("Wait for Conda to finish loading before changing settings.", "info")
            return
        dialog = SettingsDialog(
            self.root,
            self.palette,
            self.settings.conda_executable,
            CondaManager.find_conda_executable(),
        )
        self.wait_window(dialog)
        if dialog.result is _CANCELLED:
            return
        value = dialog.result if isinstance(dialog.result, str) else None
        self._apply_conda_setting(value)

    def _apply_conda_setting(self, value: str | None) -> None:
        self.settings.conda_executable = value or ""
        self.manager.set_conda_executable(value)
        self.launcher.set_conda_executable(self.manager.conda_executable)
        self.launcher.set_environment(self.manager.selected_environment)
        self.settings.selected_prefix = self.manager.selected_prefix
        self._persist_settings()
        self._set_status("Conda location updated. Loading environments...", "info")
        self._update_conda_info()
        self._refresh_env_view()
        self._update_program_context()
        self._update_program_rows()
        self.refresh_conda(manual=True)

    def _on_theme_toggle(self) -> None:
        new_theme = "light" if self.palette.name == "dark" else "dark"
        self.settings.theme = new_theme
        self.palette = get_palette(new_theme)
        self._persist_settings()
        self._build_ui()

    # ------------------------------------------------------------------ misc

    def _persist_settings(self) -> None:
        self.settings.theme = self.palette.name
        self.settings.project_folder = str(self.folder)
        self.settings.selected_prefix = self.manager.selected_prefix
        save_settings(self.settings)

    def _report_callback_exception(
        self, exc_type: type[BaseException], exc_value: BaseException, exc_tb: object
    ) -> None:
        details = "".join(traceback.format_exception(exc_type, exc_value, exc_tb))
        error_path = config_dir() / "errors.log"
        try:
            error_path.parent.mkdir(parents=True, exist_ok=True)
            with error_path.open("a", encoding="utf-8") as handle:
                handle.write(f"\n[{datetime.now():%Y-%m-%d %H:%M:%S}]\n{details}")
        except OSError:
            pass
        with contextlib.suppress(tk.TclError):
            messagebox.showerror(
                "Unexpected error",
                f"{exc_type.__name__}: {exc_value}\n\nDetails were saved to:\n{error_path}",
                parent=self.root,
            )

    def _on_close(self) -> None:
        if self._closing:
            return
        self._closing = True
        try:
            geometry = self.root.winfo_geometry()
        except tk.TclError:
            geometry = ""
        if geometry and not geometry.startswith("1x1"):
            self.settings.window_geometry = geometry
        self._persist_settings()
        self.launcher.shutdown()
        with contextlib.suppress(tk.TclError):
            self.root.destroy()

    def run(self) -> None:
        self.root.mainloop()

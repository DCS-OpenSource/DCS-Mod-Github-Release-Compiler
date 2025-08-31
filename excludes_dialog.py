# excludes_dialog.py
# Dark-themed modal dialog to edit exclude directories/files lists.

import tkinter as tk
from tkinter import ttk, simpledialog, messagebox
from config_defaults import DEFAULT_EXCLUDE_DIRS, DEFAULT_EXCLUDE_FILES

# Palette (match the app)
DARK_BG = "#1e1e1e"
DARK_PANEL = "#252526"
DARK_TEXT = "#d4d4d4"
DARK_ACCENT = "#3a3d41"
DARK_ACCENT_2 = "#2d2f31"
DARK_FOCUS = "#0e639c"

class ExcludesDialog(tk.Toplevel):
    def __init__(self, master, dirs=None, files=None, title="Configure Exclusions"):
        super().__init__(master)
        self.title(title)
        self.transient(master)
        self.grab_set()
        self.resizable(True, True)

        # Data (copy to avoid mutating caller on cancel)
        self._dirs = list(dirs) if dirs is not None else list(DEFAULT_EXCLUDE_DIRS)
        self._files = list(files) if files is not None else list(DEFAULT_EXCLUDE_FILES)

        # Always-dark style
        self._apply_dark_style()

        # Layout
        container = ttk.Frame(self, padding=14, style="Pane.TFrame")
        container.grid(row=0, column=0, sticky="nsew")
        self.rowconfigure(0, weight=1)
        self.columnconfigure(0, weight=1)

        # Two columns: Directories (left), Files (right)
        left = ttk.Frame(container, style="Pane.TFrame")
        right = ttk.Frame(container, style="Pane.TFrame")
        left.grid(row=0, column=0, sticky="nsew", padx=(0,8))
        right.grid(row=0, column=1, sticky="nsew", padx=(8,0))
        container.columnconfigure(0, weight=1)
        container.columnconfigure(1, weight=1)
        container.rowconfigure(0, weight=1)

        # --- Directories ---
        ttk.Label(left, text="Exclude directories", style="Label.TLabel").grid(row=0, column=0, sticky="w")
        lf = ttk.Frame(left, style="Pane.TFrame")
        lf.grid(row=1, column=0, sticky="nsew", pady=(6,8))
        left.rowconfigure(1, weight=1)
        lf.rowconfigure(0, weight=1); lf.columnconfigure(0, weight=1)
        self.dir_scroll = ttk.Scrollbar(lf, orient=tk.VERTICAL, style="Vertical.TScrollbar")
        self.dir_list = tk.Listbox(
            lf, activestyle="dotbox", bg=DARK_PANEL, fg=DARK_TEXT,
            selectbackground=DARK_FOCUS, selectforeground="white",
            highlightthickness=1, highlightbackground=DARK_ACCENT,
            bd=0, relief="flat", height=14, yscrollcommand=self.dir_scroll.set
        )
        self.dir_scroll.config(command=self.dir_list.yview)
        self.dir_list.grid(row=0, column=0, sticky="nsew")
        self.dir_scroll.grid(row=0, column=1, sticky="ns")
        for d in self._dirs: self.dir_list.insert(tk.END, d)

        dir_ctrl = ttk.Frame(left, style="Pane.TFrame")
        dir_ctrl.grid(row=2, column=0, sticky="ew")
        dir_ctrl.columnconfigure(0, weight=1)
        self.dir_entry = ttk.Entry(dir_ctrl, style="Entry.TEntry")
        self.dir_entry.grid(row=0, column=0, sticky="ew", padx=(0,8))
        ttk.Button(dir_ctrl, text="Add", command=self._add_dir, style="Btn.TButton", width=8)\
            .grid(row=0, column=1, padx=(0,6))
        ttk.Button(dir_ctrl, text="Remove", command=lambda: self._remove_selected(self.dir_list),
                   style="Btn.Danger.TButton", width=8).grid(row=0, column=2)

        # --- Files ---
        ttk.Label(right, text="Exclude files", style="Label.TLabel").grid(row=0, column=0, sticky="w")
        rf = ttk.Frame(right, style="Pane.TFrame")
        rf.grid(row=1, column=0, sticky="nsew", pady=(6,8))
        right.rowconfigure(1, weight=1)
        rf.rowconfigure(0, weight=1); rf.columnconfigure(0, weight=1)
        self.file_scroll = ttk.Scrollbar(rf, orient=tk.VERTICAL, style="Vertical.TScrollbar")
        self.file_list = tk.Listbox(
            rf, activestyle="dotbox", bg=DARK_PANEL, fg=DARK_TEXT,
            selectbackground=DARK_FOCUS, selectforeground="white",
            highlightthickness=1, highlightbackground=DARK_ACCENT,
            bd=0, relief="flat", height=14, yscrollcommand=self.file_scroll.set
        )
        self.file_scroll.config(command=self.file_list.yview)
        self.file_list.grid(row=0, column=0, sticky="nsew")
        self.file_scroll.grid(row=0, column=1, sticky="ns")
        for f in self._files: self.file_list.insert(tk.END, f)

        file_ctrl = ttk.Frame(right, style="Pane.TFrame")
        file_ctrl.grid(row=2, column=0, sticky="ew")
        file_ctrl.columnconfigure(0, weight=1)
        self.file_entry = ttk.Entry(file_ctrl, style="Entry.TEntry")
        self.file_entry.grid(row=0, column=0, sticky="ew", padx=(0,8))
        ttk.Button(file_ctrl, text="Add", command=self._add_file, style="Btn.TButton", width=8)\
            .grid(row=0, column=1, padx=(0,6))
        ttk.Button(file_ctrl, text="Remove", command=lambda: self._remove_selected(self.file_list),
                   style="Btn.Danger.TButton", width=8).grid(row=0, column=2)

        # --- Bottom buttons ---
        bottom = ttk.Frame(container, style="Pane.TFrame")
        bottom.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(12,0))
        bottom.columnconfigure(0, weight=1)

        ttk.Button(bottom, text="Reset to defaults", command=self._reset_defaults, style="Btn.TButton")\
            .grid(row=0, column=0, sticky="w")
        ttk.Button(bottom, text="Cancel", command=self._cancel, style="Btn.TButton", width=10)\
            .grid(row=0, column=1, sticky="e", padx=(8,0))
        ttk.Button(bottom, text="OK", command=self._ok, style="Btn.Primary.TButton", width=10)\
            .grid(row=0, column=2, sticky="e")

        # Keyboard/close
        self.bind("<Escape>", lambda e: self._cancel())
        self.protocol("WM_DELETE_WINDOW", self._cancel)

        # Size
        self.geometry("900x520+120+120")

        # Make modal
        self.wait_visibility()
        self.focus_set()

    # --- public result API ---
    @property
    def result(self):
        """Returns (dirs_list, files_list) after OK; None if cancelled."""
        return getattr(self, "_result", None)

    # --- actions ---
    def _add_dir(self):
        val = self.dir_entry.get().strip()
        if val:
            self.dir_list.insert(tk.END, val)
            self.dir_entry.delete(0, tk.END)

    def _add_file(self):
        val = self.file_entry.get().strip()
        if val:
            self.file_list.insert(tk.END, val)
            self.file_entry.delete(0, tk.END)

    def _remove_selected(self, listbox):
        sel = listbox.curselection()
        for idx in reversed(sel):
            listbox.delete(idx)

    def _reset_defaults(self):
        self.dir_list.delete(0, tk.END)
        self.file_list.delete(0, tk.END)
        for d in DEFAULT_EXCLUDE_DIRS: self.dir_list.insert(tk.END, d)
        for f in DEFAULT_EXCLUDE_FILES: self.file_list.insert(tk.END, f)

    def _cancel(self):
        self._result = None
        self.grab_release()
        self.destroy()

    def _ok(self):
        dirs = [self.dir_list.get(i) for i in range(self.dir_list.size())]
        files = [self.file_list.get(i) for i in range(self.file_list.size())]
        self._result = (dirs, files)
        self.grab_release()
        self.destroy()

    # --- styling ---
    def _apply_dark_style(self):
        style = ttk.Style(self)
        try:
            style.theme_use('clam')
        except tk.TclError:
            pass

        style.configure(".", background=DARK_BG, foreground=DARK_TEXT)
        style.configure("Pane.TFrame", background=DARK_BG, foreground=DARK_TEXT)
        style.configure("Label.TLabel", background=DARK_BG, foreground=DARK_TEXT)

        style.configure("TEntry",
                        fieldbackground=DARK_PANEL, background=DARK_PANEL, foreground=DARK_TEXT,
                        bordercolor=DARK_ACCENT, lightcolor=DARK_ACCENT, darkcolor=DARK_ACCENT)
        style.configure("Entry.TEntry",
                        fieldbackground=DARK_PANEL, background=DARK_PANEL, foreground=DARK_TEXT,
                        bordercolor=DARK_ACCENT, lightcolor=DARK_ACCENT, darkcolor=DARK_ACCENT)

        style.configure("TButton",
                        background=DARK_ACCENT, foreground=DARK_TEXT,
                        bordercolor=DARK_ACCENT_2)
        style.configure("Btn.Primary.TButton",
                        background="#0e639c", foreground="white",
                        bordercolor="#094771")
        style.configure("Btn.Danger.TButton",
                        background="#a10022", foreground="white",
                        bordercolor="#7a001a")

        style.configure("Vertical.TScrollbar",
                        background=DARK_PANEL, troughcolor=DARK_BG,
                        bordercolor=DARK_ACCENT, arrowcolor=DARK_TEXT)
    
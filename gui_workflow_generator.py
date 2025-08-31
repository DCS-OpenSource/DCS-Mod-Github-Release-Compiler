# gui_workflow_generator.py
# Main Tkinter GUI app for building a GitHub Actions workflow (tag-triggered only)
# - Always-dark UI
# - Exclusions live in a modal ("Configure Exclusions…")
# - CMake vs .sln mutual exclusivity
# - Livery multi-pack zip support (<=2GB each)

import os, sys
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from pathlib import Path

from workflow_builder import build_yaml
from config_defaults import DEFAULT_EXCLUDE_DIRS, DEFAULT_EXCLUDE_FILES
from codeview import CodeView
from excludes_dialog import ExcludesDialog

DARK_BG = "#1e1e1e"
DARK_PANEL = "#252526"
DARK_TEXT = "#d4d4d4"
DARK_ACCENT = "#3a3d41"
DARK_ACCENT_2 = "#2d2f31"
DARK_FOCUS = "#0e639c"

class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("DCS Mod – GitHub Actions Workflow Generator")
        self.minsize(1180, 780)
        self._apply_dark_style()

        # state
        self.workflow_name = tk.StringVar(value="Zip DCS Mod (flat root)")
        self.runs_on = tk.StringVar(value="windows-2022")
        self.tag_pattern = tk.StringVar(value="v*")
        self.mod_folder_name = tk.StringVar(value="MyMod")
        self.zip_basename = tk.StringVar(value="MyMod")
        self.include_submodules = tk.BooleanVar(value=True)
        self.verify_submodules = tk.BooleanVar(value=True)
        self.cmake_exporter = tk.BooleanVar(value=False)
        self.use_lfs = tk.BooleanVar(value=False)

        self.use_sln = tk.BooleanVar(value=False)
        self.sln_path = tk.StringVar(value="")  # relative

        self.exclude_dirs = DEFAULT_EXCLUDE_DIRS.copy()
        self.exclude_files = DEFAULT_EXCLUDE_FILES.copy()

        # livery multi-pack
        self.livery_enabled = tk.BooleanVar(value=False)
        self.livery_src = tk.StringVar(value="")
        self.livery_zip_path = tk.StringVar(value="")  # inside-zip layout

        # layout
        paned = ttk.Panedwindow(self, orient=tk.HORIZONTAL)
        paned.pack(fill=tk.BOTH, expand=True)
        left = ttk.Frame(paned, padding=12, style="Pane.TFrame")
        right = ttk.Frame(paned, padding=0, style="Pane.TFrame")
        paned.add(left, weight=0); paned.add(right, weight=1)

        row = 0
        def entry(label, var):
            nonlocal row
            ttk.Label(left, text=label, style="Label.TLabel").grid(row=row, column=0, sticky="w"); row += 1
            e = ttk.Entry(left, textvariable=var, style="Entry.TEntry")
            e.grid(row=row, column=0, sticky="ew", pady=(2,10)); row += 1
            return e

        entry("Workflow name", self.workflow_name)
        entry("Runs on (e.g., windows-2022)", self.runs_on)
        entry("Tag pattern", self.tag_pattern)
        entry("Mod folder (inside zip)", self.mod_folder_name)
        entry("ZIP label (pretty)", self.zip_basename)

        for txt, var, cb in [
            ("Include submodules (recursive)", self.include_submodules, None),
            ("Verify submodules", self.verify_submodules, None),
            ("CMAKE Exporter (configure & build)", self.cmake_exporter, self._on_toggle_cmake),
            ("Use Git LFS (fetch large files)", self.use_lfs, None),
            ("Build Visual Studio .sln", self.use_sln, self._on_toggle_sln),
        ]:
            ttk.Checkbutton(left, text=txt, variable=var, style="Check.TCheckbutton",
                            command=cb).grid(row=row, column=0, sticky="w", pady=2); row += 1

        # .sln path (no browse button)
        self.sln_frame = ttk.Frame(left, style="Pane.TFrame")
        self.sln_frame.grid(row=row, column=0, sticky="ew", pady=(2,10))
        self.sln_frame.columnconfigure(0, weight=1)
        ttk.Label(self.sln_frame, text=".sln path (relative to repo root, e.g. EFM Source Code/AH1G.sln)", style="Label.TLabel")\
            .grid(row=0, column=0, sticky="w", pady=(0,4))
        self.sln_entry = ttk.Entry(self.sln_frame, textvariable=self.sln_path, style="Entry.TEntry")
        self.sln_entry.grid(row=1, column=0, sticky="ew")
        row += 1
        if not self.use_sln.get():
            self.sln_frame.grid_remove()

        excl_bar = ttk.Frame(left, style="Pane.TFrame")
        excl_bar.grid(row=row, column=0, sticky="ew", pady=(8,2)); row += 1
        excl_bar.columnconfigure(0, weight=1)
        ttk.Button(excl_bar, text="Configure Exclusions…", command=self._open_exclusions,
                   style="Btn.TButton").grid(row=0, column=0, sticky="w")
        self.excl_summary = ttk.Label(excl_bar, text=self._excl_summary_text(), style="Label.TLabel")
        self.excl_summary.grid(row=0, column=1, sticky="e")

        ttk.Separator(left, style="Sep.TSeparator").grid(row=row, column=0, sticky="ew", pady=10); row += 1

        # livery zip config
        ttk.Checkbutton(left, text="Create separate livery .zip (auto-split if >2GB)", variable=self.livery_enabled,
                        style="Check.TCheckbutton", command=self._on_toggle_livery)\
            .grid(row=row, column=0, sticky="w", pady=2); row += 1

        self.livery_frame = ttk.Frame(left, style="Pane.TFrame")
        self.livery_frame.grid(row=row, column=0, sticky="ew", pady=(2,10))
        self.livery_frame.columnconfigure(0, weight=1)

        ttk.Label(self.livery_frame, text="Livery source folder (relative to repo root)", style="Label.TLabel")\
            .grid(row=0, column=0, sticky="w")
        self.liv_src_entry = ttk.Entry(self.livery_frame, textvariable=self.livery_src, style="Entry.TEntry")
        self.liv_src_entry.grid(row=1, column=0, sticky="ew", pady=(2,6))

        ttk.Label(self.livery_frame, text="Path inside livery zip (e.g. Saved Games/DCS.openbeta/Liveries/AH-1G)", style="Label.TLabel")\
            .grid(row=2, column=0, sticky="w")
        self.liv_dest_entry = ttk.Entry(self.livery_frame, textvariable=self.livery_zip_path, style="Entry.TEntry")
        self.liv_dest_entry.grid(row=3, column=0, sticky="ew", pady=(2,0))

        row += 1
        if not self.livery_enabled.get():
            self.livery_frame.grid_remove()

        ctrl = ttk.Frame(left, style="Pane.TFrame")
        ctrl.grid(row=row, column=0, sticky="ew", pady=(6,0)); row += 1
        ttk.Button(ctrl, text="Copy", command=self._copy_preview, style="Btn.TButton").pack(side=tk.RIGHT)
        ttk.Button(ctrl, text="Save Workflow", command=self._save_file, style="Btn.Primary.TButton").pack(side=tk.RIGHT, padx=(8,10))
        left.columnconfigure(0, weight=1)

        self.code = CodeView(right, dark=True)
        self.code.pack(fill=tk.BOTH, expand=True)

        for var in [self.workflow_name, self.runs_on, self.tag_pattern,
                    self.mod_folder_name, self.zip_basename,
                    self.include_submodules, self.verify_submodules,
                    self.cmake_exporter, self.use_lfs, self.use_sln, self.sln_path,
                    self.livery_enabled, self.livery_src, self.livery_zip_path]:
            var.trace_add("write", lambda *_: self._refresh_preview())

        self._refresh_preview()

    # exclusion modal
    def _open_exclusions(self):
        dlg = ExcludesDialog(self, dirs=self.exclude_dirs, files=self.exclude_files)
        self.wait_window(dlg)
        if dlg.result is not None:
            self.exclude_dirs, self.exclude_files = dlg.result
            self.excl_summary.configure(text=self._excl_summary_text())
            self._refresh_preview()

    def _excl_summary_text(self):
        return f"Directories: {len(self.exclude_dirs)} • Files: {len(self.exclude_files)}"

    # toggles
    def _on_toggle_cmake(self):
        if self.cmake_exporter.get() and self.use_sln.get():
            self.use_sln.set(False)
            self._toggle_sln_visibility(False)
        self._refresh_preview()

    def _on_toggle_sln(self):
        checked = self.use_sln.get()
        self._toggle_sln_visibility(checked)
        if checked and self.cmake_exporter.get():
            self.cmake_exporter.set(False)
        self._refresh_preview()

    def _toggle_sln_visibility(self, show: bool):
        (self.sln_frame.grid if show else self.sln_frame.grid_remove)()

    def _on_toggle_livery(self):
        (self.livery_frame.grid if self.livery_enabled.get() else self.livery_frame.grid_remove)()
        self._refresh_preview()

    # build cfg
    def _collect_cfg(self):
        use_sln = self.use_sln.get()
        cmake = self.cmake_exporter.get()
        if use_sln and cmake:
            cmake = False  # prefer .sln defensively

        return dict(
            workflow_name=(self.workflow_name.get().strip() or "Zip DCS Mod (flat root)"),
            runs_on=(self.runs_on.get().strip() or "windows-2022"),
            tag_pattern=(self.tag_pattern.get().strip() or "v*"),
            mod_folder_name=(self.mod_folder_name.get().strip() or "MyMod"),
            zip_basename=(self.zip_basename.get().strip() or "MyMod"),
            include_submodules=self.include_submodules.get(),
            verify_submodules=self.verify_submodules.get(),
            cmake_exporter=cmake,
            use_lfs=self.use_lfs.get(),
            use_sln=use_sln,
            sln_path=self.sln_path.get().strip(),
            exclude_dirs=self.exclude_dirs,
            exclude_files=self.exclude_files,

            livery_enabled=self.livery_enabled.get(),
            livery_src=self.livery_src.get().strip(),
            livery_zip_path=self.livery_zip_path.get().strip(),
        )

    def _refresh_preview(self):
        yaml = build_yaml(self._collect_cfg())
        self.code.set(yaml)

    # copy/save
    def _copy_preview(self):
        self.clipboard_clear()
        self.clipboard_append(self.code.get())
        self.update()
        messagebox.showinfo("Copied", "Workflow YAML copied to clipboard.")

    def _save_file(self):
        path = filedialog.asksaveasfilename(
            initialfile=".github/workflows/main.yml",
            defaultextension=".yml",
            filetypes=[("YAML files", "*.yml;*.yaml")]
        )
        if not path:
            return
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        Path(path).write_text(self.code.get(), encoding="utf-8")
        messagebox.showinfo("Saved", f"Workflow saved to {path}")

    # dark theme
    def _apply_dark_style(self):
        style = ttk.Style()
        try: style.theme_use('clam')
        except tk.TclError: pass
        style.configure(".", background=DARK_BG, foreground=DARK_TEXT)
        style.configure("Pane.TFrame", background=DARK_BG, foreground=DARK_TEXT)
        style.configure("Label.TLabel", background=DARK_BG, foreground=DARK_TEXT)
        style.configure("Entry.TEntry",
                        fieldbackground=DARK_PANEL, background=DARK_PANEL, foreground=DARK_TEXT,
                        bordercolor=DARK_ACCENT, lightcolor=DARK_ACCENT, darkcolor=DARK_ACCENT)
        style.configure("Check.TCheckbutton", background=DARK_BG, foreground=DARK_TEXT)
        style.configure("Btn.TButton", background=DARK_ACCENT, foreground=DARK_TEXT)
        style.configure("Btn.Primary.TButton", background="#0e639c", foreground="white")
        style.configure("Btn.Danger.TButton", background="#a10022", foreground="white")
        style.configure("Sep.TSeparator", background=DARK_ACCENT)
        self.configure(bg=DARK_BG)

if __name__ == "__main__":
    App().mainloop()

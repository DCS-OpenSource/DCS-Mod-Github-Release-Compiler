# codeview.py
# CodeView widget for previewing YAML with line numbers, dark mode, syntax highlighting

import tkinter as tk
from tkinter import ttk, font as tkfont
import re

YAML_PATTERNS = [
    ("comment", re.compile(r"#.*?$", re.MULTILINE)),
    ("key",     re.compile(r"(^|\n)([ \t\-]*)([A-Za-z0-9_\-]+)(?=\s*:)", re.MULTILINE)),
    ("string",  re.compile(r"(\"[^\"\\]*(?:\\.[^\"\\]*)*\")|('[^'\\]*(?:\\.[^'\\]*)*')")),
    ("number",  re.compile(r"(?<=:\s)(?:-?\d+(?:\.\d+)?)(?=\s|$)")),
    ("bool",    re.compile(r"(?<=:\s)(?:true|false|null)\b", re.IGNORECASE)),
    ("punct",   re.compile(r":[ ]|^- |^-\s", re.MULTILINE)),
]

class CodeView(ttk.Frame):
    """Text widget with line-number gutter, dark/light themes, YAML highlighting."""
    def __init__(self, master, dark=True):
        super().__init__(master)
        self.dark = bool(dark)

        # Scrollbars + layout
        self.vsb = ttk.Scrollbar(self, orient=tk.VERTICAL)
        self.hsb = ttk.Scrollbar(self, orient=tk.HORIZONTAL)
        self.gutter = tk.Canvas(self, width=52, highlightthickness=0)
        self.text = tk.Text(self, wrap="none", undo=True,
                            xscrollcommand=self.hsb.set, yscrollcommand=self._on_textscroll)
        self.hsb.config(command=self.text.xview)
        self.vsb.config(command=self._on_gutterscroll)
        self.gutter.grid(row=0, column=0, sticky="ns")
        self.text.grid(row=0, column=1, sticky="nsew")
        self.vsb.grid(row=0, column=2, sticky="ns")
        self.hsb.grid(row=1, column=1, sticky="ew")
        self.rowconfigure(0, weight=1)
        self.columnconfigure(1, weight=1)

        # Font
        self.font_mono = tkfont.Font(
            family=("Consolas" if "Consolas" in tkfont.families() else "Courier New"),
            size=11
        )
        self.text.configure(font=self.font_mono)

        self._apply_theme()

        # Tags
        colors_dark = dict(
            comment="#6a9955", key="#4fc1ff", string="#ce9178",
            number="#b5cea8", bool="#569cd6", punct="#dcdcaa"
        )
        colors_light = dict(
            comment="#008000", key="#0451a5", string="#a31515",
            number="#098658", bool="#0000ff", punct="#795e26"
        )
        pal = colors_dark if self.dark else colors_light
        for tag, color in pal.items():
            self.text.tag_configure(tag, foreground=color)
        self.text.tag_configure("key", font=tkfont.Font(
            family=self.font_mono.actual("family"),
            size=self.font_mono.actual("size"),
            weight="bold"
        ))

        # Bindings
        self.text.bind("<<Modified>>", self._on_modified)
        self.text.bind("<KeyRelease>", self._debounce_highlight)
        self.text.bind("<MouseWheel>", self._sync_mousewheel)
        self.text.bind("<Shift-MouseWheel>", self._shift_wheel)
        self.text.bind("<Button-4>", self._sync_mousewheel)   # Linux
        self.text.bind("<Button-5>", self._sync_mousewheel)

        self.after_id = None
        self._redraw_gutter()

    # --- theme ---
    def _apply_theme(self):
        if self.dark:
            colors = dict(bg="#1e1e1e", fg="#d4d4d4", selbg="#264f78",
                          gutter_bg="#252526", gutter_fg="#858585", border="#3c3c3c")
        else:
            colors = dict(bg="#ffffff", fg="#1e1e1e", selbg="#add6ff",
                          gutter_bg="#f3f3f3", gutter_fg="#6b6b6b", border="#d0d0d0")
        self.colors = colors
        self.text.configure(
            background=colors["bg"], foreground=colors["fg"],
            insertbackground=colors["fg"], selectbackground=colors["selbg"],
            highlightthickness=1, highlightbackground=colors["border"]
        )
        self.gutter.configure(background=colors["gutter_bg"])

    def toggle_theme(self):
        self.dark = not self.dark
        self._apply_theme()
        self.highlight_all(force=True)
        self._redraw_gutter()

    # --- public API ---
    def set(self, text):
        self.text.delete("1.0", tk.END)
        self.text.insert("1.0", text)
        self.highlight_all(force=True)
        self._redraw_gutter()

    def get(self):
        return self.text.get("1.0", tk.END)

    # --- scrolling / gutter ---
    def _on_textscroll(self, *args):
        self.vsb.set(*args)
        self._redraw_gutter()

    def _on_gutterscroll(self, *args):
        self.text.yview(*args)
        self._redraw_gutter()

    def _sync_mousewheel(self, _event):
        self.after_idle(self._redraw_gutter)

    def _shift_wheel(self, event):
        if event.delta:
            self.text.xview_scroll(-1 if event.delta > 0 else 1, "units")
        else:
            self.text.xview_scroll(-1 if event.num == 4 else 1, "units")
        return "break"

    def _redraw_gutter(self):
        self.gutter.delete("all")
        i = self.text.index("@0,0")
        while True:
            dline = self.text.dlineinfo(i)
            if dline is None:
                break
            y = dline[1]
            lineno = str(i).split(".")[0]
            self.gutter.create_text(50, y, anchor="ne", text=lineno,
                                    fill=self.colors["gutter_fg"], font=self.font_mono)
            i = self.text.index(f"{i}+1line")
        self.gutter.create_line(51, 0, 51, self.text.winfo_height(), fill=self.colors["border"])

    # --- highlighting ---
    def _on_modified(self, _):
        self.text.tk.call(self.text._w, 'edit', 'modified', 0)
        self._debounce_highlight()

    def _debounce_highlight(self, *_):
        if self.after_id:
            self.after_cancel(self.after_id)
        self.after_id = self.after(120, self.highlight_all)

    def highlight_all(self, force=False):
        if force and self.after_id:
            self.after_cancel(self.after_id)
        for tag, _ in YAML_PATTERNS:
            self.text.tag_remove(tag, "1.0", tk.END)

        text = self.text.get("1.0", tk.END)
        for tag, pattern in YAML_PATTERNS:
            for m in pattern.finditer(text):
                if tag == "key":
                    start, end = m.start(3), m.end(3)
                else:
                    start, end = m.span()
                s = f"1.0+{start}c"
                e = f"1.0+{end}c"
                self.text.tag_add(tag, s, e)

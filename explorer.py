"""Built-in library explorer and text progress bar for Ripit.

LibraryExplorer: one tree of folders and tracks. Click a folder to save rips
there (it's marked "Saving here"); double-click or use the arrow to open it and
see its tracks underneath, newest first. Open folders refresh every couple of
seconds, so new rips appear on their own and glow until Ripit is closed.

TextProgressBar: a progress bar with the current log/status message written
inside it. Clicking it calls on_click (Ripit uses that to open the full log).
"""
import datetime
import os
import string
import sys
import time
import tkinter as tk
import tkinter.font as tkfont
from tkinter import ttk

import customtkinter as ctk

AUDIO_EXTS = {".aiff", ".aif", ".wav", ".mp3", ".flac", ".m4a", ".ogg", ".opus"}
_IS_WINDOWS = os.name == "nt"
_IS_MAC = sys.platform == "darwin"
_POLL_MS = 2000
_PH = "::ripit-placeholder::"   # dummy child id so unopened folders show an arrow


def _norm(path):
    """Comparable form of a path (case-insensitive on Windows, no trailing slash)."""
    return os.path.normcase(os.path.normpath(os.path.expanduser(path)))


def _blend(hex_a, hex_b, amount):
    """Mixes two #RRGGBB colours; amount=0 gives a, amount=1 gives b."""
    a = [int(hex_a[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(hex_b[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(x + (y - x) * amount):02x}" for x, y in zip(a, b))


def _scaling(widget):
    try:
        return ctk.ScalingTracker.get_widget_scaling(widget)
    except Exception:
        return 1.0


def _root_folders():
    """Top-level places shown in the tree: home, plus drives / USB sticks."""
    roots = [("Home", os.path.expanduser("~"))]
    if _IS_WINDOWS:
        system_drive = os.environ.get("SystemDrive", "C:").upper()
        for letter in string.ascii_uppercase:
            drive = f"{letter}:\\"
            if os.path.isdir(drive):
                label = f"{letter}: drive" + (" (system)" if f"{letter}:" == system_drive else "")
                roots.append((label, drive))
    elif _IS_MAC:
        try:
            for name in sorted(os.listdir("/Volumes")):
                path = os.path.join("/Volumes", name)
                if os.path.isdir(path) and not os.path.islink(path):
                    roots.append((name, path))
        except OSError:
            pass
    else:
        user = os.environ.get("USER", "")
        for base in (f"/media/{user}", f"/run/media/{user}", "/mnt"):
            try:
                for name in sorted(os.listdir(base)):
                    path = os.path.join(base, name)
                    if os.path.isdir(path):
                        roots.append((name, path))
            except OSError:
                continue
    return roots


def _is_hidden(entry):
    if entry.name.startswith(".") or entry.name.startswith("$"):
        return True
    if _IS_WINDOWS:
        try:
            return bool(entry.stat().st_file_attributes & 0x6)  # hidden | system
        except (OSError, AttributeError):
            return False
    return False


def _nice_time(ts):
    when = datetime.datetime.fromtimestamp(ts)
    today = datetime.date.today()
    if when.date() == today:
        return when.strftime("%I:%M %p").lstrip("0")
    if when.date() == today - datetime.timedelta(days=1):
        return "Yesterday"
    if when.year == today.year:
        return when.strftime("%b %d").replace(" 0", " ")
    return when.strftime("%b %d, %Y").replace(" 0", " ")


class TextProgressBar(tk.Canvas):
    """Rounded progress bar with a message drawn inside it."""

    def __init__(self, master, font_family, on_click=None, height=30):
        self._scale = _scaling(master)
        super().__init__(master, height=round(height * self._scale),
                         highlightthickness=0, bd=0, cursor="hand2")
        self._value = 0.0
        self._text = "Ready"
        self._font = tkfont.Font(family=font_family, size=-round(12 * self._scale))
        self._colors = {"canvas": "#282828", "trough": "#32302F", "fill": "#5a4a28",
                        "line": "#FABD2F", "text": "#EBDBB2", "muted": "#665C54"}
        self.bind("<Configure>", lambda e: self._redraw())
        if on_click:
            self.bind("<Button-1>", lambda e: on_click())

    # Same names as CTkProgressBar so existing code keeps working
    def set(self, value):
        self._value = max(0.0, min(1.0, float(value or 0)))
        self._redraw()

    def get(self):
        return self._value

    def set_text(self, text):
        text = " ".join(str(text).split())  # one line, no extra spaces
        if text:
            self._text = text
            self._redraw()

    def set_colors(self, canvas, trough, accent, text, muted):
        self._colors = {"canvas": canvas, "trough": trough,
                        "fill": _blend(trough, accent, 0.30), "line": accent,
                        "text": text, "muted": muted}
        self.configure(bg=canvas)
        self._redraw()

    def _rounded(self, x1, y1, x2, y2, r, color):
        if x2 - x1 < 2 * r:
            r = max(0, (x2 - x1) / 2)
        pts = [x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r, x2, y2 - r, x2, y2,
               x2 - r, y2, x1 + r, y2, x1, y2, x1, y2 - r, x1, y1 + r, x1, y1]
        self.create_polygon(pts, smooth=True, fill=color, outline=color)

    def _redraw(self):
        self.delete("all")
        w, h = self.winfo_width(), self.winfo_height()
        if w < 10:
            return
        c, s = self._colors, self._scale
        r = round(6 * s)
        self._rounded(0, 0, w, h, r, c["trough"])
        if self._value > 0:
            fill_w = max(2 * r, w * self._value)
            self._rounded(0, 0, fill_w, h, r, c["fill"])
            line_h = max(2, round(3 * s))
            self.create_rectangle(r / 2, h - line_h, max(r / 2, fill_w - r / 2), h,
                                  fill=c["line"], outline=c["line"])

        pad = round(12 * s)
        pct = f"{round(self._value * 100)}%" if 0 < self._value < 1 else ""
        pct_w = self._font.measure(pct) + pad if pct else 0
        if pct:
            self.create_text(w - pad, h / 2 - 1, text=pct, anchor="e",
                             fill=c["muted"], font=self._font)
        # Shorten the message with "..." so it always fits inside the bar
        room = w - 2 * pad - pct_w
        text = self._text
        if self._font.measure(text) > room:
            while text and self._font.measure(text + "...") > room:
                text = text[:-1]
            text += "..."
        self.create_text(pad, h / 2 - 1, text=text, anchor="w",
                         fill=c["text"], font=self._font)


def _make_icons(size, colors):
    """Draws the tree's small icons with Pillow (crisp at any screen scale)."""
    try:
        import base64
        import io
        from PIL import Image, ImageDraw
    except Exception:
        return {}
    big = 64

    def render(draw_fn, color):
        # Drawn large then shrunk for smooth edges; handed to Tk as PNG data
        # (Tk reads PNG natively, so no extra Pillow-Tk bridge is needed).
        img = Image.new("RGBA", (big, big), (0, 0, 0, 0))
        draw_fn(ImageDraw.Draw(img), color)
        buf = io.BytesIO()
        img.resize((size, size), Image.LANCZOS).save(buf, format="PNG")
        return tk.PhotoImage(data=base64.b64encode(buf.getvalue()).decode("ascii"))

    def folder(d, c):
        d.rounded_rectangle((6, 16, 58, 52), radius=6, outline=c, width=6)
        d.polygon([(6, 20), (6, 12), (26, 12), (32, 18)], fill=c)

    def folder_full(d, c):
        d.rounded_rectangle((6, 16, 58, 52), radius=6, fill=c)
        d.polygon([(6, 20), (6, 12), (26, 12), (32, 18)], fill=c)

    def note(d, c):
        d.line((24, 46, 24, 12), fill=c, width=6)
        d.line((50, 40, 50, 8), fill=c, width=6)
        d.line((24, 12, 50, 6), fill=c, width=8)
        d.ellipse((8, 38, 28, 56), fill=c)
        d.ellipse((34, 32, 54, 50), fill=c)

    def drive(d, c):
        d.rounded_rectangle((8, 18, 56, 46), radius=6, outline=c, width=6)
        d.ellipse((42, 29, 49, 36), fill=c)

    try:
        return {
            "folder": render(folder, colors["muted"]),
            "folder_save": render(folder_full, colors["accent"]),
            "note": render(note, colors["muted"]),
            "note_new": render(note, colors["accent"]),
            "drive": render(drive, colors["muted"]),
        }
    except Exception:
        return {}   # icons are decoration: never let them stop the app


class LibraryExplorer(ctk.CTkFrame):
    """One tree of folders and tracks, bound to a StringVar holding the save folder."""

    def __init__(self, master, path_var, ui_font, heavy_font):
        super().__init__(master, fg_color="transparent")
        self.path_var = path_var
        self._scale = _scaling(master)
        self._loaded = set()        # folders whose contents have been listed
        self._tracks_sig = {}       # folder -> snapshot of its tracks (skip redraws)
        self._known = {}            # folder -> track names present when first listed
        self._save_node = None      # the folder marked "Saving here"
        self._reveal_job = None
        self._icons = {}
        self._roots = set()
        self._icon_cache = {}

        s = self._scale
        self._font = (ui_font, -round(13 * s))
        self._bold = (ui_font, -round(13 * s), "bold")
        self._style = ttk.Style(self)
        try:
            self._style.theme_use("clam")
        except tk.TclError:
            pass
        self._style.layout("Ripit.Treeview", [("Treeview.treearea", {"sticky": "nswe"})])
        self._style.configure("Ripit.Treeview", rowheight=round(28 * s), font=self._font,
                              borderwidth=0, relief="flat", indent=round(20 * s))

        # --- Header ---
        head = ctk.CTkFrame(self, fg_color="transparent")
        head.pack(fill="x", pady=(0, 6))
        self.title_label = ctk.CTkLabel(head, text="Library", font=(heavy_font, 13, "bold"))
        self.title_label.pack(side="left")
        self.hint_label = ctk.CTkLabel(head, text="Click a folder to save there  ·  double-click to open",
                                       font=(ui_font, 12))
        self.hint_label.pack(side="left", padx=(12, 0))
        self.collapse_btn = ctk.CTkButton(head, text="Collapse all", width=96, height=26,
                                          font=(ui_font, 12), border_width=1,
                                          command=self.collapse_all)
        self.collapse_btn.pack(side="right")

        # --- Tree ---
        self.box = ctk.CTkFrame(self, corner_radius=10)
        self.box.pack(fill="both", expand=True)
        self.tree = ttk.Treeview(self.box, style="Ripit.Treeview", columns=("info",),
                                 show="tree", selectmode="browse")
        self.tree.column("#0", stretch=True, width=round(380 * s))
        self.tree.column("info", stretch=False, width=round(110 * s), anchor="e")
        self.scroll = ctk.CTkScrollbar(self.box, command=self.tree.yview)
        self.tree.configure(yscrollcommand=self.scroll.set)
        self.scroll.pack(side="right", fill="y", padx=(0, 3), pady=6)
        self.tree.pack(side="left", fill="both", expand=True, padx=(8, 0), pady=8)

        for label, path in _root_folders():
            self._add_folder("", path, label, is_root=True)

        self.tree.bind("<<TreeviewOpen>>", self._on_open)
        self.tree.bind("<<TreeviewSelect>>", self._on_select)
        self.path_var.trace_add("write", lambda *a: self._schedule_reveal())
        self.after(100, self._reveal_current)
        self.after(_POLL_MS, self._poll)

    # ---------- theming ----------
    def set_theme(self, theme):
        surface, accent, text, muted = (theme["bg_surface"], theme["accent"],
                                        theme["text_main"], theme["text_muted"])
        sel = _blend(surface, accent, 0.16)
        glow = _blend(surface, accent, 0.10)
        self.box.configure(fg_color=surface)
        self.scroll.configure(fg_color=surface, button_color=_blend(surface, muted, 0.6),
                              button_hover_color=accent)
        self.title_label.configure(text_color=accent)
        self.hint_label.configure(text_color=muted)
        self.collapse_btn.configure(fg_color=theme["bg_canvas"], hover_color=sel,
                                    text_color=theme["text_bright"], border_color=muted)

        st = self._style
        st.configure("Ripit.Treeview", background=surface, fieldbackground=surface,
                     foreground=text)
        st.map("Ripit.Treeview", background=[("selected", sel)],
               foreground=[("selected", accent)])
        self.tree.tag_configure("saving", foreground=accent, font=self._bold)
        self.tree.tag_configure("new", foreground=accent, background=glow, font=self._bold)
        self.tree.tag_configure("muted", foreground=muted)

        key = (muted, accent)
        if key not in self._icon_cache:   # drawn once per theme, then reused
            self._icon_cache[key] = _make_icons(round(16 * self._scale),
                                                {"muted": muted, "accent": accent})
        self._icons = self._icon_cache[key]
        self._repaint_icons()

    def _icon(self, name):
        return self._icons.get(name, "")

    def _repaint_icons(self):
        def walk(node):
            for child in self.tree.get_children(node):
                if child.endswith(_PH):
                    continue
                if child.startswith("f:"):
                    new = "new" in self.tree.item(child, "tags")
                    self.tree.item(child, image=self._icon("note_new" if new else "note"))
                else:
                    if child == self._save_node:
                        name = "folder_save"
                    elif child in self._roots and child != os.path.expanduser("~"):
                        name = "drive"
                    else:
                        name = "folder"
                    self.tree.item(child, image=self._icon(name))
                    walk(child)
        walk("")

    # ---------- folders ----------
    def _count_tracks(self, path):
        try:
            return sum(1 for e in os.scandir(path)
                       if e.is_file() and os.path.splitext(e.name)[1].lower() in AUDIO_EXTS)
        except OSError:
            return 0

    def _count_text(self, path):
        n = self._count_tracks(path)
        return f"{n} track{'s' if n != 1 else ''}" if n else ""

    def _add_folder(self, parent, path, label=None, is_root=False):
        if self.tree.exists(path):   # e.g. home folder already shown as its own root
            return
        if is_root:
            self._roots.add(path)
        icon = "drive" if is_root and path != os.path.expanduser("~") else "folder"
        self.tree.insert(parent, "end", iid=path, text="  " + (label or os.path.basename(path) or path),
                         values=(self._count_text(path) if not is_root else "",),
                         image=self._icon(icon))
        self.tree.insert(path, "end", iid=path + _PH, text="")  # placeholder -> shows arrow

    def _populate(self, node):
        if node in self._loaded or node.startswith("f:"):
            return
        self._loaded.add(node)
        if self.tree.exists(node + _PH):
            self.tree.delete(node + _PH)
        try:
            entries = [e for e in os.scandir(node) if e.is_dir() and not _is_hidden(e)]
        except OSError:
            entries = []
        for entry in sorted(entries, key=lambda e: e.name.lower()):
            self._add_folder(node, entry.path)
        self._load_tracks(node)

    def _sync_folders(self, node):
        """Adds subfolders created since `node` was opened and drops deleted ones."""
        if node not in self._loaded:
            return
        try:
            on_disk = sorted((e.path for e in os.scandir(node) if e.is_dir() and not _is_hidden(e)),
                             key=lambda p: os.path.basename(p).lower())
        except OSError:
            return
        shown = [c for c in self.tree.get_children(node)
                 if not c.startswith("f:") and not c.endswith(_PH)]
        if shown == on_disk:
            return
        for gone in set(shown) - set(on_disk):
            self.tree.delete(gone)
            self._loaded.discard(gone)
        for index, path in enumerate(on_disk):
            if not self.tree.exists(path):
                self._add_folder(node, path)
                self.tree.move(path, node, index)

    def _load_tracks(self, node):
        """Lists the folder's tracks under its subfolders, newest first."""
        tracks = []
        try:
            for e in os.scandir(node):
                if e.is_file() and os.path.splitext(e.name)[1].lower() in AUDIO_EXTS:
                    st = e.stat()
                    tracks.append((e.name, st.st_size, st.st_mtime, e.path))
        except OSError:
            pass
        tracks.sort(key=lambda t: t[2], reverse=True)
        sig = tuple(t[:3] for t in tracks)
        if self._tracks_sig.get(node) == sig:
            return
        self._tracks_sig[node] = sig
        if node not in self._known:
            self._known[node] = {t[0] for t in tracks}
        known = self._known[node]

        for child in self.tree.get_children(node):
            if child.startswith("f:"):
                self.tree.delete(child)
        for name, size, mtime, path in tracks:
            stem, ext = os.path.splitext(name)
            label = stem if ext.lower() in (".aiff", ".aif") else f"{stem}  [{ext[1:].upper()}]"
            new = name not in known
            self.tree.insert(node, "end", iid="f:" + path, text="  " + label,
                             values=("Just now" if time.time() - mtime < 120 else _nice_time(mtime),),
                             image=self._icon("note_new" if new else "note"),
                             tags=("new",) if new else ())
        if node != self._save_node and node not in self._roots:
            self.tree.set(node, "info", self._count_text(node))

    def _on_open(self, _event=None):
        node = self.tree.focus()
        if node:
            self._populate(node)

    def _on_select(self, _event=None):
        sel = self.tree.selection()
        if not sel or sel[0].startswith("f:"):
            return
        path = sel[0]
        if _norm(path) != _norm(self.path_var.get()):
            self.path_var.set(path)
        self._mark_save(path)

    def _mark_save(self, node):
        if node == self._save_node:
            return
        old = self._save_node
        if old and self.tree.exists(old):
            self.tree.item(old, tags=(), image=self._icon("drive" if old in self._roots and
                                                          old != os.path.expanduser("~") else "folder"))
            if old not in self._roots:
                self.tree.set(old, "info", self._count_text(old))
        self._save_node = node
        if node and self.tree.exists(node):
            self.tree.item(node, tags=("saving",), image=self._icon("folder_save"))
            self.tree.set(node, "info", "Saving here")

    def collapse_all(self):
        for root in self.tree.get_children(""):
            for node in self._loaded:
                if self.tree.exists(node) and node not in self._roots:
                    self.tree.item(node, open=False)
            self.tree.item(root, open=root == os.path.expanduser("~"))
        self.tree.yview_moveto(0)

    # ---------- following the save folder ----------
    def _schedule_reveal(self):
        if self._reveal_job:
            self.after_cancel(self._reveal_job)
        self._reveal_job = self.after(400, self._reveal_current)

    def _reveal_current(self):
        self._reveal_job = None
        self.reveal(self.path_var.get())

    def reveal(self, path):
        """Opens the tree down to `path`, marks it as the save folder and shows its tracks."""
        target = _norm(path)
        best = None
        for root in self.tree.get_children(""):
            r = _norm(root)
            if target == r or target.startswith(r.rstrip(os.sep) + os.sep):
                if best is None or len(r) > len(_norm(best)):
                    best = root
        if best is None:
            self._mark_save(None)
            return
        node = best
        retried = False
        while _norm(node) != target:
            self._populate(node)
            self.tree.item(node, open=True)
            nxt = None
            for child in self.tree.get_children(node):
                if child.startswith("f:"):
                    continue
                c = _norm(child)
                if target == c or target.startswith(c.rstrip(os.sep) + os.sep):
                    nxt = child
                    break
            if nxt is None and not retried:
                self._sync_folders(node)   # the folder may have just been created
                retried = True
                continue
            if nxt is None:
                break
            node = nxt
            retried = False
        exists = _norm(node) == target
        name = os.path.basename(os.path.normpath(path)) or path
        if exists:
            self._populate(node)
            self.tree.item(node, open=True)
            self._mark_save(node)
            if self.tree.selection() != (node,):
                self.tree.selection_set(node)
            self.hint_label.configure(text="Click a folder to save there  ·  double-click to open")
        else:
            self._mark_save(None)
            self.tree.selection_remove(self.tree.selection())
            self.hint_label.configure(text=f"'{name}' doesn't exist yet - Ripit creates it on your first rip")
        self.tree.see(node)

    # ---------- live refresh ----------
    def _poll(self):
        try:
            for node in list(self._loaded):
                if not self.tree.exists(node):
                    continue
                if self.tree.item(node, "open") or node == self._save_node:
                    self._sync_folders(node)
                    self._load_tracks(node)
            # Save folder created by the first rip? Show it.
            target = self.path_var.get()
            if (self._save_node is None or _norm(self._save_node) != _norm(target)) and os.path.isdir(target):
                self.reveal(target)
        finally:
            if self.winfo_exists():
                self.after(_POLL_MS, self._poll)

    def refresh(self, force=False):
        """Re-reads the save folder now (kept for callers of the old two-pane API)."""
        if self._save_node:
            if force:
                self._tracks_sig.pop(self._save_node, None)
            self._load_tracks(self._save_node)

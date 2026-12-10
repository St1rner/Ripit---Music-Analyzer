import os
import queue
import subprocess
import threading
import tkinter as tk
from tkinter import filedialog, ttk

import sv_ttk

from config import THEMES, THEME_CHOICES, DEFAULT_MUSIC_DIR
from core.audio import get_ytdlp_path, no_window_kwargs, IS_MAC, IS_WINDOWS, IS_LINUX
from core.pipeline import process_pipeline, rip_single_track
from explorer import LibraryExplorer, TextProgressBar
import icon
from version import __version__

# Ripit's look is Sun Valley (sv_ttk): the Windows 11 style, in dark and light.
# The one custom touch is the green Rip Audio button.
RIP_GREEN = "#15803D"
RIP_GREEN_HOVER = "#178A42"
RIP_GREEN_PRESSED = "#126B33"

# Platform fonts for the parts Ripit draws itself (the log, the progress bar).
if IS_WINDOWS:
    UI_FONT, UI_FONT_HEAVY, MONO_FONT = "Segoe UI", "Segoe UI Black", "Consolas"
elif IS_MAC:
    UI_FONT, UI_FONT_HEAVY, MONO_FONT = "Helvetica Neue", "Helvetica Neue", "Menlo"
else:
    UI_FONT, UI_FONT_HEAVY, MONO_FONT = "DejaVu Sans", "DejaVu Sans", "DejaVu Sans Mono"


# ---------- platform helpers ----------
def _enable_windows_dpi_awareness():
    """Sharp text on scaled Windows displays (125%, 150% ...). Must run before Tk starts."""
    if IS_WINDOWS:
        try:
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass


def _set_dark_title_bar(window, dark):
    """Windows 10/11: match the title bar to the theme (otherwise it stays white)."""
    if not IS_WINDOWS:
        return
    try:
        import ctypes
        window.update_idletasks()
        hwnd = ctypes.windll.user32.GetParent(window.winfo_id())
        value = ctypes.c_int(1 if dark else 0)
        for attr in (20, 19):   # DWMWA_USE_IMMERSIVE_DARK_MODE (new id, then old id)
            if ctypes.windll.dwmapi.DwmSetWindowAttribute(
                    hwnd, attr, ctypes.byref(value), ctypes.sizeof(value)) == 0:
                break
    except Exception:
        pass


def _apply_linux_scaling(root):
    """Scale the UI on high-resolution Linux screens.

    Windows and macOS report screen scaling to Tk automatically; Linux usually
    doesn't, so on a 4K laptop the window would render tiny. Uses RIPIT_SCALE if
    set (e.g. RIPIT_SCALE=2), otherwise GDK_SCALE / QT_SCALE_FACTOR or the DPI.
    """
    if not IS_LINUX:
        return
    scale = None
    for var in ("RIPIT_SCALE", "GDK_SCALE", "QT_SCALE_FACTOR"):
        try:
            value = float(os.environ.get(var, ""))
            if 0.5 <= value <= 4:
                scale = value
                break
        except ValueError:
            continue
    if scale is None:
        try:
            dpi = root.winfo_fpixels("1i")
            scale = round(dpi / 96 * 4) / 4 if dpi > 120 else 1.0
        except tk.TclError:
            scale = 1.0
    if scale != 1.0:
        root.tk.call("tk", "scaling", scale * 96 / 72)


class _redraw_paused:
    """Freezes painting of a window while it's restyled, then shows the result in
    one go (no half-drawn widgets). Windows only; elsewhere it just runs the block."""

    def __init__(self, window):
        self.window = window
        self.hwnd = None

    def __enter__(self):
        if IS_WINDOWS:
            try:
                import ctypes
                self.window.update_idletasks()
                self.hwnd = ctypes.windll.user32.GetParent(self.window.winfo_id())
                ctypes.windll.user32.SendMessageW(self.hwnd, 0x000B, 0, 0)  # WM_SETREDRAW off
            except Exception:
                self.hwnd = None
        return self

    def __exit__(self, *exc):
        if self.hwnd:
            try:
                import ctypes
                self.window.update_idletasks()
                user32 = ctypes.windll.user32
                user32.SendMessageW(self.hwnd, 0x000B, 1, 0)             # WM_SETREDRAW on
                user32.RedrawWindow(self.hwnd, None, None, 0x4 | 0x400 | 0x1 | 0x80 | 0x100)
            except Exception:
                pass
        return False


def _mix(a, b, t):
    """Blend two #RRGGBB colours (t=0 -> a, t=1 -> b)."""
    pa = [int(a[i:i + 2], 16) for i in (1, 3, 5)]
    pb = [int(b[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(x + (y - x) * t):02x}" for x, y in zip(pa, pb))


def _photo(pil_image):
    """A Pillow image as a Tk image (Tk reads PNG natively, no extra bridge needed)."""
    import base64
    import io
    buf = io.BytesIO()
    pil_image.save(buf, format="PNG")
    return tk.PhotoImage(data=base64.b64encode(buf.getvalue()).decode("ascii"))


def _button_sprite(fill, ring=None, size=20, radius=4):
    """A Sun Valley-shaped button background (20 px, rounded 4 px) in any colour."""
    from PIL import Image, ImageDraw
    k = 4
    big = Image.new("RGBA", (size * k, size * k), (0, 0, 0, 0))
    d = ImageDraw.Draw(big)
    d.rounded_rectangle((0, 0, size * k - 1, size * k - 1), radius=radius * k, fill=fill)
    if ring:   # keyboard-focus ring, like Sun Valley's
        d.rounded_rectangle((k, k, size * k - 1 - k, size * k - 1 - k), radius=(radius - 1) * k,
                            outline=ring, width=k)
    return _photo(big.resize((size, size), Image.LANCZOS))


class PlaceholderEntry(ttk.Entry):
    """ttk.Entry that shows grey hint text while empty. Use get_value() to read it."""

    def __init__(self, master, placeholder, **kw):
        super().__init__(master, **kw)
        self.placeholder = placeholder
        self._showing = False
        self.bind("<FocusIn>", self._hide)
        self.bind("<FocusOut>", self._show)
        self._show()

    def _show(self, _event=None):
        if not self.get():
            self._showing = True
            self.configure(style="Placeholder.TEntry")
            self.insert(0, self.placeholder)

    def _hide(self, _event=None):
        if self._showing:
            self.delete(0, "end")
            self.configure(style="TEntry")
            self._showing = False

    def get_value(self):
        return "" if self._showing else self.get()


class ScrollableFrame(ttk.Frame):
    """A frame with a vertical scrollbar (for the review list)."""

    def __init__(self, master, bg):
        super().__init__(master)
        self.canvas = tk.Canvas(self, highlightthickness=0, bd=0, background=bg)
        self.scrollbar = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.inner = ttk.Frame(self.canvas)
        self.inner.bind("<Configure>",
                        lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self._win = self.canvas.create_window((0, 0), window=self.inner, anchor="nw")
        self.canvas.bind("<Configure>", lambda e: self.canvas.itemconfigure(self._win, width=e.width))
        self.canvas.configure(yscrollcommand=self.scrollbar.set)
        self.scrollbar.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)


class RipitApp(tk.Tk):
    """Ripit's window, styled with Sun Valley (sv_ttk)."""

    def __init__(self):
        _enable_windows_dpi_awareness()
        super().__init__()
        self.title("ripit")
        _apply_linux_scaling(self)
        # Screen scale in standard steps (1.0, 1.25, 1.5 ...), from the display's DPI
        self.scale = max(1.0, round(self.winfo_fpixels("1i") / 96.0 * 4) / 4)
        S = self.px
        self.geometry(f"{S(700)}x{S(760)}")
        self.minsize(S(700), S(620))
        self._set_window_icon(self)

        self.is_downloading = False
        self.cancel_requested = False
        self._log_lines = []
        self.log_visible = False
        self._theme_key = None
        self._rip_sprites = {}
        self._ui_queue = queue.Queue()
        self._poll_ui_queue()

        # Start in whichever mode the computer itself uses
        self.theme_var = tk.StringVar(
            value="Light Mode" if self._system_prefers_light() else "Dark Mode")
        sv_ttk.set_theme(self._resolve_theme()["mode"])
        self._make_styles()

        # Everything sits on one themed frame (Sun Valley colours the ttk widgets)
        self.root_frame = ttk.Frame(self, padding=(S(20), S(18), S(20), S(16)))
        self.root_frame.pack(fill="both", expand=True)
        rf = self.root_frame

        # --- Header: logo + RIPIT on the left, theme on the right ---
        self.header_frame = ttk.Frame(rf)
        self.header_frame.pack(fill="x", pady=(0, S(10)))
        self._logos = {}
        try:
            light_logo, dark_logo = icon.header_images(240)
            w, h = S(60), S(30)
            self._logos = {"light": _photo(light_logo.resize((w, h))),
                           "dark": _photo(dark_logo.resize((w, h)))}
            self.logo_label = ttk.Label(self.header_frame, image=self._logos["dark"])
            self.logo_label.pack(side="left", padx=(0, S(10)))
        except Exception:
            pass  # the logo is decoration: never let it stop the app
        self.header = ttk.Label(self.header_frame, text="RIPIT", style="Title.TLabel")
        self.header.pack(side="left")

        self.theme_menu = ttk.Combobox(self.header_frame, textvariable=self.theme_var,
                                       values=THEME_CHOICES, state="readonly", width=12)
        self.theme_menu.pack(side="right")
        self.theme_menu.bind("<<ComboboxSelected>>",
                             lambda e: (self.theme_menu.selection_clear(),
                                        self.apply_theme(self.theme_var.get())))
        self.theme_label = ttk.Label(self.header_frame, text="Theme:")
        self.theme_label.pack(side="right", padx=(0, S(8)))

        # --- Link box (the hint is placeholder text inside it) ---
        self.url_entry = PlaceholderEntry(
            rf, "Paste a YouTube, SoundCloud, Beatport, Apple Music or Spotify link")
        self.url_entry.pack(fill="x", pady=(0, S(8)))

        # --- Save folder ---
        self.dir_frame = ttk.Frame(rf)
        self.dir_frame.pack(fill="x", pady=(0, S(8)))
        self.dir_path = tk.StringVar(value=DEFAULT_MUSIC_DIR)
        self.browse_btn = ttk.Button(self.dir_frame, text="Browse", width=10,
                                     command=self.browse_folder)
        self.browse_btn.pack(side="right", padx=(S(8), 0))
        self.dir_entry = ttk.Entry(self.dir_frame, textvariable=self.dir_path)
        self.dir_entry.pack(side="left", fill="x", expand=True)

        # --- Action row: Options toggle left, Rip / Cancel right ---
        self.action_frame = ttk.Frame(rf)
        self.action_frame.pack(fill="x", pady=(S(2), S(10)))
        self.options_open = False
        self.options_var = tk.BooleanVar(value=False)
        self.options_btn = ttk.Checkbutton(self.action_frame, text="Options  ▸",
                                           style="Toggle.TButton", variable=self.options_var,
                                           command=self.toggle_options, width=16)
        self.options_btn.pack(side="left")
        self.cancel_btn = ttk.Button(self.action_frame, text="Cancel", width=10,
                                     command=self.cancel_pipeline, state="disabled")
        self.cancel_btn.pack(side="right")
        self.start_btn = ttk.Button(self.action_frame, text="Rip Audio", style="Rip.TButton",
                                    width=16, command=self.start_pipeline)
        self.start_btn.pack(side="right", padx=(0, S(8)))

        # --- Options drawer (closed by default) ---
        self.options_frame = ttk.Frame(rf, style="Card.TFrame", padding=S(12))
        self.extended_var = tk.BooleanVar(value=False)
        self.export_art_var = tk.BooleanVar(value=False)
        self.normalize_var = tk.BooleanVar(value=False)
        for var in (self.extended_var, self.export_art_var, self.normalize_var):
            var.trace_add("write", lambda *a: self._update_options_label())
        self.extended_checkbox = ttk.Checkbutton(self.options_frame, text="Prefer extended / club mixes",
                                                 variable=self.extended_var)
        self.export_art_checkbox = ttk.Checkbutton(self.options_frame, text="Save album art (.jpg)",
                                                   variable=self.export_art_var)
        self.normalize_checkbox = ttk.Checkbutton(self.options_frame, text="Normalize loudness (peak -1 dB)",
                                                  variable=self.normalize_var)
        self.update_btn = ttk.Button(self.options_frame, text="Update download engine",
                                     command=self.update_engine)
        self.version_label = ttk.Label(self.options_frame, text=f"Ripit {__version__}",
                                       style="Muted.TLabel")
        self.options_frame.columnconfigure((0, 1), weight=1)
        self.extended_checkbox.grid(row=0, column=0, sticky="w", padx=S(4), pady=(0, S(8)))
        self.export_art_checkbox.grid(row=0, column=1, sticky="w", padx=S(4), pady=(0, S(8)))
        self.normalize_checkbox.grid(row=1, column=0, sticky="w", padx=S(4))
        self.update_btn.grid(row=1, column=1, sticky="w", padx=S(4))
        self.version_label.grid(row=1, column=1, sticky="e", padx=S(4))

        # --- Bottom bar: progress with the live log message inside it ---
        # Clicking it flips the library area to the full log (and back).
        self.bottom_frame = ttk.Frame(rf)
        self.bottom_frame.pack(side="bottom", fill="x", pady=(S(8), 0))
        self.progress_bar = TextProgressBar(self.bottom_frame, UI_FONT, on_click=self.toggle_log)
        self.progress_bar.pack(side="left", fill="x", expand=True)

        # --- Library explorer (fills the rest) ---
        self.explorer = LibraryExplorer(rf, self.dir_path, UI_FONT, UI_FONT_HEAVY)
        self.explorer.pack(fill="both", expand=True)

        # --- Full log, shown in place of the library when the bar is clicked ---
        self.log_panel = ttk.Frame(rf)
        log_head = ttk.Frame(self.log_panel)
        log_head.pack(fill="x", pady=(0, S(6)))
        ttk.Label(log_head, text="Log", font="SunValleyBodyStrongFont").pack(side="left")
        ttk.Label(log_head, text="Click the progress bar to go back to your library",
                  style="Muted.TLabel").pack(side="left", padx=(S(12), 0))
        log_box_frame = ttk.Frame(self.log_panel, style="Card.TFrame", padding=S(6))
        log_box_frame.pack(fill="both", expand=True)
        log_scroll = ttk.Scrollbar(log_box_frame, orient="vertical")
        log_scroll.pack(side="right", fill="y")
        self.log_box = tk.Text(log_box_frame, font=(MONO_FONT, 10), wrap="word", bd=0,
                               highlightthickness=0, padx=S(6), pady=S(4),
                               yscrollcommand=log_scroll.set)
        log_scroll.configure(command=self.log_box.yview)
        self.log_box.pack(side="left", fill="both", expand=True)
        self.log_box.insert("end", "Nothing logged yet.\n")
        self.log_box.configure(state="disabled")

        self.apply_theme(self.theme_var.get(), force=True)

    def px(self, value):
        """Pixels scaled to the screen (so spacing grows on 125%/150% displays)."""
        return round(value * self.scale)

    # ---------- styles ----------
    def _make_styles(self):
        """Ripit's few additions on top of Sun Valley, created for both flavours."""
        style = ttk.Style(self)
        current = self._resolve_theme()["mode"]
        for mode in ("dark", "light"):
            sv_ttk.set_theme(mode)
            disabled = "#2D4536" if mode == "dark" else "#A9CDB5"
            sprites = {
                "rest": _button_sprite(RIP_GREEN),
                "hover": _button_sprite(RIP_GREEN_HOVER),
                "pressed": _button_sprite(RIP_GREEN_PRESSED),
                "focus": _button_sprite(RIP_GREEN, ring="#FFFFFF"),
                "focus_hover": _button_sprite(RIP_GREEN_HOVER, ring="#FFFFFF"),
                "disabled": _button_sprite(disabled),
            }
            self._rip_sprites[mode] = sprites   # keep references (Tk forgets otherwise)
            style.element_create("RipButton.button", "image", sprites["rest"],
                                 ("disabled", sprites["disabled"]),
                                 ("pressed", sprites["pressed"]),
                                 ("active", "focus", sprites["focus_hover"]),
                                 ("active", sprites["hover"]),
                                 ("focus", sprites["focus"]),
                                 border=4, sticky="nsew")
            style.layout("Rip.TButton", [("RipButton.button", {"sticky": "nsew", "children": [
                ("RipButton.padding", {"sticky": "nsew", "children": [
                    ("RipButton.label", {"side": "left", "expand": 1})]})]})])
            style.configure("Rip.TButton", padding=(8, 4, 8, 5), anchor="center",
                            foreground="#FFFFFF", font="SunValleyBodyStrongFont")
            style.map("Rip.TButton", foreground=[("disabled", "#8FB79D" if mode == "dark" else "#F2F7F3"),
                                                 ("pressed", "#DDEFE3")])
        sv_ttk.set_theme(current)

    def _paint_styles(self, theme):
        """Per-theme colours for Ripit's own label styles."""
        style = ttk.Style(self)
        style.configure("Title.TLabel", font=(UI_FONT_HEAVY, 20, "bold"),
                        foreground=theme["text_bright"])
        style.configure("Muted.TLabel", foreground=theme["text_muted"])
        style.configure("Placeholder.TEntry", foreground=theme["text_muted"])

    # ---------- window bits ----------
    def _set_window_icon(self, window):
        """Ripit's saw icon on a window's title bar and taskbar entry."""
        try:
            if IS_WINDOWS:
                from core.audio import get_resource_path
                ico = get_resource_path(os.path.join("assets", "ripit.ico"))
                if os.path.exists(ico):
                    window.iconbitmap(ico)
                    return
            if not hasattr(self, "_icon_photo"):
                self._icon_photo = _photo(icon.app_icon(256))
            window.iconphoto(window is self, self._icon_photo)
        except Exception:
            pass  # an icon is never worth crashing over

    def _system_prefers_light(self):
        """True when the computer is set to light mode (Windows, macOS, most Linux desktops)."""
        try:
            import darkdetect
            return (darkdetect.theme() or "Dark").lower() == "light"
        except Exception:
            return False

    def _resolve_theme(self, choice=None):
        """Turns the menu choice into a colour palette."""
        choice = choice or self.theme_var.get()
        if choice == "System":
            choice = "Light Mode" if self._system_prefers_light() else "Dark Mode"
        return THEMES.get(choice) or THEMES["Dark Mode"]

    def apply_theme(self, theme_name, force=False):
        """Switches Sun Valley between dark and light, plus Ripit's own colours."""
        theme = self._resolve_theme(theme_name)
        if theme["bg_canvas"] == self._theme_key and not force:
            return
        self._theme_key = theme["bg_canvas"]
        with _redraw_paused(self):
            sv_ttk.set_theme(theme["mode"])
            self._paint_styles(theme)
            if self._logos:
                self.logo_label.configure(image=self._logos[theme["mode"]])
            self.progress_bar.set_colors(theme["bg_canvas"], theme["bg_surface"], theme["accent"],
                                         theme["text_bright"], theme["text_muted"])
            self.explorer.set_theme(theme)
            self.log_box.configure(background=theme["bg_surface"], foreground=theme["text_bright"],
                                   insertbackground=theme["text_bright"],
                                   selectbackground=_mix(theme["bg_surface"], theme["accent"], 0.35))
            self.configure(background=theme["bg_canvas"])
        _set_dark_title_bar(self, theme["mode"] == "dark")

    change_theme = apply_theme

    # ---------- background-thread plumbing ----------
    def _poll_ui_queue(self):
        """Processes queued UI actions dispatched from background threads."""
        while not self._ui_queue.empty():
            try:
                fn = self._ui_queue.get_nowait()
                fn()
            except queue.Empty:
                break
            except Exception:
                pass
        try:
            if self.winfo_exists():
                self.after(50, self._poll_ui_queue)
        except Exception:
            pass

    def _dispatch_to_main(self, func):
        """Safely dispatches a function to the main GUI thread via thread-safe queue."""
        self._ui_queue.put(func)

    def log(self, text):
        """Records a log line: shown inside the progress bar and in the full log."""
        def append():
            box = self.log_box
            box.configure(state="normal")
            if not self._log_lines:
                box.delete("1.0", "end")   # clear the "Nothing logged yet" note
            self._log_lines.append(text)
            box.insert("end", text + "\n")
            box.see("end")
            box.configure(state="disabled")
            self.progress_bar.set_text(text)
        self._dispatch_to_main(append)

    def set_status(self, text):
        """Thread-safe update of the message shown inside the progress bar."""
        self._dispatch_to_main(lambda: self.progress_bar.set_text(text))

    # ---------- options / log toggles ----------
    def toggle_options(self):
        """Opens or closes the Options drawer under the action row."""
        self.options_open = bool(self.options_var.get())
        if self.options_open:
            self.options_frame.pack(fill="x", pady=(0, self.px(10)), after=self.action_frame)
        else:
            self.options_frame.pack_forget()
        self._update_options_label()

    def _update_options_label(self):
        """'Options ▸', or 'Options · 2 on' so switched-on extras are never hidden."""
        on = sum(v.get() for v in (self.extended_var, self.export_art_var, self.normalize_var))
        arrow = "▾" if self.options_open else "▸"
        text = f"Options · {on} on  {arrow}" if on else f"Options  {arrow}"
        self.options_btn.configure(text=text)

    def toggle_log(self):
        """Swaps the library for the full log (and back) in the same spot."""
        if self.log_visible:
            self.log_panel.pack_forget()
            self.explorer.pack(fill="both", expand=True)
        else:
            self.explorer.pack_forget()
            self.log_panel.pack(fill="both", expand=True)
            self.log_box.see("end")
        self.log_visible = not self.log_visible

    def set_progress_safe(self, val):
        """Thread-safe update to progress bar."""
        self._dispatch_to_main(lambda: self.progress_bar.set(val))

    def browse_folder(self):
        """Prompts directory dialog to choose destination folder."""
        folder = filedialog.askdirectory()
        if folder:
            self.dir_path.set(folder)

    def cancel_pipeline(self):
        """Requests cancellation of ongoing downloads."""
        self.cancel_requested = True
        self.cancel_btn.configure(state="disabled")
        self.log("[!] Download cancelled by user.")

    def update_engine(self):
        """Spawns a background daemon thread that executes yt-dlp -U."""
        def run_update():
            self.set_status("Updating engine...")
            self.log("[*] Checking for yt-dlp engine updates...")
            try:
                bin_path = get_ytdlp_path()
                if not bin_path:
                    raise FileNotFoundError("yt-dlp binary could not be found.")

                cmd = [bin_path, "-U"]
                extra_kwargs = no_window_kwargs()

                proc = subprocess.run(
                    cmd,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                    timeout=90,
                    **extra_kwargs
                )
                output = ((proc.stdout or "") + " " + (proc.stderr or "")).strip()

                if proc.returncode == 0:
                    if "up to date" in output.lower():
                        msg = "Engine already up to date."
                    else:
                        msg = "Engine updated to latest version"
                    self.set_status(msg)
                    self.log(f"[✓] {msg}")
                else:
                    self.set_status("Update failed. Check internet connection.")
                    self.log(f"[!] Update failed: {output}")
            except Exception as e:
                self.set_status("Update failed. Check internet connection.")
                self.log(f"[!] Update failed: {e}")

        t = threading.Thread(target=run_update, daemon=True)
        t.start()

    def confirm_fallback_dialog(self, title, expected_dur, candidate_title, candidate_dur):
        """Thread-safe user confirmation dialog for duration mismatch fallback."""
        result = [False]
        event = threading.Event()

        def ask():
            from tkinter import messagebox
            msg = (
                f"No exact duration match found for '{title}' (Expected ~{expected_dur}s). "
                f"Closest candidate is '{candidate_title}' ({candidate_dur}s). Download anyway?"
            )
            ans = messagebox.askyesno(
                "Duration Mismatch Confirmation",
                msg,
                parent=self
            )
            result[0] = bool(ans)
            event.set()

        self.after(0, ask)
        event.wait()
        return result[0]

    def start_pipeline(self):
        """Validates inputs and starts processing thread."""
        url = self.url_entry.get_value().strip()
        if not url:
            self.log("[!] Please enter a valid URL.")
            return

        if self.is_downloading:
            return

        out_dir = self.dir_path.get()
        prioritize_extended = self.extended_var.get()
        export_art = self.export_art_var.get()
        normalize = self.normalize_var.get()

        self.is_downloading = True
        self.cancel_requested = False
        self.start_btn.configure(state="disabled")
        self.cancel_btn.configure(state="normal")
        self.progress_bar.set(0)
        self.set_status("Resolving streams and downloading...")

        def worker():
            try:
                res = process_pipeline(
                    url=url,
                    out_dir=out_dir,
                    prioritize_extended=prioritize_extended,
                    export_art=export_art,
                    normalize=normalize,
                    log_callback=self.log,
                    progress_callback=self.set_progress_safe,
                    cancel_check=lambda: self.cancel_requested,
                    confirm_callback=None
                )
                if self.cancel_requested:
                    self.set_status("Cancelled by user.")
                elif isinstance(res, dict):
                    summary = res.get('summary', 'Finished!')
                    self.set_status(summary)
                    queue = res.get('review_queue', [])
                    if queue:
                        self._dispatch_to_main(lambda: self.open_review_modal(queue, res))
            except Exception as e:
                if not self.cancel_requested:
                    self.log(f"[X] Pipeline error: {str(e)}")
                    self.set_status(f"Error: {str(e)}")
            finally:
                self.is_downloading = False
                self._dispatch_to_main(lambda: self.start_btn.configure(state="normal"))
                self._dispatch_to_main(lambda: self.cancel_btn.configure(state="disabled"))

        thread = threading.Thread(target=worker, daemon=True)
        thread.start()

    def open_review_modal(self, review_queue, stats=None):
        """Displays an end-of-batch review window for tracks with duration mismatches."""
        if not review_queue:
            return
        S = self.px
        theme = self._resolve_theme()

        modal = tk.Toplevel(self)
        modal.title("Review Duration Mismatches")
        modal.configure(background=theme["bg_canvas"])
        self._set_window_icon(modal)
        modal_w, modal_h = S(720), S(520)
        self.update_idletasks()
        pos_x = self.winfo_x() + max(0, (self.winfo_width() - modal_w) // 2)
        pos_y = self.winfo_y() + max(0, (self.winfo_height() - modal_h) // 2)
        modal.geometry(f"{modal_w}x{modal_h}+{pos_x}+{pos_y}")
        modal.transient(self)
        _set_dark_title_bar(modal, theme["mode"] == "dark")

        body = ttk.Frame(modal, padding=(S(20), S(16)))
        body.pack(fill="both", expand=True)

        count = len(review_queue)
        ttk.Label(body, text=f"Review Duration Mismatches ({count} Track{'s' if count != 1 else ''})",
                  font="SunValleySubtitleFont").pack(anchor="w")
        ttk.Label(body, text="These tracks didn't match the expected length (within 8 seconds). "
                             "Pick the ones to download anyway:",
                  style="Muted.TLabel", wraplength=S(660)).pack(anchor="w", pady=(S(2), S(10)))

        # Buttons first (packed at the bottom) so they're always visible
        btn_frame = ttk.Frame(body)
        btn_frame.pack(side="bottom", fill="x", pady=(S(12), 0))

        scroller = ScrollableFrame(body, bg=theme["bg_canvas"])
        scroller.pack(fill="both", expand=True)

        item_vars = []
        for item in review_queue:
            track = item.get('track_info', {})
            cand = item.get('best_candidate', {})
            expected = item.get('expected_duration', 0)
            found = cand.get('duration', 0)
            diff = found - expected
            diff_sign = f"+{diff}s" if diff > 0 else f"{diff}s"
            target_artist = track.get('artist') or ""
            target_title = track.get('title') or "Unknown Track"
            target_str = f"{target_artist} - {target_title}" if target_artist else target_title
            cand_title = cand.get('title') or "Unknown Candidate"
            exp_str = f"{expected // 60}m {expected % 60:02d}s"
            found_str = f"{found // 60}m {found % 60:02d}s"

            card = ttk.Frame(scroller.inner, style="Card.TFrame", padding=(S(10), S(6)))
            card.pack(fill="x", pady=S(3), padx=(0, S(6)))
            chk_var = tk.BooleanVar(value=True)
            item_vars.append((chk_var, item))
            ttk.Checkbutton(card, variable=chk_var).pack(side="left", padx=(0, S(6)))
            txt = ttk.Frame(card)
            txt.pack(side="left", fill="x", expand=True)
            ttk.Label(txt, text=f"Target: {target_str} (expected ~{exp_str})",
                      font="SunValleyBodyStrongFont").pack(anchor="w")
            ttk.Label(txt, text=f"Match:  {cand_title} (found ~{found_str}, {diff_sign})",
                      style="Muted.TLabel").pack(anchor="w")

        def close():
            modal.grab_release()
            modal.destroy()

        def dismiss_and_run(items_to_dl):
            close()
            if items_to_dl:
                self.download_reviewed_batch(items_to_dl)

        def on_download_selected():
            selected = [item for chk_var, item in item_vars if chk_var.get()]
            if selected:
                dismiss_and_run(selected)
            else:
                close()
                self.log("[-] No candidates selected from review queue.")
                self.set_status("Finished! No review candidates selected.")

        def on_download_all():
            dismiss_and_run([item for _, item in item_vars])

        def on_skip_all():
            close()
            self.log(f"[-] Skipped all {count} review queue candidate(s).")
            self.set_status("Finished! Skipped review queue items.")

        modal.protocol("WM_DELETE_WINDOW", on_skip_all)
        ttk.Button(btn_frame, text="Download Selected", style="Rip.TButton",
                   command=on_download_selected).pack(side="left", padx=(0, S(8)))
        ttk.Button(btn_frame, text="Download All", command=on_download_all).pack(side="left")
        ttk.Button(btn_frame, text="Skip All / Dismiss", command=on_skip_all).pack(side="right")
        modal.grab_set()

    def download_reviewed_batch(self, items):
        """Downloads approved candidates from the review queue directly without re-searching."""
        if not items:
            return

        out_dir = self.dir_path.get()
        prioritize_extended = self.extended_var.get()
        export_art = self.export_art_var.get()
        normalize = self.normalize_var.get()

        self.is_downloading = True
        self.cancel_requested = False
        self.start_btn.configure(state="disabled")
        self.cancel_btn.configure(state="normal")
        self.progress_bar.set(0)

        def worker():
            total = len(items)
            self.set_status(f"Downloading {total} reviewed track(s)...")
            self.log(f"\n[*] Starting download of {total} approved candidate(s)...")
            downloaded = 0
            try:
                for idx, item in enumerate(items, start=1):
                    if self.cancel_requested:
                        break
                    cand = item.get('best_candidate', {})
                    track = item.get('track_info', {})
                    cand_url = cand.get('url')
                    if not cand_url:
                        self.log(f"[!] Missing URL for candidate: {cand.get('title')}")
                        continue

                    cand_title = cand.get('title') or "Candidate"
                    target_artist = track.get('artist') or ""
                    target_title = track.get('title') or ""
                    display_name = f"{target_artist} - {target_title}" if target_artist and target_title else cand_title

                    self.log(f"[*] [{idx}/{total}] Downloading approved: {display_name}")
                    self.set_status(f"Downloading [{idx}/{total}]: {display_name}")

                    success = rip_single_track(
                        target_query=cand_url,
                        out_dir=out_dir,
                        forced_title=track.get('title'),
                        forced_artist=track.get('artist'),
                        forced_image=track.get('image'),
                        forced_bpm=track.get('bpm'),
                        forced_key=track.get('key'),
                        forced_genre=track.get('genre'),
                        forced_artwork_url=track.get('forced_artwork_url') or track.get('image'),
                        target_duration=None,
                        source=track.get('source', 'ripit'),
                        is_search=False,
                        prioritize_extended=prioritize_extended,
                        export_art=export_art,
                        normalize=track.get('normalize', normalize),
                        log_callback=self.log,
                        cancel_check=lambda: self.cancel_requested,
                        confirm_callback=None
                    )
                    if success:
                        downloaded += 1
                    self.set_progress_safe(idx / total)

                if self.cancel_requested:
                    self.log("[!] Reviewed batch download cancelled by user.")
                    self.set_status("Cancelled by user.")
                else:
                    msg = f"Finished reviewed tracks! {downloaded}/{total} downloaded."
                    self.log(f"[✓] {msg}\n[✓] All jobs complete! Drag files into rekordbox.\n")
                    self.set_status(msg)
            except Exception as e:
                if not self.cancel_requested:
                    self.log(f"[X] Review download error: {str(e)}")
                    self.set_status(f"Error: {str(e)}")
            finally:
                self.is_downloading = False
                self._dispatch_to_main(lambda: self.start_btn.configure(state="normal"))
                self._dispatch_to_main(lambda: self.cancel_btn.configure(state="disabled"))

        thread = threading.Thread(target=worker, daemon=True)
        thread.start()


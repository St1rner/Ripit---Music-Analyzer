import os
import queue
import shutil
import subprocess
import threading
import tkinter as tk
from tkinter import filedialog
import customtkinter as ctk
from config import THEMES, THEME_CHOICES, DEFAULT_MUSIC_DIR
from core.audio import get_ytdlp_path, no_window_kwargs, IS_MAC, IS_WINDOWS, IS_LINUX
from core.pipeline import process_pipeline, rip_single_track
from explorer import LibraryExplorer, TextProgressBar
import icon
from version import __version__

RIP_GREEN = "#15803D"        # Rip Audio button
RIP_GREEN_HOVER = "#166534"

# Platform fonts: Segoe UI / Consolas exist only on Windows; macOS uses its system fonts.
if IS_WINDOWS:
    UI_FONT, UI_FONT_HEAVY, MONO_FONT = "Segoe UI", "Segoe UI Black", "Consolas"
elif IS_MAC:
    UI_FONT, UI_FONT_HEAVY, MONO_FONT = "Helvetica Neue", "Helvetica Neue", "Menlo"
else:
    UI_FONT, UI_FONT_HEAVY, MONO_FONT = "DejaVu Sans", "DejaVu Sans", "DejaVu Sans Mono"


class _redraw_paused:
    """Freezes painting of a window while it's recoloured, then shows the
    result in one go (no half-drawn widgets or vanishing text). Windows only;
    elsewhere it simply runs the block."""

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
                self.window.update_idletasks()   # do all the drawing while hidden
                user32 = ctypes.windll.user32
                user32.SendMessageW(self.hwnd, 0x000B, 1, 0)             # WM_SETREDRAW on
                # RDW_ERASE | RDW_FRAME | RDW_INVALIDATE | RDW_ALLCHILDREN | RDW_UPDATENOW
                user32.RedrawWindow(self.hwnd, None, None, 0x4 | 0x400 | 0x1 | 0x80 | 0x100)
            except Exception:
                pass
        return False


def _mix(a, b, t):
    """Blend two #RRGGBB colours (t=0 -> a, t=1 -> b)."""
    pa = [int(a[i:i + 2], 16) for i in (1, 3, 5)]
    pb = [int(b[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(x + (y - x) * t):02x}" for x, y in zip(pa, pb))


def _window_icon_photo():
    """The app icon as a Tk image (Tk reads PNG natively)."""
    import base64
    import io
    buf = io.BytesIO()
    icon.app_icon(256).save(buf, format="PNG")
    return tk.PhotoImage(data=base64.b64encode(buf.getvalue()).decode("ascii"))


def _apply_linux_scaling(root):
    """Scale the UI on high-resolution Linux screens.

    Windows and macOS report screen scaling to CustomTkinter automatically; Linux
    usually doesn't, so on a 4K laptop the window would render tiny. Uses the
    RIPIT_SCALE environment variable if set (e.g. RIPIT_SCALE=2), otherwise the
    desktop's scale setting (GDK_SCALE / QT_SCALE_FACTOR) or the screen DPI.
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
        ctk.set_widget_scaling(scale)
        ctk.set_window_scaling(scale)


class RipitApp(ctk.CTk):
    """CustomTkinter GUI application for ripit."""
    def __init__(self):
        super().__init__()

        # --- Appearance & Window Setup ---
        self.title("ripit")
        self._set_window_icon(self)
        ctk.set_appearance_mode("dark")
        _apply_linux_scaling(self)
        self.geometry("700x760")
        self.minsize(700, 620)

        self.is_downloading = False
        self.cancel_requested = False
        self._log_lines = []        # full log, shown in the Log window
        self.log_visible = False
        self._theme_key = None     # palette currently shown (skip needless redraws)
        self._ui_queue = queue.Queue()
        self._poll_ui_queue()

        # --- UI Layout ---
        # Header Frame: Title on left, Theme Dropdown and Update Engine on right
        self.header_frame = ctk.CTkFrame(self, fg_color="transparent")
        self.header_frame.pack(fill="x", padx=20, pady=(20, 5))

        # Logo: the evil saw blade (half), one image per theme, swapped by apply_theme
        try:
            light_logo, dark_logo = icon.header_images(240)
            self._logos = {
                "light": ctk.CTkImage(light_image=light_logo, dark_image=light_logo, size=(60, 30)),
                "dark": ctk.CTkImage(light_image=dark_logo, dark_image=dark_logo, size=(60, 30)),
            }
            self.logo_label = ctk.CTkLabel(self.header_frame, text="", image=self._logos["dark"])
            self.logo_label.pack(side="left", padx=(0, 10))
        except Exception:
            pass  # the logo is decoration: never let it stop the app

        self.header = ctk.CTkLabel(
            self.header_frame, 
            text="RIPIT", 
            font=(UI_FONT_HEAVY, 24, "bold")
        )
        self.header.pack(side="left")

        # Theme Dropdown Menu
        # Start in whichever mode the computer itself uses
        self.theme_var = tk.StringVar(
            value="Light Mode" if self._system_prefers_light() else "Dark Mode")
        self._system_mode = None
        self.theme_menu = ctk.CTkOptionMenu(
            self.header_frame,
            values=THEME_CHOICES,
            variable=self.theme_var,
            command=self.apply_theme,
            width=110,
            font=(UI_FONT, 12, "bold")
        )
        self.theme_menu.pack(side="right")

        self.theme_label = ctk.CTkLabel(
            self.header_frame,
            text="Theme:",
            font=(UI_FONT, 12)
        )
        self.theme_label.pack(side="right", padx=(0, 8))

        # Link box: the hint lives inside it as placeholder text
        self.url_entry = ctk.CTkEntry(
            self,
            height=34,
            placeholder_text="Paste a YouTube, SoundCloud, Beatport, Apple Music or Spotify link"
        )
        self.url_entry.pack(fill="x", padx=20, pady=(10, 6))

        # Save folder
        self.dir_frame = ctk.CTkFrame(self, fg_color="transparent")
        self.dir_frame.pack(fill="x", padx=20, pady=(0, 6))

        self.dir_path = tk.StringVar(value=DEFAULT_MUSIC_DIR)
        self.browse_btn = ctk.CTkButton(
            self.dir_frame,
            text="Browse",
            width=100,
            command=self.browse_folder,
            border_width=1
        )
        self.browse_btn.pack(side="right", padx=(10, 0))
        self.dir_entry = ctk.CTkEntry(self.dir_frame, textvariable=self.dir_path)
        self.dir_entry.pack(side="left", fill="x", expand=True)

        # Action row: Options drawer toggle on the left, Rip / Cancel on the right
        self.action_frame = ctk.CTkFrame(self, fg_color="transparent")
        self.action_frame.pack(fill="x", padx=20, pady=(6, 8))

        self.options_open = False
        self.options_btn = ctk.CTkButton(
            self.action_frame,
            text="Options  ▸",
            command=self.toggle_options,
            width=130,
            height=35,
            font=(UI_FONT, 13),
            border_width=1
        )
        self.options_btn.pack(side="left")

        self.cancel_btn = ctk.CTkButton(
            self.action_frame,
            text="Cancel",
            command=self.cancel_pipeline,
            font=(UI_FONT, 14, "bold"),
            height=35,
            width=110,
            state="disabled"
        )
        self.cancel_btn.pack(side="right")

        self.start_btn = ctk.CTkButton(
            self.action_frame,
            text="Rip Audio",
            command=self.start_pipeline,
            font=(UI_FONT, 14, "bold"),
            height=35,
            width=170
        )
        self.start_btn.pack(side="right", padx=(0, 10))

        # Options drawer (closed by default): the extras + engine update
        self.options_frame = ctk.CTkFrame(self, corner_radius=10)

        self.extended_var = tk.BooleanVar(value=False)
        self.export_art_var = tk.BooleanVar(value=False)
        self.normalize_var = tk.BooleanVar(value=False)
        for var in (self.extended_var, self.export_art_var, self.normalize_var):
            var.trace_add("write", lambda *a: self._update_options_label())

        self.extended_checkbox = ctk.CTkCheckBox(
            self.options_frame, text="Prefer extended / club mixes",
            variable=self.extended_var, font=(UI_FONT, 12))
        self.export_art_checkbox = ctk.CTkCheckBox(
            self.options_frame, text="Save album art (.jpg)",
            variable=self.export_art_var, font=(UI_FONT, 12))
        self.normalize_checkbox = ctk.CTkCheckBox(
            self.options_frame, text="Normalize loudness (peak -1 dB)",
            variable=self.normalize_var, font=(UI_FONT, 12))
        self.update_btn = ctk.CTkButton(
            self.options_frame, text="Update download engine",
            command=self.update_engine, height=28, font=(UI_FONT, 12), border_width=1)

        self.options_frame.grid_columnconfigure((0, 1), weight=1)
        self.extended_checkbox.grid(row=0, column=0, sticky="w", padx=14, pady=(12, 6))
        self.export_art_checkbox.grid(row=0, column=1, sticky="w", padx=14, pady=(12, 6))
        self.normalize_checkbox.grid(row=1, column=0, sticky="w", padx=14, pady=(6, 12))
        self.update_btn.grid(row=1, column=1, sticky="w", padx=14, pady=(6, 12))
        self.version_label = ctk.CTkLabel(self.options_frame, text=f"Ripit {__version__}",
                                          font=(UI_FONT, 11))
        self.version_label.grid(row=1, column=1, sticky="e", padx=14, pady=(6, 12))

        # Bottom bar: progress with the live log message inside it.
        # Clicking it flips the library area to the full log (and back).
        self.bottom_frame = ctk.CTkFrame(self, fg_color="transparent")
        self.bottom_frame.pack(side="bottom", fill="x", padx=20, pady=(4, 16))

        self.progress_bar = TextProgressBar(
            self.bottom_frame, UI_FONT, on_click=self.toggle_log
        )
        self.progress_bar.pack(side="left", fill="x", expand=True)

        # Library explorer (folder tree + tracks), fills the rest of the window
        self.explorer = LibraryExplorer(self, self.dir_path, UI_FONT, UI_FONT_HEAVY)
        self.explorer.pack(fill="both", expand=True, padx=20, pady=(2, 4))

        # Full log, shown in place of the library when the progress bar is clicked
        self.log_panel = ctk.CTkFrame(self, fg_color="transparent")
        log_head = ctk.CTkFrame(self.log_panel, fg_color="transparent")
        log_head.pack(fill="x", pady=(0, 6))
        self.log_title = ctk.CTkLabel(log_head, text="Log", font=(UI_FONT_HEAVY, 13, "bold"))
        self.log_title.pack(side="left")
        self.log_hint = ctk.CTkLabel(log_head, text="Click the progress bar to go back to your library",
                                     font=(UI_FONT, 12))
        self.log_hint.pack(side="left", padx=(12, 0))
        self.log_box = ctk.CTkTextbox(self.log_panel, font=(MONO_FONT, 12), wrap="word",
                                      corner_radius=10)
        self.log_box.pack(fill="both", expand=True)
        self.log_box.insert("end", "Nothing logged yet.\n")
        self.log_box.configure(state="disabled")

        # Apply initial theme, then keep following the system setting if chosen
        self.apply_theme(self.theme_var.get())

    def _set_window_icon(self, window):
        """Ripit's saw icon on a window's title bar and taskbar entry."""
        try:
            if IS_WINDOWS:
                # Windows wants an .ico; this also stops CustomTkinter from
                # swapping in its own default icon a moment after start-up.
                from core.audio import get_resource_path
                ico = get_resource_path(os.path.join("assets", "ripit.ico"))
                if os.path.exists(ico):
                    window.iconbitmap(ico)
                    return
            if not hasattr(self, "_icon_photo"):
                self._icon_photo = _window_icon_photo()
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
        """Turns the menu choice (System / Dark / Light) into a colour palette."""
        choice = choice or self.theme_var.get()
        if choice == "System":
            choice = "Light Mode" if self._system_prefers_light() else "Dark Mode"
        return THEMES.get(choice) or THEMES["Dark Mode"]

    def apply_theme(self, theme_name):
        """Applies dynamic color palette across all widgets."""
        theme = self._resolve_theme(theme_name)
        self._system_mode = theme.get("mode", "dark")
        if theme["bg_canvas"] == self._theme_key:
            return  # already showing this palette: nothing to redraw
        self._theme_key = theme["bg_canvas"]
        with _redraw_paused(self):
            self._paint_theme(theme)

    def _paint_theme(self, theme):
        """Recolours every widget (called with screen updates paused)."""
        if hasattr(self, "logo_label") and hasattr(self, "_logos"):
            self.logo_label.configure(image=self._logos[theme.get("mode", "dark")])

        bg_canvas = theme["bg_canvas"]
        bg_surface = theme["bg_surface"]
        accent = theme["accent"]
        hover = theme["hover"]
        text_main = theme["text_main"]
        text_bright = theme["text_bright"]
        text_muted = theme["text_muted"]

        self.configure(fg_color=bg_canvas)

        if hasattr(self, "header"):
            self.header.configure(text_color=accent)
        if hasattr(self, "theme_label"):
            self.theme_label.configure(text_color=text_main)

        if hasattr(self, "url_entry"):
            self.url_entry.configure(
                fg_color=bg_surface,
                border_color=text_muted,
                text_color=text_bright,
                placeholder_text_color=text_muted
            )

        if hasattr(self, "extended_checkbox"):
            self.extended_checkbox.configure(
                text_color=text_main,
                fg_color=accent,
                hover_color=hover,
                border_color=text_muted,
                checkmark_color=bg_canvas
            )
        if hasattr(self, "export_art_checkbox"):
            self.export_art_checkbox.configure(
                text_color=text_main,
                fg_color=accent,
                hover_color=hover,
                border_color=text_muted,
                checkmark_color=bg_canvas
            )
        if hasattr(self, "normalize_checkbox"):
            self.normalize_checkbox.configure(
                text_color=text_main,
                fg_color=accent,
                hover_color=hover,
                border_color=text_muted,
                checkmark_color=bg_canvas
            )
        if hasattr(self, "options_frame"):
            self.options_frame.configure(fg_color=bg_surface)
            self.version_label.configure(text_color=text_muted)
            self.options_btn.configure(
                fg_color=bg_canvas if not self.options_open else bg_surface,
                hover_color=_mix(bg_canvas, accent, 0.18),
                text_color=text_bright,
                border_color=text_muted
            )

        if hasattr(self, "dir_entry"):
            self.dir_entry.configure(
                fg_color=bg_surface,
                border_color=text_muted,
                text_color=text_bright
            )
        if hasattr(self, "browse_btn"):
            self.browse_btn.configure(
                fg_color=bg_surface,
                hover_color=hover,
                text_color=text_bright,
                border_color=text_muted
            )

        if hasattr(self, "progress_bar"):
            self.progress_bar.set_colors(bg_canvas, bg_surface, accent, text_bright, text_muted)

        if hasattr(self, "explorer"):
            self.explorer.set_theme(theme)

        if hasattr(self, "start_btn"):
            # Green in both modes; dark enough that white text stays readable
            self.start_btn.configure(
                fg_color=RIP_GREEN,
                hover_color=RIP_GREEN_HOVER,
                text_color="#FFFFFF",
                text_color_disabled="#A7D8B8"
            )

        if hasattr(self, "cancel_btn"):
            self.cancel_btn.configure(
                text_color_disabled=text_muted,
                fg_color=bg_surface,
                hover_color=hover,
                text_color=text_bright,
                border_width=1,
                border_color=text_muted
            )

        if hasattr(self, "update_btn"):
            self.update_btn.configure(
                fg_color=bg_canvas,        # sits inside the Options drawer (surface colour)
                hover_color=_mix(bg_canvas, accent, 0.25),
                text_color=text_bright,
                border_width=1,
                border_color=text_muted
            )

        if hasattr(self, "log_box"):
            self.log_box.configure(fg_color=bg_surface, text_color=text_bright,
                                   scrollbar_button_color=text_muted,
                                   scrollbar_button_hover_color=accent)
            self.log_title.configure(text_color=accent)
            self.log_hint.configure(text_color=text_muted)

        if hasattr(self, "theme_menu"):
            self.theme_menu.configure(
                fg_color=bg_surface,
                button_color=accent,
                button_hover_color=hover,
                dropdown_fg_color=bg_surface,
                dropdown_hover_color=hover,
                dropdown_text_color=text_bright,
                text_color=text_bright
            )

    # Alias for theme changing
    change_theme = apply_theme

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

    def toggle_options(self):
        """Opens or closes the Options drawer under the action row."""
        self.options_open = not self.options_open
        if self.options_open:
            self.options_frame.pack(fill="x", padx=20, pady=(0, 10), after=self.action_frame)
        else:
            self.options_frame.pack_forget()
        theme = self._resolve_theme()
        self.options_btn.configure(fg_color=theme["bg_surface"] if self.options_open else theme["bg_canvas"])
        self._update_options_label()

    def _update_options_label(self):
        """'Options ▸', or 'Options · 2 on' so switched-on extras are never hidden."""
        on = sum(v.get() for v in (self.extended_var, self.export_art_var, self.normalize_var))
        arrow = "▾" if self.options_open else "▸"
        text = f"Options · {on} on  {arrow}" if on else f"Options  {arrow}"
        self.options_btn.configure(text=text, width=150 if on else 130)

    def toggle_log(self):
        """Swaps the library for the full log (and back) in the same spot."""
        if self.log_visible:
            self.log_panel.pack_forget()
            self.explorer.pack(fill="both", expand=True, padx=20, pady=(2, 4))
        else:
            self.explorer.pack_forget()
            self.log_panel.pack(fill="both", expand=True, padx=20, pady=(2, 4))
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
        url = self.url_entry.get().strip()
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
        """Displays an end-of-batch review modal for tracks with duration mismatches."""
        if not review_queue:
            return

        modal = ctk.CTkToplevel(self)
        modal.title("Review Duration Mismatches")
        modal.after(250, lambda: self._set_window_icon(modal))
        modal_w = 720
        modal_h = 520

        # Center modal relative to main window
        modal.update_idletasks()
        parent_x = self.winfo_x()
        parent_y = self.winfo_y()
        parent_w = self.winfo_width()
        parent_h = self.winfo_height()
        pos_x = parent_x + max(0, (parent_w - modal_w) // 2)
        pos_y = parent_y + max(0, (parent_h - modal_h) // 2)
        modal.geometry(f"{modal_w}x{modal_h}+{pos_x}+{pos_y}")
        modal.transient(self)
        modal.grab_set()

        # Retrieve current theme palette
        theme = self._resolve_theme()

        bg_canvas = theme.get("bg_canvas", "#121212")
        bg_surface = theme.get("bg_surface", "#1e1e1e")
        accent = theme.get("accent", "#00bcd4")
        hover = theme.get("hover", "#0097a7")
        text_bright = theme.get("text_bright", "#ffffff")
        text_muted = theme.get("text_muted", "#aaaaaa")

        modal.configure(fg_color=bg_canvas)

        # Header
        count = len(review_queue)
        header_lbl = ctk.CTkLabel(
            modal,
            text=f"Review Duration Mismatches ({count} Track{'s' if count != 1 else ''})",
            font=(UI_FONT_HEAVY, 18, "bold"),
            text_color=accent
        )
        header_lbl.pack(padx=20, pady=(15, 4), anchor="w")

        info_lbl = ctk.CTkLabel(
            modal,
            text="The following tracks did not meet the +/- 8s duration threshold. Select the candidates you wish to download:",
            font=(UI_FONT, 12),
            text_color=text_muted
        )
        info_lbl.pack(padx=20, pady=(0, 10), anchor="w")

        # Scrollable container for tracks
        scroll_frame = ctk.CTkScrollableFrame(modal, width=670, height=340, fg_color=bg_surface)
        scroll_frame.pack(padx=20, pady=(0, 15), fill="both", expand=True)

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

            card = ctk.CTkFrame(scroll_frame, fg_color=bg_canvas, corner_radius=6)
            card.pack(fill="x", padx=5, pady=4)

            chk_var = tk.BooleanVar(value=True)
            item_vars.append((chk_var, item))

            chk = ctk.CTkCheckBox(
                card,
                text="",
                variable=chk_var,
                fg_color=accent,
                hover_color=hover,
                checkmark_color=bg_canvas,
                width=24
            )
            chk.pack(side="left", padx=(10, 8), pady=8)

            txt_box = ctk.CTkFrame(card, fg_color="transparent")
            txt_box.pack(side="left", fill="x", expand=True, padx=(0, 10), pady=6)

            t_lbl = ctk.CTkLabel(
                txt_box,
                text=f"Target: {target_str} (Expected: ~{exp_str})",
                font=(UI_FONT, 12, "bold"),
                text_color=text_bright,
                anchor="w"
            )
            t_lbl.pack(fill="x")

            m_lbl = ctk.CTkLabel(
                txt_box,
                text=f"Match:  {cand_title} (Found: ~{found_str} | Diff: {diff_sign})",
                font=(UI_FONT, 11),
                text_color=text_muted,
                anchor="w"
            )
            m_lbl.pack(fill="x")

        # Action Buttons
        btn_frame = ctk.CTkFrame(modal, fg_color="transparent")
        btn_frame.pack(padx=20, pady=(0, 15), fill="x")

        def dismiss_and_run(items_to_dl):
            modal.grab_release()
            modal.destroy()
            if items_to_dl:
                self.download_reviewed_batch(items_to_dl)

        def on_download_selected():
            selected = [item for chk_var, item in item_vars if chk_var.get()]
            if selected:
                dismiss_and_run(selected)
            else:
                modal.grab_release()
                modal.destroy()
                self.log("[-] No candidates selected from review queue.")
                self.set_status("Finished! No review candidates selected.")

        def on_download_all():
            all_items = [item for _, item in item_vars]
            dismiss_and_run(all_items)

        def on_skip_all():
            modal.grab_release()
            modal.destroy()
            self.log(f"[-] Skipped all {count} review queue candidate(s).")
            self.set_status("Finished! Skipped review queue items.")

        modal.protocol("WM_DELETE_WINDOW", on_skip_all)

        btn_download_sel = ctk.CTkButton(
            btn_frame,
            text="Download Selected",
            command=on_download_selected,
            fg_color=accent,
            hover_color=hover,
            text_color=bg_canvas,
            font=(UI_FONT, 13, "bold"),
            height=34,
            width=160
        )
        btn_download_sel.pack(side="left", padx=(0, 10))

        btn_download_all = ctk.CTkButton(
            btn_frame,
            text="Download All",
            command=on_download_all,
            fg_color=bg_surface,
            hover_color=hover,
            text_color=text_bright,
            border_width=1,
            border_color=text_muted,
            font=(UI_FONT, 13),
            height=34,
            width=130
        )
        btn_download_all.pack(side="left", padx=(0, 10))

        btn_skip_all = ctk.CTkButton(
            btn_frame,
            text="Skip All / Dismiss",
            command=on_skip_all,
            fg_color=bg_surface,
            hover_color=hover,
            text_color=text_bright,
            border_width=1,
            border_color=text_muted,
            font=(UI_FONT, 13),
            height=34,
            width=140
        )
        btn_skip_all.pack(side="right")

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


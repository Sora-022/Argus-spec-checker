"""Argus window: Scan, Checklist and Listing tabs with a switchable light/dark theme."""
import queue
import threading
import time
import tkinter as tk
import webbrowser
from datetime import datetime
from functools import partial
from tkinter import filedialog, messagebox
from typing import Callable, Dict, List, Optional, Sequence

from argus.app_icon import logo_path, set_taskbar_identity, set_window_icon
from argus.checks import run_all_checks
from argus.checklist import FAIL, FAIR, ITEMS, NOT_CHECKED, PASS, ChecklistItem, ChecklistSummary, summarize
from argus.keyboard_test import KEY_PADDING, KEY_UNIT, LAYOUTS, KeyboardTester, KeyDef, fit_key_unit, key_font_size
from argus.listing import LANGUAGES, SellerDetails, build_listing, parse_price
from argus.models import FOUND_PREFIX, Battery, Finding, ScanError, SpecReport
from argus.report import BATTERY_CARD_TITLE, SEVERITY_LABELS, build_spec_cards, format_report
from argus.scanners import scan_this_machine
from argus.scanners.windows import apply_battery_report, read_battery_report
from argus.settings import APP_VERSION, TEXT_SETTINGS, Settings, load_settings, save_settings, settings_path
from argus.settings_layout import CARD_PLANS, DEFAULT_COLUMNS, column_count, wrap_width

APP_TITLE = "Argus - Laptop & PC Spec Checker"
WINDOW_SIZE = "1040x720"
POLL_INTERVAL_MS = 150
FONT_FAMILY = "Segoe UI"
MONO_FAMILY = "Consolas"
PADDING = 12
PAGE_PADDING = 24
CARD_COLUMNS = 3
CHECK_TEXT_WRAP = 460
SIDE_PANEL_WIDTH = 270
CONTROLS_WIDTH = 320
TERMINAL_BG, TERMINAL_TEXT = "#0b0f14", "#9be7c4"  # the scan terminal looks the same in both themes, like a real console
TERMINAL_FONT_SIZE = 10
TERMINAL_LINES = 16
KEY_GAP = 4  # pixels between keys
TEXT_MAX_WIDTH = 1000  # the lines of text under the keyboard never get wider than this, even on a very large screen
CARD_WRAP = 290  # long card text wraps at this many pixels
KEYBOARD_START_HINT = "Press every key. A key lights up while you hold it and turns green once it has worked."
KEYBOARD_NOTE = ("The border turns teal while the test is listening; click the keyboard if it does not. Fn, Print Screen and shortcuts such as Alt+Tab are handled by Windows "
                 "or the laptop itself and may not show up here, and the Windows key may open the Start menu.")
CLEAN_MODE_MESSAGE = "Clean mode: nothing is read or saved on this computer."
SETTINGS_SAVE_DELAY_MS = 700  # typing in a text setting is saved this long after the last key
SETTINGS_WRAP = 290  # settings hints wrap at this many pixels until the real window width is known
SUPPORT_URL = "https://buymeacoffee.com/soranagi"
SUPPORT_MESSAGE = "Argus is free and built by one person. If it helped you avoid a bad deal, a coffee helps me build more tools like it. Thank you!"
AUTO_SCAN_DELAY_MS = 400  # the automatic scan starts this long after the window opens, so the window is shown first
TAB_NAMES = ("Scan", "Checklist", "Keyboard", "Listing", "Settings")
NAV_LABELS = {"Scan": "Start here", "Checklist": "Inspection", "Keyboard": "Keyboard", "Listing": "Listing", "Settings": "Settings"}
SIDEBAR_WIDTH = 190
SIDEBAR_BREAKPOINT = 900
COMPACT_NAV_BREAKPOINT = 560
WELCOME_SPLIT_WIDTH = 650
LIGHT, DARK = "Light", "Dark"

# The "pass", "fair" and "fail" keys match the checklist result values, so a result can be used as a color name.
THEMES = {
    LIGHT: {"bg": "#f4f5f7", "panel": "#ffffff", "text": "#1c2330", "muted": "#5b6574", "accent": "#0f766e", "accent_text": "#ffffff",
            "border": "#c5cbd3", "pass": "#157a45", "fair": "#b45f06", "fail": "#c0262d", "on_status": "#ffffff",
            "banner_ok": "#e6f4f1", "banner_warn": "#fff4db", "banner_bad": "#fbe9ea"},
    DARK: {"bg": "#12161c", "panel": "#1a212b", "text": "#e6e9ee", "muted": "#9aa5b4", "accent": "#5ec2b7", "accent_text": "#08211e",
           "border": "#3a4756", "pass": "#3ecf8e", "fair": "#ffc46b", "fail": "#ff8a8a", "on_status": "#08211e",
           "banner_ok": "#13302c", "banner_warn": "#3b3220", "banner_bad": "#2b1719"},
}
SEVERITY_COLOR_KEYS = {"red": "fail", "warn": "fair", "info": "muted"}
CHECK_CHOICES = ((PASS, "Pass", "\u2713 Pass"), (FAIR, "Fair", "~ Fair"), (FAIL, "Fail", "\u2715 Fail"))  # value, plain text, selected text


# this class is the main window: it keeps the shared state and draws the three tabs from it
class ArgusApp:
    # this method sets up the shared state and builds the window
    def __init__(self, root: tk.Tk, settings_file: Optional[str] = None, clean_mode: bool = False) -> None:
        self.root = root
        self.clean_mode = clean_mode  # in clean mode no settings are read or saved on this computer
        self.settings_file = settings_file or settings_path()
        self.settings, load_warning = (Settings(), None) if clean_mode else load_settings(self.settings_file)
        self.settings_message = CLEAN_MODE_MESSAGE if clean_mode else (load_warning or "")
        self.settings_save_job: Optional[str] = None  # the waiting delayed save of the default notes, if any
        self.settings_ui: Dict[str, tk.Misc] = {}
        self.settings_text_vars: Dict[str, tk.StringVar] = {}  # the text boxes of the Settings tab; tkinter forgets a variable when nothing keeps a reference to it
        self.settings_canvas: Optional[tk.Canvas] = None  # the scrollable area of the Settings tab
        self.settings_scroll = 0.0
        self.settings_width = 0  # width of the Settings tab's usable area, 0 until it has been shown
        self.settings_column_count = DEFAULT_COLUMNS
        self.settings_wrap = SETTINGS_WRAP
        self.settings_content: Optional[tk.Frame] = None  # the frame inside the scrollable area that holds the columns
        self.settings_columns: List[tk.Frame] = []
        self.settings_cards: Dict[str, tk.Frame] = {}
        self.settings_card_columns: Dict[str, int] = {}  # which column each settings card is in right now
        self.settings_wrap_labels: List[tk.Label] = []  # hint texts that must re-wrap when the window width changes
        self.theme_name = self.settings.theme
        self.current_tab = TAB_NAMES[0]
        self.report: Optional[SpecReport] = None
        self.findings: List[Finding] = []
        self.status_text = "Ready. For the full report, run Argus as Administrator."
        self.busy = False
        self.scan_log: List[str] = []  # the lines shown in the scan terminal
        self.scan_fraction = 0.0  # how far along the scan is, 0.0 to 1.0
        self.scan_started: Optional[float] = None
        self.log_visible = False  # True while scanning, and whenever the user opens the log after a scan
        self.scan_terminal: Optional[tk.Text] = None
        self.progress_fill: Optional[tk.Frame] = None
        self.keyboard = KeyboardTester(LAYOUTS[self.settings.keyboard_layout])
        self.key_unit = KEY_UNIT  # pixel size of one key unit on the keyboard picture
        self.keyboard_auto_marked = False  # True once the keyboard test has marked the checklist item as Pass by itself
        self.logo_image: Optional[tk.PhotoImage] = None  # tkinter shows a picture only while something keeps a reference to it
        self.keyboard_stage_size = (0, 0)  # width and height of the space the keyboard can use, (0, 0) until the window has been shown
        self.key_labels: Dict[str, tk.Label] = {}
        self.keyboard_ui: Dict[str, tk.Misc] = {}  # the board, status, last-key and not-pressed-yet widgets of the Keyboard tab
        self.check_vars: Dict[str, tk.StringVar] = {item.key: tk.StringVar(value=NOT_CHECKED) for item in ITEMS}
        self.language_var, self.price_var, self.notes_var = tk.StringVar(value=self.settings.listing_language), tk.StringVar(), tk.StringVar(value=self.settings.listing_notes)
        self.price_var.trace_add("write", self._on_listing_input_changed)
        self.notes_var.trace_add("write", self._on_listing_input_changed)
        self.pages: Dict[str, tk.Frame] = {}
        self.checklist_canvas: Optional[tk.Canvas] = None
        self.scan_canvas: Optional[tk.Canvas] = None
        self.scan_scroll = 0.0
        self.scan_width = 0
        self.checklist_scroll = 0.0
        self.listing_text: Optional[tk.Text] = None
        self.listing_ready = ""  # the finished listing text, empty while the preview shows a hint instead
        root.title(APP_TITLE)
        root.geometry(WINDOW_SIZE)
        root.bind_all("<MouseWheel>", self._on_mouse_wheel)
        self.window = tk.Frame(root)
        self.window.pack(fill="both", expand=True)
        self._build_ui()

    # this property gives the color set of the theme that is switched on
    @property
    def colors(self) -> Dict[str, str]:
        return THEMES[self.theme_name]

    # this method makes a frame filled with one of the theme colors
    def _frame(self, parent: tk.Misc, background: str = "panel") -> tk.Frame:
        return tk.Frame(parent, bg=self.colors[background])

    # this method makes a themed text label; extra options such as wraplength or justify pass straight through
    def _label(self, parent: tk.Misc, text: str, *, background: str = "panel", foreground: str = "text", size: int = 10, bold: bool = False, **options) -> tk.Label:
        weight = "bold" if bold else "normal"
        return tk.Label(parent, text=text, bg=self.colors[background], fg=self.colors[foreground], font=(FONT_FAMILY, size, weight), **options)

    # this method makes a flat themed button; "flat" removes the outline so it can act as a tab
    def _button(self, parent: tk.Misc, text: str, command: Callable[[], None], *, background: str = "panel", foreground: str = "text",
                bold: bool = False, flat: bool = False) -> tk.Button:
        weight = "bold" if bold else "normal"
        return tk.Button(parent, text=text, command=command, bg=self.colors[background], fg=self.colors[foreground],
                         activebackground=self.colors[background], activeforeground=self.colors[foreground], relief="flat", borderwidth=0,
                         highlightthickness=0 if flat else 1, highlightbackground=self.colors["border"], font=(FONT_FAMILY, 10, weight),
                         padx=12, pady=6, cursor="hand2")

    # this method makes a themed one-line text box tied to a variable
    def _entry(self, parent: tk.Misc, variable: tk.StringVar, size: int = 11) -> tk.Entry:
        return tk.Entry(parent, textvariable=variable, bg=self.colors["panel"], fg=self.colors["text"], insertbackground=self.colors["text"],
                        relief="flat", highlightthickness=1, highlightbackground=self.colors["border"], font=(FONT_FAMILY, size))

    # this method removes everything inside a frame and returns the empty frame
    def _clear(self, frame: tk.Frame) -> tk.Frame:
        for child in frame.winfo_children():
            child.destroy()
        return frame

    # this method builds the responsive Guided shell and redraws pages from shared state
    def _build_ui(self) -> None:
        for canvas, attribute in ((self.checklist_canvas, "checklist_scroll"), (self.settings_canvas, "settings_scroll"), (self.scan_canvas, "scan_scroll")):
            if canvas is not None and canvas.winfo_exists():
                setattr(self, attribute, canvas.yview()[0])
        self._clear(self.window)
        self.checklist_canvas = self.listing_text = self.scan_terminal = self.progress_fill = self.settings_canvas = self.scan_canvas = None
        self.key_labels, self.keyboard_ui = {}, {}
        self.window.configure(bg=self.colors["bg"])
        self.window.bind("<Configure>", self._on_shell_resized)
        self.navigation_layout = ""
        self.navigation_items, self.navigation_buttons = {}, {}
        self.navigation = self._frame(self.window)
        self.navigation_brand = self._frame(self.navigation)
        self._add_header_logo(self.navigation_brand)
        self._label(self.navigation_brand, "Argus", size=18, bold=True).pack(side="left")
        self.navigation_tagline = self._label(self.navigation, "Check before you buy.", foreground="muted", size=9)
        self.navigation_menu = self._frame(self.navigation)
        for name in TAB_NAMES:
            self._build_tab_button(self.navigation_menu, name)
        self.navigation_footer = self._frame(self.navigation)
        other_theme = DARK if self.theme_name == LIGHT else LIGHT
        self.theme_button = self._button(self.navigation_footer, f"{other_theme} theme", self._toggle_theme, foreground="muted", flat=True)
        self.support_button = self._button(self.navigation_footer, "Buy me a coffee", self._open_support_page, foreground="muted", flat=True)
        self.page_container = self._frame(self.window, "bg")
        self.pages = {name: self._frame(self.page_container, "bg") for name in TAB_NAMES}
        self._render_scan()
        self._render_checklist()
        self._render_keyboard()
        self._render_listing()
        self._render_settings()
        self.pages[self.current_tab].pack(fill="both", expand=True)
        self._arrange_navigation(self.window.winfo_width() or 0)
        if self.current_tab == "Keyboard":
            self.keyboard_ui["board"].focus_set()  # so the key presses go to the keyboard test

    # this method rearranges navigation when the window width changes
    def _on_shell_resized(self, event: tk.Event) -> None:
        self._arrange_navigation(event.width)

    # this method places navigation beside wide pages or above narrow pages
    def _arrange_navigation(self, width: int) -> None:
        if width <= 1:
            width = int(WINDOW_SIZE.split("x")[0])
        layout = "sidebar" if width >= SIDEBAR_BREAKPOINT else "top" if width >= COMPACT_NAV_BREAKPOINT else "compact"
        if layout == self.navigation_layout:
            return
        self.navigation_layout = layout
        wide = layout == "sidebar"
        self.window.columnconfigure(0, weight=0 if wide else 1)
        self.window.columnconfigure(1, weight=1 if wide else 0)
        self.window.rowconfigure(0, weight=1 if wide else 0)
        self.window.rowconfigure(1, weight=0 if wide else 1)
        self.navigation.rowconfigure(3, weight=1 if wide else 0)
        self.navigation.columnconfigure(0, weight=1)
        self.navigation.columnconfigure(1, weight=0)
        self.navigation.grid(row=0, column=0, columnspan=1 if wide else 2, sticky="nsew" if wide else "ew")
        self.navigation.configure(width=SIDEBAR_WIDTH if wide else 1)
        self.navigation.grid_propagate(not wide)
        self.page_container.grid(row=0 if wide else 1, column=1 if wide else 0, columnspan=1 if wide else 2, sticky="nsew")
        self.navigation_brand.grid(row=0, column=0, sticky="w", pady=(PADDING, 0))
        if wide:
            self.navigation_tagline.grid(row=1, column=0, sticky="w", padx=PADDING, pady=(4, PADDING))
        else:
            self.navigation_tagline.grid_remove()
        self.navigation_menu.grid(row=2 if wide else 1, column=0, columnspan=1 if wide else 2,
                                  sticky="new", padx=PADDING, pady=(PADDING, PADDING))
        self.navigation_footer.grid(row=4 if wide else 0 if layout == "top" else 2, column=0 if wide or layout == "compact" else 1,
                                    columnspan=2 if layout == "compact" else 1, sticky="ew" if wide else "e", padx=PADDING, pady=PADDING)
        for button in (self.theme_button, self.support_button):
            button.pack_forget()
            button.pack(side="top" if wide else "left", fill="x", pady=2)
        columns = 1 if wide else len(TAB_NAMES) if layout == "top" else 2
        for column in range(len(TAB_NAMES)):
            self.navigation_menu.columnconfigure(column, weight=1 if column < columns else 0, uniform="navigation" if column < columns else "")
        for index, name in enumerate(TAB_NAMES):
            self.navigation_items[name].grid(row=index // columns, column=index % columns, sticky="ew", padx=2, pady=2)

    # this method makes a Scan label that wraps to the available width
    def _scan_text(self, parent: tk.Frame, text: str, *, background: str = "bg", foreground: str = "muted", size: int = 10, bold: bool = False) -> tk.Label:
        label = self._label(parent, text, background=background, foreground=foreground, size=size, bold=bold,
                            justify="left", anchor="w", wraplength=self.scan_width or CARD_WRAP * 2)
        self.scan_wrapping_labels.append(label)
        return label

    # this method explains the scan and simple preparation steps
    def _render_scan_welcome(self, parent: tk.Frame) -> None:
        self._scan_text(parent, "A LITTLE CLARITY BEFORE THE DEAL", foreground="accent", size=9, bold=True).pack(fill="x")
        self._scan_text(parent, "Let's get to know this computer.", foreground="text", size=24, bold=True).pack(fill="x", pady=(8, PADDING))
        self._scan_text(parent, "Check the hardware and find things that deserve a closer look. We'll take it one step at a time.").pack(fill="x")
        panels = self._frame(parent, "bg")
        panels.pack(fill="x", pady=PAGE_PADDING)
        checks, preparation = self._frame(panels), self._frame(panels, "banner_ok")
        self.scan_welcome_panels = [checks, preparation]
        self.scan_welcome_container = panels
        self._label(checks, "Here's what we'll check", size=12, bold=True).pack(anchor="w", padx=PADDING, pady=(PADDING, 4))
        for title, detail in (("What's inside", "Processor, memory, storage, and graphics."),
                              ("How it's holding up", "Battery capacity and available drive-health readings."),
                              ("What needs a closer look", "Reported details that don't agree with each other.")):
            for text, bold, color in ((title, True, "text"), (detail, False, "muted")):
                label = self._label(checks, text, bold=bold, foreground=color, anchor="w", justify="left", wraplength=CARD_WRAP)
                label.pack(fill="x", padx=PADDING, pady=(PADDING if bold else 2, 0))
                self.scan_welcome_labels.append(label)
        self._button(checks, "Check this computer", self._start_scan, background="accent", foreground="accent_text", bold=True).pack(anchor="w", padx=PADDING, pady=(PAGE_PADDING, 5))
        self._label(checks, "May take a minute or two. Works offline.", foreground="muted", size=9).pack(anchor="w", padx=PADDING, pady=(0, PADDING))
        self._label(preparation, "Before you begin", background="banner_ok", size=12, bold=True).pack(anchor="w", padx=PADDING, pady=(PADDING, 4))
        for text in ("1. Plug in the charger.", "2. Close heavy apps.", "3. Run as Administrator for fuller hardware readings.",
                     "After the scan, use Inspection to check the screen, ports, and physical condition."):
            label = self._label(preparation, text, background="banner_ok", foreground="text", anchor="w", justify="left", wraplength=CARD_WRAP)
            label.pack(fill="x", padx=PADDING, pady=(PADDING, PADDING if text.startswith("After") else 0))
            self.scan_prep_labels.append(label)

    # this method identifies the computer and keeps scan actions available
    def _render_scan_heading(self, parent: tk.Frame) -> None:
        self._scan_text(parent, "CHECKING THIS COMPUTER" if self.busy else "HERE'S WHAT WE FOUND", foreground="accent", size=9, bold=True).pack(fill="x")
        machine = f"{self.report.manufacturer} {self.report.model}".strip() if self.report else "Reading the hardware..."
        self._scan_text(parent, machine or "Unknown computer", foreground="text", size=21, bold=True).pack(fill="x", pady=(6, PADDING))
        self.scan_actions = self._frame(parent, "bg")
        self.scan_actions.pack(fill="x", pady=(0, PAGE_PADDING))
        button = self._button(self.scan_actions, "Checking..." if self.busy else "Check again", self._start_scan)
        button.configure(state="disabled" if self.busy else "normal")
        self.scan_action_buttons.append(button)
        if self.report is not None:
            self.scan_action_buttons.append(self._button(self.scan_actions, "Save report", self._save_report))
        if self.scan_log and not self.busy:
            self.scan_action_buttons.append(self._button(self.scan_actions, "Back to results" if self.log_visible else "View scan log", self._toggle_scan_log))

    # this method wraps Scan text and arranges panels and hardware cards
    def _layout_scan_content(self, width: int) -> None:
        width = max(PADDING, width)
        for label in self.scan_wrapping_labels:
            label.configure(wraplength=width)
        action_columns = len(self.scan_action_buttons) if width >= WELCOME_SPLIT_WIDTH else 1
        for index, button in enumerate(self.scan_action_buttons):
            button.grid(row=index // action_columns, column=index % action_columns, sticky="w", padx=(0, 8), pady=3)
        if self.scan_welcome_panels:
            first, second = self.scan_welcome_panels
            parent = self.scan_welcome_container
            split = width >= WELCOME_SPLIT_WIDTH
            parent.columnconfigure(0, weight=3 if split else 1)
            parent.columnconfigure(1, weight=2 if split else 0)
            first.grid(row=0, column=0, sticky="new", padx=(0, PADDING if split else 0))
            second.grid(row=0 if split else 1, column=1 if split else 0, sticky="new", pady=(0 if split else PADDING, 0))
            first_width = ((width - PADDING) * 3 // 5 if split else width) - 2 * PADDING
            second_width = ((width - PADDING) * 2 // 5 if split else width) - 2 * PADDING
            for label in self.scan_welcome_labels:
                label.configure(wraplength=max(PADDING, first_width))
            for label in self.scan_prep_labels:
                label.configure(wraplength=max(PADDING, second_width))
        if self.scan_cards_grid is not None:
            self.scan_card_columns = column_count(width)
            for column in range(CARD_COLUMNS):
                self.scan_cards_grid.columnconfigure(column, weight=1 if column < self.scan_card_columns else 0,
                                                      uniform="scan_cards" if column < self.scan_card_columns else "")
            for index, card in enumerate(self.scan_cards):
                card.grid(row=index // self.scan_card_columns, column=index % self.scan_card_columns, sticky="nsew", padx=4, pady=4)
            card_wrap = max(PADDING, width // self.scan_card_columns - 2 * PADDING - 8)
            for label in self.scan_card_labels:
                label.configure(wraplength=card_wrap)

    # this method resizes Scan content to its visible canvas width
    def _on_scan_resized(self, canvas: tk.Canvas, window_id: int, event: tk.Event) -> None:
        usable = max(1, event.width - 2 * PAGE_PADDING)
        canvas.itemconfigure(window_id, width=usable)
        if usable != self.scan_width:
            self.scan_width = usable
            self._layout_scan_content(usable)
        self._update_settings_scrollregion(canvas)

    # this method adjusts the scan log heading when its page resizes
    def _on_scan_page_resized(self, event: tk.Event) -> None:
        if self.scan_canvas is None:
            self._layout_scan_content(max(1, event.width - 2 * PAGE_PADDING))

    # this method restores the Scan page scroll position after layout
    def _restore_scan_scroll(self, canvas: tk.Canvas) -> None:
        if canvas is self.scan_canvas and canvas.winfo_exists():
            canvas.yview_moveto(self.scan_scroll)

    # this method puts the Argus logo at the left end of the header (navy on the light theme, near-white on the dark theme); without the picture only a small gap is left
    def _add_header_logo(self, header: tk.Frame) -> None:
        path = logo_path(dark_theme=self.theme_name == DARK)
        try:
            self.logo_image = tk.PhotoImage(file=path) if path else None
        except tk.TclError:
            self.logo_image = None  # a missing or damaged logo picture must never stop the program
        if self.logo_image is None:
            tk.Frame(header, width=PADDING, bg=self.colors["panel"]).pack(side="left")
            return
        tk.Label(header, image=self.logo_image, bg=self.colors["panel"]).pack(side="left", padx=(PAGE_PADDING, PADDING), pady=PADDING // 2)

    # this method adds one labeled action to the Guided navigation
    def _build_tab_button(self, header: tk.Frame, name: str) -> None:
        is_open = name == self.current_tab
        holder = self._frame(header)
        button = self._button(holder, NAV_LABELS[name], partial(self._select_tab, name),
                              background="banner_ok" if is_open else "panel", foreground="accent" if is_open else "muted", bold=is_open, flat=True)
        button.configure(anchor="w")
        button.pack(fill="x", ipady=4)
        self.navigation_items[name], self.navigation_buttons[name] = holder, button

    # this method switches pages in place and marks the active navigation action
    def _select_tab(self, name: str) -> None:
        self.pages[self.current_tab].pack_forget()
        self.current_tab = name
        self.pages[name].pack(fill="both", expand=True)
        for page_name, button in self.navigation_buttons.items():
            selected = page_name == name
            background = self.colors["banner_ok" if selected else "panel"]
            foreground = self.colors["accent" if selected else "muted"]
            button.configure(bg=background, activebackground=background, fg=foreground, activeforeground=foreground,
                             font=(FONT_FAMILY, 10, "bold" if selected else "normal"))
        if name == "Keyboard":
            self.keyboard_ui["board"].focus_set()
        elif name == "Listing":
            self._refresh_listing()

    # this method switches between the light and dark theme and remembers the choice for next time
    def _toggle_theme(self) -> None:
        self.theme_name = DARK if self.theme_name == LIGHT else LIGHT
        self._remember("theme", self.theme_name)
        self._build_ui()

    # this method draws the welcome screen, scan log, or hardware results
    def _render_scan(self) -> None:
        if self.scan_canvas is not None and self.scan_canvas.winfo_exists():
            self.scan_scroll = self.scan_canvas.yview()[0]
        page = self._clear(self.pages["Scan"])
        self.scan_canvas = self.scan_terminal = self.progress_fill = None
        self.scan_wrapping_labels, self.scan_cards, self.scan_card_labels = [], [], []
        self.scan_welcome_panels, self.scan_welcome_labels, self.scan_prep_labels = [], [], []
        self.scan_welcome_container = None
        self.scan_actions, self.scan_action_buttons, self.scan_cards_grid = None, [], None
        page.bind("<Configure>", self._on_scan_page_resized)
        self._scan_text(page, self.status_text, size=9).pack(side="bottom", fill="x", padx=PAGE_PADDING, pady=8)
        if self.log_visible:
            heading = self._frame(page, "bg")
            heading.pack(fill="x", padx=PAGE_PADDING, pady=PAGE_PADDING)
            self._render_scan_heading(heading)
            self._render_terminal(page)
            self._layout_scan_content(self.scan_width or CARD_WRAP * 2)
            return
        canvas = tk.Canvas(page, bg=self.colors["bg"], highlightthickness=0)
        scrollbar = self._settings_scrollbar(page, canvas)
        content = self._frame(canvas, "bg")
        window_id = canvas.create_window((PAGE_PADDING, PAGE_PADDING), window=content, anchor="nw")
        content.bind("<Configure>", lambda _event: self._update_settings_scrollregion(canvas))
        canvas.bind("<Configure>", lambda event: self._on_scan_resized(canvas, window_id, event))
        canvas.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side="right", fill="y")
        canvas.pack(side="left", fill="both", expand=True)
        self.scan_canvas = canvas
        if self.report is None:
            self._render_scan_welcome(content)
        else:
            self._render_scan_heading(content)
            self._render_verdict(content)
            self._render_cards(content)
            for note in self.report.scan_notes:
                self._scan_text(content, f"Note: {note}", size=9).pack(fill="x", pady=(4, 0))
            self._button(content, "Continue to inspection", partial(self._select_tab, "Checklist"),
                         background="accent", foreground="accent_text", bold=True).pack(anchor="w", pady=(PAGE_PADDING, PADDING))
        self._layout_scan_content(self.scan_width or CARD_WRAP * 2)
        self.root.after_idle(partial(self._restore_scan_scroll, canvas))

    # this method draws the scan terminal: a progress bar and a console-style log of what Argus is doing
    def _render_terminal(self, page: tk.Frame) -> None:
        track = tk.Frame(page, height=8, bg=self.colors["border"])
        track.pack(fill="x", padx=PAGE_PADDING, pady=(0, PADDING))
        fill = tk.Frame(track, bg=self.colors["accent"])
        fill.place(relx=0, rely=0, relheight=1, relwidth=self.scan_fraction)
        self.progress_fill = fill
        terminal = tk.Text(page, wrap="word", bg=TERMINAL_BG, fg=TERMINAL_TEXT, insertbackground=TERMINAL_TEXT, relief="flat", height=TERMINAL_LINES,
                           font=(MONO_FAMILY, TERMINAL_FONT_SIZE), padx=PADDING, pady=PADDING)
        terminal.insert("1.0", "".join(line + "\n" for line in self.scan_log))
        terminal.see("end")
        terminal.pack(fill="both", expand=True, padx=PAGE_PADDING)
        self.scan_terminal = terminal

    # this method adds one timestamped line (a step, or an indented found result) to the scan log and moves the progress bar, without redrawing the whole page
    def _append_scan_log(self, message: str, fraction: float) -> None:
        stamp = f"[{datetime.now():%H:%M:%S}]"
        line = f"{stamp}   {message}" if message.startswith(FOUND_PREFIX) else f"{stamp} > {message}"  # results are indented under the step that found them
        self.scan_log.append(line)
        self.scan_fraction = fraction
        if self.scan_terminal is not None and self.scan_terminal.winfo_exists():
            self.scan_terminal.insert("end", line + "\n")
            self.scan_terminal.see("end")
        if self.progress_fill is not None and self.progress_fill.winfo_exists():
            self.progress_fill.place_configure(relwidth=fraction)

    # this method switches the Scan tab between the scan log and the results
    def _toggle_scan_log(self) -> None:
        self.log_visible = not self.log_visible
        self._render_scan()

    # this method shows red flags and warnings with matching colors
    def _render_verdict(self, page: tk.Frame) -> None:
        reds = sum(1 for finding in self.findings if finding.severity == "red")
        warns = sum(1 for finding in self.findings if finding.severity == "warn")
        banner_key = "banner_bad" if reds else "banner_warn" if warns else "banner_ok"
        box = self._frame(page, banner_key)
        box.pack(fill="x", pady=(0, PADDING))
        heading = f"{reds} red flag(s) need attention" if reds else f"{warns} warning(s) need a closer look" if warns else "No red flags or warnings in the available readings"
        self._scan_text(box, heading, background=banner_key, foreground="fail" if reds else "fair" if warns else "accent", size=12, bold=True).pack(fill="x", padx=PADDING, pady=(PADDING, 4))
        for finding in self.findings:
            text = f"{SEVERITY_LABELS[finding.severity]}: {finding.title}"
            self._scan_text(box, text, background=banner_key, foreground=SEVERITY_COLOR_KEYS[finding.severity], bold=finding.severity == "red").pack(fill="x", padx=PADDING)
            self._scan_text(box, finding.detail, background=banner_key, size=9).pack(fill="x", padx=PADDING, pady=(0, 4))
        tk.Frame(box, height=PADDING // 2, bg=self.colors[banner_key]).pack()

    # this method draws all hardware cards and the battery report action
    def _render_cards(self, page: tk.Frame) -> None:
        self.scan_cards_grid = self._frame(page, "bg")
        self.scan_cards_grid.pack(fill="x", pady=PADDING)
        for title, value in build_spec_cards(self.report):
            card = self._frame(self.scan_cards_grid)
            self.scan_cards.append(card)
            self._label(card, title, foreground="muted", size=9, bold=True).pack(anchor="w", padx=PADDING, pady=(PADDING, 2))
            label = self._label(card, value, justify="left", anchor="w", wraplength=CARD_WRAP)
            label.pack(fill="x", padx=PADDING)
            self.scan_card_labels.append(label)
            if title == BATTERY_CARD_TITLE and self._can_run_battery_report():
                self._button(card, "Run battery report", self._start_battery_report, foreground="fair", bold=True).pack(anchor="w", padx=PADDING, pady=(8, 0))
            tk.Frame(card, height=PADDING, bg=self.colors["panel"]).pack()

    # this method says whether the battery report button should be offered: Windows only, and only when there is no battery reading
    def _can_run_battery_report(self) -> bool:
        battery = self.report.battery
        return self.report.platform == "windows" and (battery is None or battery.health_percent is None)

    # this method starts a computer scan in the background and opens the scan terminal
    def _start_scan(self) -> None:
        if self.busy:
            return
        self.scan_log, self.scan_fraction, self.scan_started, self.log_visible = [], 0.0, time.monotonic(), True
        self._append_scan_log("Scan started", 0.0)
        self._run_in_background(scan_this_machine, self._finish_scan, "Scanning... this can take up to a minute.", with_progress=True)

    # this method receives the finished scan, runs the cross-checks, closes the terminal and shows the results
    def _finish_scan(self, report: SpecReport) -> None:
        self.report, self.findings = report, run_all_checks(report)
        reds = sum(1 for finding in self.findings if finding.severity == "red")
        warns = sum(1 for finding in self.findings if finding.severity == "warn")
        elapsed = f" in {time.monotonic() - self.scan_started:.1f}s" if self.scan_started is not None else ""
        self._append_scan_log(f"Scan complete{elapsed}: {reds} red flag(s), {warns} warning(s)", 1.0)
        self.log_visible = False
        self.status_text = "Scan complete. Use View scan log to see the steps."
        self._render_scan()
        self._refresh_listing()
        if self.settings.auto_battery_report and self._can_run_battery_report():
            self._start_auto_battery_report()

    # this method starts the Windows battery report in the background
    def _start_battery_report(self) -> None:
        self._run_in_background(read_battery_report, self._finish_battery_report, "Creating the battery report... about 10 seconds.")

    # this method creates the battery report in the background without an error pop-up, because a desktop without a battery would fail every time
    def _start_auto_battery_report(self) -> None:
        self._run_in_background(self._try_battery_report, self._finish_auto_battery_report, "Creating the battery report automatically...")

    # this method tries to read the battery report and returns None instead of failing when this computer has none
    @staticmethod
    def _try_battery_report() -> Optional[Battery]:
        try:
            return read_battery_report()
        except ScanError:
            return None

    # this method uses the automatic battery report if there was one, and otherwise just says there is none
    def _finish_auto_battery_report(self, battery: Optional[Battery]) -> None:
        if battery is None:
            self.status_text = "No battery report is available on this computer."
            self._render_scan()
            return
        self._finish_battery_report(battery)

    # this method adds the battery readings to the scan, notes where they came from, and re-runs the cross-checks
    def _finish_battery_report(self, battery) -> None:
        apply_battery_report(self.report, battery)
        self.findings = run_all_checks(self.report)
        self.status_text = "Battery report created. The battery card now shows its numbers (see the note above)."
        self._render_scan()
        self._refresh_listing()

    # this method runs a slow task in a thread so the window does not freeze, then hands the result to on_done (with_progress gives the task a progress callback)
    def _run_in_background(self, task: Callable[..., object], on_done: Callable[[object], None], status_text: str, with_progress: bool = False) -> None:
        if self.busy:
            return
        self.busy = True
        self.status_text = status_text
        self._render_scan()
        results: "queue.Queue" = queue.Queue()
        threading.Thread(target=self._background_worker, args=(task, results, with_progress), daemon=True).start()
        self.root.after(POLL_INTERVAL_MS, lambda: self._poll_background(results, on_done))

    # this method runs in the background thread and puts the task result, or its error message, on the queue
    def _background_worker(self, task: Callable[..., object], results: "queue.Queue", with_progress: bool) -> None:
        try:
            outcome = task(partial(self._queue_progress, results)) if with_progress else task()
            results.put(("ok", outcome))
        except ScanError as error:
            results.put(("error", str(error)))

    # this method is called from the background thread: it only puts a progress message on the queue, because only the main thread may touch the window
    def _queue_progress(self, results: "queue.Queue", message: str, fraction: float) -> None:
        results.put(("progress", (message, fraction)))

    # this method handles every message the background task has sent so far: progress lines go to the scan terminal, and the end result is handed on
    def _poll_background(self, results: "queue.Queue", on_done: Callable[[object], None]) -> None:
        while True:
            try:
                status, payload = results.get_nowait()
            except queue.Empty:
                self.root.after(POLL_INTERVAL_MS, lambda: self._poll_background(results, on_done))
                return
            if status == "progress":
                self._append_scan_log(*payload)
                continue
            self._finish_background(status, payload, on_done)
            return

    # this method handles the end of a background task: an error is logged in the scan terminal and shown, a result is handed to on_done
    def _finish_background(self, status: str, payload: object, on_done: Callable[[object], None]) -> None:
        self.busy = False
        if status == "error":
            if self.log_visible:
                self._append_scan_log(f"FAILED: {payload}", self.scan_fraction)
            self.status_text = "That did not work."
            self._render_scan()
            messagebox.showerror("Argus", payload)
            return
        on_done(payload)

    # this method saves the current report to a text file chosen by the user
    def _save_report(self) -> None:
        if self.report is None:
            messagebox.showinfo("Nothing to save", "Run a scan first.")
            return
        path = filedialog.asksaveasfilename(defaultextension=".txt", initialfile="argus_report.txt", filetypes=[("Text file", "*.txt")])
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(format_report(self.report, self.findings, hide_serial=self.settings.hide_serial))
        except OSError as error:
            messagebox.showerror("Could not save", str(error))

    # this method draws the Checklist tab: the scrollable item list on the left and the tally panel on the right
    def _render_checklist(self) -> None:
        if self.checklist_canvas is not None and self.checklist_canvas.winfo_exists():
            self.checklist_scroll = self.checklist_canvas.yview()[0]  # read the scroll position before the old canvas is destroyed below
        page = self._clear(self.pages["Checklist"])
        body = self._frame(page, "bg")
        body.pack(fill="both", expand=True, padx=PAGE_PADDING, pady=PAGE_PADDING)
        left = self._frame(body)
        left.pack(side="left", fill="both", expand=True)
        canvas = tk.Canvas(left, bg=self.colors["panel"], highlightthickness=0)
        scrollbar = tk.Scrollbar(left, orient="vertical", command=canvas.yview)
        rows = self._frame(canvas)
        window_id = canvas.create_window((0, 0), window=rows, anchor="nw")
        rows.bind("<Configure>", lambda _event: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.bind("<Configure>", lambda event: canvas.itemconfigure(window_id, width=event.width))
        canvas.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side="right", fill="y")
        canvas.pack(side="left", fill="both", expand=True)
        current_group = ""
        for item in ITEMS:
            if item.group != current_group:
                current_group = item.group
                self._label(rows, item.group.upper(), foreground="muted", size=9, bold=True).pack(anchor="w", padx=PADDING, pady=(PADDING, 2))
            if item.key == "pixels":
                self._button(rows, "Test screen", self._open_screen_test,
                             background="accent", foreground="accent_text",
                             bold=True).pack(anchor="w", padx=PADDING, pady=4)
                self._label(rows, "Click or press Space for the next color. Esc to exit.",
                            foreground="muted", size=9, wraplength=CHECK_TEXT_WRAP,
                            justify="left").pack(anchor="w", padx=PADDING, pady=(0, 6))
            self._render_check_row(rows, item)
        self.checklist_canvas = canvas
        canvas.after(50, lambda: self._restore_checklist_scroll(canvas))  # wait until the layout has its size
        self._render_checklist_side(body, summarize(self._checklist_results()))

    # this method opens solid colors for a manual screen inspection
    def _open_screen_test(self) -> None:
        colors = iter(("#ffffff", "#000000", "#ff0000", "#00ff00", "#0000ff"))
        screen = tk.Toplevel(self.root, bg=next(colors), cursor="none")
        screen.title("Argus - Screen test")
        screen.transient(self.root)
        screen.attributes("-fullscreen", True)

        # this function shows the next color or finishes the inspection
        def next_color(_event: tk.Event) -> None:
            color = next(colors, None)
            if color is None:
                screen.destroy()
                return
            screen.configure(bg=color)

        screen.bind("<Button-1>", next_color)
        screen.bind("<space>", next_color)
        screen.bind("<Escape>", lambda _event: screen.destroy())
        screen.bind("<MouseWheel>", lambda _event: "break")
        screen.focus_set()

    # this method puts the checklist back at its saved scroll position, unless a newer redraw has already replaced this canvas
    def _restore_checklist_scroll(self, canvas: tk.Canvas) -> None:
        if canvas.winfo_exists():
            canvas.yview_moveto(self.checklist_scroll)

    # this method wraps checklist text beside its rating buttons
    def _render_check_row(self, parent: tk.Frame, item: ChecklistItem) -> None:
        row = self._frame(parent)
        row.pack(fill="x", padx=PADDING, pady=3)
        flag = "  \u00b7 red flag if fail" if item.red_flag_if_failed else ""
        text = self._label(row, item.text + flag, justify="left", anchor="w", wraplength=CHECK_TEXT_WRAP)
        text.pack(side="left", fill="x", expand=True)
        buttons = self._frame(row)
        buttons.pack(side="right")
        chosen = self.check_vars[item.key].get()
        for value, plain_text, chosen_text in CHECK_CHOICES:
            if value == FAIR and not item.fair_issue:
                continue
            is_chosen = value == chosen
            button = self._button(buttons, chosen_text if is_chosen else plain_text, lambda v=value, k=item.key: self._set_check(k, v),
                                  background=value if is_chosen else "panel", foreground="on_status" if is_chosen else "text", bold=is_chosen)
            if is_chosen and value == PASS:
                button.configure(font=("Segoe UI Symbol", 10, "normal"))
            button.pack(side="left")
        row.bind("<Configure>", lambda event: text.configure(wraplength=max(PADDING, min(CHECK_TEXT_WRAP, event.width - buttons.winfo_reqwidth() - PADDING))))

    # this method draws the right-hand panel: the Pass/Fair/Fail/Left counts and what will appear in the listing
    def _render_checklist_side(self, body: tk.Frame, summary: ChecklistSummary) -> None:
        side = self._frame(body, "bg")
        side.pack(side="right", fill="y", padx=(PAGE_PADDING, 0))
        tally = self._frame(side)
        tally.pack(fill="x")
        self._label(tally, "CONDITION SO FAR", foreground="muted", size=9, bold=True).pack(anchor="w", padx=PADDING, pady=(PADDING, 4))
        numbers = self._frame(tally)
        numbers.pack(padx=PADDING, pady=(0, PADDING))
        counts = ((str(summary.passed_count), "Pass", "pass"), (str(len(summary.fair)), "Fair", "fair"), (str(len(summary.failed)), "Fail", "fail"),
                  (str(summary.unchecked_count), "Left", "muted"))
        for column, (number, name, color_key) in enumerate(counts):
            self._label(numbers, number, foreground=color_key, size=20, bold=True).grid(row=0, column=column, padx=8)
            self._label(numbers, name, foreground="muted", size=9).grid(row=1, column=column, padx=8)
        listing_box = self._frame(side, "banner_ok")
        listing_box.pack(fill="x", pady=(PADDING, 0))
        wrap = SIDE_PANEL_WIDTH - 2 * PADDING
        self._label(listing_box, "GOES INTO THE LISTING", background="banner_ok", foreground="accent", size=9, bold=True).pack(anchor="w", padx=PADDING, pady=(PADDING, 4))
        sections = (("Known issues", [item.issue for item in summary.failed]), ("Minor flaws", [item.fair_issue for item in summary.fair]))
        for heading, entries in sections:
            if entries:
                self._label(listing_box, heading, background="banner_ok", bold=True).pack(anchor="w", padx=PADDING)
                self._label(listing_box, "\n".join(entries), background="banner_ok", justify="left", anchor="w", wraplength=wrap).pack(anchor="w", padx=PADDING, pady=(0, 6))
        if not summary.failed and not summary.fair:
            self._label(listing_box, "Nothing flagged yet.", background="banner_ok", foreground="muted").pack(anchor="w", padx=PADDING)
        if summary.red_flags:
            self._label(listing_box, f"{len(summary.red_flags)} red-flag item(s) failed. Think twice before buying.", background="banner_ok", foreground="fail",
                        bold=True, justify="left", anchor="w", wraplength=wrap).pack(anchor="w", padx=PADDING, pady=(6, 0))
        tk.Frame(listing_box, height=PADDING, bg=self.colors["banner_ok"]).pack()

    # this method records a Pass / Fair / Fail choice (choosing the same one again clears it) and refreshes what depends on it
    def _set_check(self, key: str, value: str) -> None:
        variable = self.check_vars[key]
        variable.set(NOT_CHECKED if variable.get() == value else value)
        self._render_checklist()
        self._refresh_listing()

    # this method returns every checklist choice as a map from item key to pass/fair/fail/not_checked
    def _checklist_results(self) -> Dict[str, str]:
        return {key: variable.get() for key, variable in self.check_vars.items()}

    # this method scrolls the active Scan, Checklist, or Settings page
    def _on_mouse_wheel(self, event: tk.Event) -> None:
        canvas = {"Scan": self.scan_canvas, "Checklist": self.checklist_canvas, "Settings": self.settings_canvas}.get(self.current_tab)
        if canvas is not None:
            canvas.yview_scroll(-1 if event.delta > 0 else 1, "units")

    # this method draws the Keyboard tab: layout buttons on top, and below them the keyboard picture (keys light up when pressed) kept in the middle of the free space
    def _render_keyboard(self) -> None:
        page = self._clear(self.pages["Keyboard"])
        self.key_labels = {}  # forget the keys of the previous layout, whose widgets were just destroyed
        layout = self.keyboard.layout
        self.key_unit = fit_key_unit(layout, *self.keyboard_stage_size)
        top = self._frame(page, "bg")
        top.pack(fill="x", padx=PAGE_PADDING, pady=(PAGE_PADDING, PADDING))
        title_block = self._frame(top, "bg")
        title_block.pack(side="left")
        self._label(title_block, "KEYBOARD TEST", background="bg", foreground="muted", size=9, bold=True).pack(anchor="w")
        status = self._label(title_block, "", background="bg", size=18, bold=True)
        status.pack(anchor="w")
        self._button(top, "Reset", self._reset_keyboard).pack(side="right")
        picker = self._frame(top, "bg")
        picker.pack(side="right", padx=PADDING)
        for name in LAYOUTS:
            chosen = name == layout.name
            self._button(picker, name, lambda layout_name=name: self._set_keyboard_layout(layout_name), background="accent" if chosen else "panel",
                         foreground="accent_text" if chosen else "text", bold=chosen).pack(side="left")
        stage = self._frame(page, "bg")
        stage.pack(fill="both", expand=True)
        content = self._frame(stage, "bg")
        content.place(relx=0.5, rely=0.5, anchor="center")  # placed, not packed, so the keyboard's size never changes the stage's size and the keyboard stays in the middle
        board = tk.Frame(content, bg=self.colors["panel"], highlightthickness=2, highlightbackground=self.colors["border"], highlightcolor=self.colors["accent"], takefocus=True)
        board.pack()
        for key in layout.keys:
            label = tk.Label(board, text=key.label, **self._key_style(key))
            label.bind("<Button-1>", lambda _event: board.focus_set())
            self.key_labels[key.key_id] = label
        last_key = self._label(content, "Press any key", background="bg", foreground="muted")
        last_key.pack(pady=(PADDING, 0))
        not_pressed = self._label(content, "", background="bg", foreground="muted", justify="center")
        not_pressed.pack(pady=(4, 4))
        note = self._label(content, KEYBOARD_NOTE, background="bg", foreground="muted", size=9, justify="center")
        note.pack()
        board.bind("<KeyPress>", self._on_key_press)
        board.bind("<KeyRelease>", self._on_key_release)
        board.bind("<Button-1>", lambda _event: board.focus_set())
        stage.bind("<Configure>", self._on_keyboard_stage_resized)
        self.keyboard_ui = {"board": board, "status": status, "last": last_key, "missing": not_pressed, "note": note}
        self._apply_keyboard_size()
        self._update_keyboard_summary()

    # this method remembers the new size of the space the keyboard can use and resizes the keyboard to fit it (nothing happens if the size did not change)
    def _on_keyboard_stage_resized(self, event: tk.Event) -> None:
        size = (event.width, event.height)
        if size != self.keyboard_stage_size:
            self.keyboard_stage_size = size
            self._apply_keyboard_size()

    # this method sizes and positions every key for the current space, in place, so resizing the window never redraws the page or loses which keys were tested
    def _apply_keyboard_size(self) -> None:
        if not self.keyboard_ui:
            return
        layout = self.keyboard.layout
        self.key_unit = fit_key_unit(layout, *self.keyboard_stage_size)
        board_width = int(layout.width_units * self.key_unit) + 2 * KEY_PADDING
        self.keyboard_ui["board"].configure(width=board_width, height=layout.row_count * self.key_unit + 2 * KEY_PADDING)
        for key, row_number, left_edge in layout.positions():
            label = self.key_labels[key.key_id]
            label.place(x=KEY_PADDING + int(left_edge * self.key_unit), y=KEY_PADDING + row_number * self.key_unit,
                        width=int(key.width * self.key_unit) - KEY_GAP, height=int(key.height * self.key_unit) - KEY_GAP)
            label.configure(**self._key_style(key))  # the text grows and shrinks with the keys
        text_width = min(board_width, TEXT_MAX_WIDTH)
        self.keyboard_ui["missing"].configure(wraplength=text_width)
        self.keyboard_ui["note"].configure(wraplength=text_width)

    # this method switches to another keyboard layout and remembers it (keys already pressed stay tested where the new layout has the same key)
    def _set_keyboard_layout(self, name: str) -> None:
        self.keyboard.set_layout(LAYOUTS[name])
        self._remember("keyboard_layout", name)
        self._render_keyboard()
        self.keyboard_ui["board"].focus_set()

    # this method returns the colors and font a key has right now: lit while held, green once tested, plain otherwise, dimmed if it cannot be detected
    def _key_style(self, key: KeyDef) -> Dict[str, object]:
        if not key.detectable:
            background, foreground = "panel", "muted"
        elif key.key_id in self.keyboard.held_ids:
            background, foreground = "accent", "accent_text"
        elif key.key_id in self.keyboard.pressed_ids:
            background, foreground = "pass", "on_status"
        else:
            background, foreground = "bg", "text"
        weight = "bold" if key.key_id in self.keyboard.pressed_ids else "normal"
        return {"bg": self.colors[background], "fg": self.colors[foreground], "font": (FONT_FAMILY, key_font_size(self.key_unit), weight)}

    # this method recolors one key in place, so pressing keys never redraws the whole page
    def _paint_key(self, key_id: str) -> None:
        label = self.key_labels.get(key_id)
        if label is not None and label.winfo_exists():
            label.configure(**self._key_style(self.keyboard.layout.keys_by_id[key_id]))

    # this method updates the "N of M keys tested" heading and the list of keys not pressed yet
    def _update_keyboard_summary(self) -> None:
        if not self.keyboard_ui:
            return
        tested = len(self.keyboard.pressed_ids)
        names = self.keyboard.untested_names()
        self.keyboard_ui["status"].configure(text=f"{tested} of {self.keyboard.layout.total_keys} keys tested")
        if tested == 0:
            text, color_key = KEYBOARD_START_HINT, "muted"
        elif not names:
            text, color_key = "All keys tested. Every key on this keyboard responded." + (" The checklist item was marked Pass." if self.keyboard_auto_marked else ""), "pass"
        else:
            text, color_key = f"Not pressed yet ({len(names)}): " + ", ".join(names), "muted"
        if self.keyboard.unknown_keysyms:
            text += "\nOther keys detected: " + ", ".join(self.keyboard.unknown_keysyms)
        self.keyboard_ui["missing"].configure(text=text, fg=self.colors[color_key])

    # this method handles a key going down on the keyboard test: it lights the key, and "break" stops Tk from also acting on it (Tab moving focus, Space pressing a button)
    def _on_key_press(self, event: tk.Event) -> str:
        key_id = self.keyboard.press(event.keysym)
        self.keyboard_ui["last"].configure(text=f"Last key: {event.keysym} (code {event.keycode})")
        if key_id is not None:
            self._paint_key(key_id)
        self._update_keyboard_summary()
        self._apply_keyboard_auto_pass()
        return "break"

    # this method handles a key coming back up: it stops glowing and stays green because it has been tested
    def _on_key_release(self, event: tk.Event) -> str:
        key_id = self.keyboard.release(event.keysym)
        if key_id is not None:
            self._paint_key(key_id)
        return "break"

    # this method marks the checklist item "Every key types correctly" as Pass once every key is tested, if the setting is on and the item has not been rated yet (a Fair or Fail you chose is never changed)
    def _apply_keyboard_auto_pass(self) -> None:
        result = self.keyboard.result()
        if self.settings.keyboard_auto_pass and 0 < result.total <= result.tested and self.check_vars["keys"].get() == NOT_CHECKED:
            self.check_vars["keys"].set(PASS)
            self.keyboard_auto_marked = True
            self._update_keyboard_summary()

    # this method clears the keyboard test and starts again
    def _reset_keyboard(self) -> None:
        self.keyboard.reset()
        self.keyboard_auto_marked = False
        self._render_keyboard()
        self.keyboard_ui["board"].focus_set()

    # this method makes a muted small text that re-wraps when the window width changes (used for hints on the Settings tab)
    def _wrapping_label(self, parent: tk.Frame, text: str) -> tk.Label:
        label = self._label(parent, text, foreground="muted", size=9, justify="left", anchor="w", wraplength=self.settings_wrap)
        self.settings_wrap_labels.append(label)
        return label

    # this method builds the Settings scrollbar with thumb movement applied when the mouse is released
    def _settings_scrollbar(self, parent: tk.Misc, canvas: tk.Canvas) -> tk.Scrollbar:
        pending_fraction: Optional[float] = None

        # this function previews thumb movement while keeping arrow and track scrolling immediate
        def scroll_settings(*arguments: str) -> None:
            nonlocal pending_fraction
            if arguments[0] == "moveto":
                first, last = canvas.yview()
                page_fraction = last - first
                pending_fraction = max(0.0, min(float(arguments[1]), 1.0 - page_fraction))
                scrollbar.set(pending_fraction, pending_fraction + page_fraction)
                return
            pending_fraction = None
            canvas.yview(*arguments)

        # this function moves the Settings page to the final thumb position when the mouse is released
        def finish_settings_scroll(_event: tk.Event) -> None:
            nonlocal pending_fraction
            if pending_fraction is not None:
                canvas.yview_moveto(pending_fraction)
                pending_fraction = None

        scrollbar = tk.Scrollbar(parent, orient="vertical", command=scroll_settings)
        scrollbar.bind("<ButtonRelease-1>", finish_settings_scroll, add="+")
        return scrollbar

    # this method draws responsive Settings cards with scrollbar thumb movement applied on release
    def _render_settings(self) -> None:
        if self.settings_canvas is not None and self.settings_canvas.winfo_exists():
            self.settings_scroll = self.settings_canvas.yview()[0]  # read the scroll position before the old canvas is destroyed below
        page = self._clear(self.pages["Settings"])
        canvas = tk.Canvas(page, bg=self.colors["bg"], highlightthickness=0)
        scrollbar = self._settings_scrollbar(page, canvas)
        content = self._frame(canvas, "bg")
        window_id = canvas.create_window((PAGE_PADDING, PAGE_PADDING), window=content, anchor="nw")
        content.bind("<Configure>", lambda _event: self._update_settings_scrollregion(canvas))
        canvas.bind("<Configure>", lambda event: self._on_settings_resized(canvas, window_id, event))
        canvas.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side="right", fill="y")
        canvas.pack(side="left", fill="both", expand=True)
        self.settings_canvas = canvas
        self.settings_content = content
        self.settings_columns = [self._frame(content, "bg") for _ in range(DEFAULT_COLUMNS)]
        self.settings_wrap_labels = []
        self.settings_text_vars = {}
        settings = self.settings
        cards = self.settings_cards = {}
        cards["listing"] = self._settings_card(content, "LISTING")
        self._settings_text_row(cards["listing"], "listing_notes", "Default notes", "Added to every new listing, for example Charger included. It can still be changed on the Listing tab.")
        cards["seller"] = self._settings_card(content, "SELLER DETAILS")
        self._wrapping_label(cards["seller"], "Added to the end of every listing; only the fields you fill in appear. They are stored in the settings file on this PC, so type them at home and use clean mode on other people's PCs.").pack(anchor="w", padx=PADDING)
        for name, title in (("seller_name", "Your name or shop"), ("seller_meetup", "Meet-up place"), ("seller_contact", "Contact (phone or Messenger)"),
                            ("seller_payment", "Payment (COD, GCash...)"), ("seller_warranty", "Warranty")):
            self._settings_text_row(cards["seller"], name, title, "")
        cards["keyboard"] = self._settings_card(content, "KEYBOARD TEST")
        self._segmented(self._settings_row(cards["keyboard"], "Checklist", "When every key has been tested, mark the checklist item Every key types correctly as Pass by itself. A Fair or Fail you chose is never changed."),
                        ("Manual", "Automatic"), "Automatic" if settings.keyboard_auto_pass else "Manual", lambda value: self._set_setting("keyboard_auto_pass", value == "Automatic"))
        cards["privacy"] = self._settings_card(content, "PRIVACY")
        self._segmented(self._settings_row(cards["privacy"], "Serial number in saved reports", "Leave it out if you share reports. It still shows on screen and is never put in listings."),
                        ("Include", "Leave out"), "Leave out" if settings.hide_serial else "Include", lambda value: self._set_setting("hide_serial", value == "Leave out"))
        cards["scan"] = self._settings_card(content, "SCAN")
        self._segmented(self._settings_row(cards["scan"], "Scan on open", "Start scanning as soon as Argus opens."),
                        ("Off", "On"), "On" if settings.auto_scan_on_open else "Off", lambda value: self._set_setting("auto_scan_on_open", value == "On"))
        self._segmented(self._settings_row(cards["scan"], "Battery report", "When a scan finds no battery reading, make the Windows battery report by itself (Windows only)."),
                        ("Manual", "Automatic"), "Automatic" if settings.auto_battery_report else "Manual", lambda value: self._set_setting("auto_battery_report", value == "Automatic"))
        cards["backup"] = self._settings_card(content, "BACKUP")
        self._wrapping_label(cards["backup"], "Save your settings to a file (for example on your USB) or load them on another PC. The file contains your seller details, so keep it private.").pack(anchor="w", padx=PADDING)
        buttons = self._frame(cards["backup"])
        buttons.pack(anchor="w", padx=PADDING, pady=(8, PADDING))
        self._button(buttons, "Export settings", self._export_settings).pack(side="left", padx=(0, 6))
        self._button(buttons, "Import settings", self._import_settings).pack(side="left")
        cards["about"] = about = self._settings_card(content, "ABOUT")
        self._label(about, f"Argus {APP_VERSION}", bold=True, size=12).pack(anchor="w", padx=PADDING)
        where = "Clean mode is on, so settings are not read or saved on this computer." if self.clean_mode else f"Settings are saved in {self.settings_file}."
        self._wrapping_label(about, "Checks laptops and PCs before you buy or sell. It works fully offline and never connects to the internet by itself; the coffee button only opens your web browser when you click it.\n"
                             + where + " Clean mode (start_argus_clean.bat, or Argus.exe --clean) reads and saves nothing, for use on other people's PCs. Scan results and serial numbers are never stored.").pack(anchor="w", padx=PADDING, pady=(4, 6))
        self._label(about, "Support Argus", bold=True).pack(anchor="w", padx=PADDING)
        self._wrapping_label(about, SUPPORT_MESSAGE).pack(anchor="w", padx=PADDING, pady=(2, 4))
        self._button(about, "Buy me a coffee", self._open_support_page, background="accent", foreground="accent_text", bold=True).pack(anchor="w", padx=PADDING, pady=(0, 8))
        message = self._wrapping_label(about, self.settings_message or "Changes are saved automatically.")
        message.pack(anchor="w", padx=PADDING)
        self.settings_ui = {"message": message}
        self._button(about, "Reset all settings", self._reset_settings).pack(anchor="w", padx=PADDING, pady=(8, PADDING))
        tk.Frame(content, height=PAGE_PADDING, bg=self.colors["bg"]).grid(row=1, column=0, columnspan=DEFAULT_COLUMNS)
        self._arrange_settings()
        canvas.after(50, lambda: self._restore_settings_scroll(canvas))  # wait until the layout has its size

    # this method puts the settings page back at its saved scroll position, unless a newer redraw has already replaced this canvas
    def _restore_settings_scroll(self, canvas: tk.Canvas) -> None:
        if canvas.winfo_exists():
            canvas.yview_moveto(self.settings_scroll)

    # this method rearranges Settings cards on width changes and updates scroll limits without interrupting typing
    def _on_settings_resized(self, canvas: tk.Canvas, window_id: int, event: tk.Event) -> None:
        usable = max(1, event.width - 2 * PAGE_PADDING)
        canvas.itemconfigure(window_id, width=usable)
        if usable != self.settings_width:
            self.settings_width = usable
            self._arrange_settings()
        self._update_settings_scrollregion(canvas)

    # this method updates Settings scroll limits only when the padded content or visible area changes
    def _update_settings_scrollregion(self, canvas: tk.Canvas) -> None:
        bounds = canvas.bbox("all")
        if bounds is None:
            return
        scrollregion = (
            0, 0,
            max(canvas.winfo_width(), bounds[2] + PAGE_PADDING),
            max(canvas.winfo_height(), bounds[3] + PAGE_PADDING),
        )
        if canvas.cget("scrollregion") != " ".join(map(str, scrollregion)):
            canvas.configure(scrollregion=scrollregion)

    # this method puts every settings card into one, two or three columns for the current width, and re-wraps the hint texts to fit
    def _arrange_settings(self) -> None:
        if not self.settings_columns or not self.settings_cards:
            return
        count = self.settings_column_count = column_count(self.settings_width)
        for index, frame in enumerate(self.settings_columns):
            if index < count:
                frame.grid(row=0, column=index, sticky="new", padx=(0 if index == 0 else PADDING // 2, 0 if index == count - 1 else PADDING // 2))
                self.settings_content.columnconfigure(index, weight=1, uniform="settings")
            else:
                frame.grid_forget()
                self.settings_content.columnconfigure(index, weight=0, uniform="")
        self.settings_card_columns = {}
        for index, keys in enumerate(CARD_PLANS[count]):
            for key in keys:
                card = self.settings_cards[key]
                card.pack_forget()
                card.pack(in_=self.settings_columns[index], fill="x", pady=(0, PADDING * 2))
                self.settings_card_columns[key] = index
        self.settings_wrap = wrap_width(self.settings_width, count) if self.settings_width else SETTINGS_WRAP
        for label in self.settings_wrap_labels:
            label.configure(wraplength=self.settings_wrap)

    # this method opens the Buy me a coffee page in the user's web browser (only when the button is clicked), or shows the address when no browser could be opened
    def _open_support_page(self) -> None:
        try:
            opened = webbrowser.open(SUPPORT_URL)
        except webbrowser.Error:
            opened = False
        if not opened:
            messagebox.showinfo("Support Argus", f"Argus could not open your web browser. You can visit this address yourself:\n{SUPPORT_URL}")

    # this method adds a one-line text box for a text setting (default notes or a seller detail), saved a moment after the typing stops
    def _settings_text_row(self, card: tk.Frame, name: str, title: str, hint: str) -> None:
        controls = self._settings_row(card, title, hint)
        variable = tk.StringVar(value=getattr(self.settings, name))
        variable.trace_add("write", lambda *_arguments: self._on_text_setting_changed(name, variable.get()))
        self.settings_text_vars[name] = variable
        self._entry(controls, variable).pack(fill="x", ipady=5)

    # this method makes a titled card for one group of settings and returns it; the card is placed later, by _arrange_settings, depending on the window width
    def _settings_card(self, parent: tk.Frame, title: str) -> tk.Frame:
        card = self._frame(parent)
        self._label(card, title, foreground="muted", size=9, bold=True).pack(anchor="w", padx=PADDING, pady=(PADDING, 2))
        return card

    # this method adds one setting to a card (its name and hint) and returns the empty frame where its control goes
    def _settings_row(self, card: tk.Frame, title: str, hint: str) -> tk.Frame:
        self._label(card, title, bold=True).pack(anchor="w", padx=PADDING, pady=(6, 0))
        if hint:
            self._wrapping_label(card, hint).pack(anchor="w", padx=PADDING)
        controls = self._frame(card)
        controls.pack(fill="x", padx=PADDING, pady=(4, PADDING))
        return controls

    # this method draws a row of buttons where exactly one choice is highlighted, and calls on_pick with the choice that is clicked
    def _segmented(self, parent: tk.Frame, options: Sequence[str], current: str, on_pick: Callable[[str], None]) -> None:
        for option in options:
            chosen = option == current
            self._button(parent, option, lambda picked=option: on_pick(picked), background="accent" if chosen else "bg", foreground="accent_text" if chosen else "text",
                         bold=chosen).pack(side="left")

    # this method changes one setting that lives on the Settings tab, applies it right away, saves it, and redraws the window so every tab shows it
    def _set_setting(self, name: str, value: object) -> None:
        setattr(self.settings, name, value)
        self._save_settings_now()
        self._build_ui()

    # this method remembers a choice made on another tab (theme, keyboard layout or listing language) so Argus opens with it next time
    def _remember(self, name: str, value: str) -> None:
        setattr(self.settings, name, value)
        self._save_settings_now()

    # this method takes a text setting (default notes or a seller detail) as it is typed: it is used straight away and saved a moment after the typing stops
    def _on_text_setting_changed(self, name: str, text: str) -> None:
        setattr(self.settings, name, text[:TEXT_SETTINGS[name]])
        if name == "listing_notes":
            self.notes_var.set(self.settings.listing_notes)
        else:
            self._refresh_listing()
        if self.settings_save_job is not None:
            self.root.after_cancel(self.settings_save_job)
        self.settings_save_job = self.root.after(SETTINGS_SAVE_DELAY_MS, self._save_settings_now)

    # this method saves the settings file now and shows the result on the Settings tab without redrawing it
    def _save_settings_now(self) -> None:
        if self.settings_save_job is not None:
            self.root.after_cancel(self.settings_save_job)
            self.settings_save_job = None
        if self.clean_mode:
            self._show_settings_message(CLEAN_MODE_MESSAGE)
        else:
            self._show_settings_message(save_settings(self.settings, self.settings_file) or f"Saved to {self.settings_file}")

    # this method shows a message on the Settings tab (the card is not redrawn, so typing in a box is not interrupted)
    def _show_settings_message(self, text: str) -> None:
        self.settings_message = text
        message = self.settings_ui.get("message")
        if message is not None and message.winfo_exists():
            message.configure(text=text)

    # this method makes the given settings the current ones: applies them to the window now, saves them, and redraws everything
    def _apply_settings(self, settings: Settings) -> None:
        self.settings = settings
        self.theme_name = settings.theme
        self.keyboard.set_layout(LAYOUTS[settings.keyboard_layout])
        self.language_var.set(settings.listing_language)
        self.notes_var.set(settings.listing_notes)
        self._save_settings_now()
        self._build_ui()

    # this method puts every setting back to its default, applies that now and saves it
    def _reset_settings(self) -> None:
        self._apply_settings(Settings())

    # this method saves a copy of the settings to a file the user chooses, for example on a USB drive
    def _export_settings(self) -> None:
        path = filedialog.asksaveasfilename(defaultextension=".json", initialfile="argus_settings.json", filetypes=[("Settings file", "*.json")])
        if path:
            self._show_settings_message(save_settings(self.settings, path) or f"Exported to {path}")

    # this method loads settings from a file the user chooses; wrong or missing values are replaced by defaults, and an unreadable file changes nothing
    def _import_settings(self) -> None:
        path = filedialog.askopenfilename(filetypes=[("Settings file", "*.json")])
        if not path:
            return
        imported, warning = load_settings(path)
        if warning:
            messagebox.showerror("Import settings", warning)
            return
        self._apply_settings(imported)
        self._show_settings_message(f"Imported from {path}")

    # this method is called once the window is open: it starts the scan by itself when the Scan on open setting is on
    def on_window_ready(self) -> None:
        if self.settings.auto_scan_on_open:
            self._start_scan()

    # this method draws the Listing tab: language, price and notes on the left, the live ad preview on the right
    def _render_listing(self) -> None:
        page = self._clear(self.pages["Listing"])
        body = self._frame(page, "bg")
        body.pack(fill="both", expand=True, padx=PAGE_PADDING, pady=PAGE_PADDING)
        controls = self._frame(body, "bg")
        controls.pack(side="left", fill="y", padx=(0, PAGE_PADDING))
        self._label(controls, "LANGUAGE", background="bg", foreground="muted", size=9, bold=True).pack(anchor="w")
        language_row = self._frame(controls, "bg")
        language_row.pack(fill="x", pady=(2, PADDING))
        for language in LANGUAGES:
            chosen = self.language_var.get() == language
            self._button(language_row, language, lambda name=language: self._set_language(name), background="accent" if chosen else "panel",
                         foreground="accent_text" if chosen else "text", bold=chosen).pack(side="left", expand=True, fill="x")
        self._label(controls, "PRICE (PHP)", background="bg", foreground="muted", size=9, bold=True).pack(anchor="w")
        self._entry(controls, self.price_var, 16).pack(fill="x", ipady=5, pady=(2, PADDING))
        self._label(controls, "EXTRA NOTES", background="bg", foreground="muted", size=9, bold=True).pack(anchor="w")
        self._entry(controls, self.notes_var).pack(fill="x", ipady=5, pady=(2, PADDING))
        summary = summarize(self._checklist_results())
        self._label(controls, "FROM YOUR CHECKLIST", background="bg", foreground="muted", size=9, bold=True).pack(anchor="w")
        chips = self._frame(controls, "bg")
        chips.pack(anchor="w", pady=(2, PADDING))
        for number, name, color_key in ((summary.passed_count, "Pass", "pass"), (len(summary.fair), "Fair", "fair"), (len(summary.failed), "Fail", "fail")):
            self._label(chips, f"{number} {name}", foreground=color_key, bold=True).pack(side="left", padx=(0, 6), ipadx=6, ipady=2)
        self._button(controls, "Copy listing", self._copy_listing, background="accent", foreground="accent_text", bold=True).pack(side="bottom", fill="x", ipady=6)
        preview = tk.Text(body, wrap="word", bg=self.colors["panel"], fg=self.colors["text"], insertbackground=self.colors["text"], relief="flat",
                          highlightthickness=1, highlightbackground=self.colors["border"], font=(MONO_FAMILY, 11), padx=PAGE_PADDING, pady=PAGE_PADDING)
        preview.pack(side="left", fill="both", expand=True)
        self.listing_text = preview
        self._refresh_listing()

    # this method sets the listing language, remembers it for next time, and redraws the Listing tab so the language buttons show the choice
    def _set_language(self, language: str) -> None:
        self.language_var.set(language)
        self._remember("listing_language", language)
        self._render_listing()

    # this method refreshes the listing preview whenever the price or notes text changes
    def _on_listing_input_changed(self, *_arguments) -> None:
        self._refresh_listing()

    # this method gathers the seller details from the settings, for the end of the listing
    def _seller_details(self) -> SellerDetails:
        settings = self.settings
        return SellerDetails(settings.seller_name, settings.seller_meetup, settings.seller_contact, settings.seller_payment, settings.seller_warranty)

    # this method rebuilds the listing preview from the latest scan, checklist, language, price and notes (or shows a hint why it cannot)
    def _refresh_listing(self) -> None:
        if self.listing_text is None or not self.listing_text.winfo_exists():
            return
        self.listing_ready = ""
        if self.report is None:
            text = "Run a scan first. The listing is built from the scan and your checklist."
        else:
            try:
                price = parse_price(self.price_var.get())
            except ValueError as error:
                text = str(error)
            else:
                text = build_listing(self.report, summarize(self._checklist_results()), price, self.language_var.get(), self.notes_var.get(), self.keyboard.result(), self._seller_details())
                self.listing_ready = text
        self.listing_text.delete("1.0", "end")
        self.listing_text.insert("1.0", text)

    # this method copies the finished listing to the clipboard so it can be pasted into a post
    def _copy_listing(self) -> None:
        if not self.listing_ready:
            messagebox.showinfo("Nothing to copy", "Run a scan and enter a price first.")
            return
        self.root.clipboard_clear()
        self.root.clipboard_append(self.listing_text.get("1.0", "end").strip())


# this function creates the window and starts the program's event loop; clean_mode reads and saves no settings on this computer
def run(clean_mode: bool = False) -> None:
    set_taskbar_identity()  # must happen before the window exists, so Windows shows Argus's own taskbar icon
    root = tk.Tk()
    set_window_icon(root)
    app = ArgusApp(root, clean_mode=clean_mode)
    root.after(AUTO_SCAN_DELAY_MS, app.on_window_ready)
    root.mainloop()

"""
HotWheels Radar Discord Bot - Live Terminal Dashboard & Cockpit v2.0
Schlanke, animierte Terminal-Benutzeroberfläche im modernen Hot Wheels Racing Look.
Mit interaktivem Sammlungs-Explorer, In-Terminal Auto-Bearbeitung, Blitz-Suche,
Audio-Alarm für Treasure Hunts, CSV-Schnellexport und flexiblen Telemetrie-Karten.
Verbraucht im Terminal nur ca. 25-35 MB RAM (spart über 1 GB gegenüber der IDE).
"""
import os
import sys
import re
import math
import asyncio
import time
import shutil
from datetime import datetime
from collections import deque
import database as db

# ANSI-Aktivierung auf Windows
if sys.platform == "win32":
    os.system("")
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

# ==========================================
# ANSI-FARBEN & DESIGN-THEME
# ==========================================
RESET = "\033[0m"
BOLD = "\033[1m"
DIM = "\033[2m"
ITALIC = "\033[3m"
UNDERLINE = "\033[4m"

# Hot Wheels Flame Palette
FLAME_DEEP = "\033[38;5;202m"
FLAME_ORANGE = "\033[38;5;208m"
FLAME_LIGHT = "\033[38;5;214m"
GOLD = "\033[38;5;220m"
YELLOW = "\033[38;5;226m"
RED = "\033[38;5;196m"
CYAN = "\033[38;5;51m"
BLUE = "\033[38;5;39m"
PURPLE = "\033[38;5;177m"
GREEN = "\033[38;5;82m"
WHITE = "\033[97m"
GRAY = "\033[38;5;246m"
DARK_GRAY = "\033[38;5;239m"
BORDER = "\033[38;5;241m"

# Cursor & Screen Steuerung
CLEAR_SCREEN = "\033[2J\033[H"
CLEAR_LINE = "\033[K"
HIDE_CURSOR = "\033[?25l"
SHOW_CURSOR = "\033[?25h"


def strip_ansi(text: str) -> str:
    """Entfernt alle ANSI-Farbcodes aus einem Text."""
    return re.sub(r'\033\[[0-9;]*[a-zA-Z]', '', text)


def visual_len(text: str) -> int:
    """Berechnet die tatsächliche optische Anzeigebreite im Terminal (inkl. Emojis)."""
    clean = strip_ansi(text).replace('\ufe0f', '')
    width = 0
    for ch in clean:
        code = ord(ch)
        if (0x1F300 <= code <= 0x1F9FF) or (0x2600 <= code <= 0x27BF) or (0x2B50 <= code <= 0x2B55) or (0x1FA00 <= code <= 0x1FAFF):
            width += 2
        elif (0x1100 <= code <= 0x115F) or (0x2E80 <= code <= 0xA4CF) or (0xAC00 <= code <= 0xD7A3) or (0xF900 <= code <= 0xFAFF) or (0xFE10 <= code <= 0xFE19) or (0xFE30 <= code <= 0xFE6F) or (0xFF00 <= code <= 0xFF60) or (0xFFE0 <= code <= 0xFFE6):
            width += 2
        else:
            width += 1
    return width


def pad_line(text: str, target_width: int) -> str:
    """Füllt eine formatierte Zeile sauber auf die Zielbreite auf, ohne Boxen zu verzerren."""
    cur = visual_len(text)
    if cur < target_width:
        return text + (" " * (target_width - cur))
    elif cur > target_width:
        clean = strip_ansi(text)
        diff = cur - target_width
        if len(clean) > diff + 3:
            return clean[:-(diff + 3)] + "..." + RESET
        return clean[:target_width] + RESET
    return text


def render_card(title: str, lines: list[str], width: int = 74, title_color: str = FLAME_ORANGE, border_color: str = BORDER) -> list[str]:
    """Rendert eine moderne abgerundete Infokarte mit Titel und Rahmen."""
    res = []
    clean_t = strip_ansi(title)
    if clean_t:
        t_segment = f" {title_color}{title}{RESET}{border_color} "
        t_len = visual_len(title) + 2
        rem = max(0, width - 5 - t_len)
        res.append(f"{border_color}╭─┤{t_segment}├{'─' * rem}╮{RESET}")
    else:
        res.append(f"{border_color}╭{'─' * (width - 2)}╮{RESET}")

    inner_w = width - 4
    for line in lines:
        padded = pad_line(line, inner_w)
        res.append(f"{border_color}│ {RESET}{padded}{border_color} │{RESET}")

    res.append(f"{border_color}╰{'─' * (width - 2)}╯{RESET}")
    return res


def get_banner() -> list[str]:
    """Erzeugt das kompakte, zweifarbige Hot Wheels Flame-Banner (max 74 Zeichen)."""
    return [
        f"{FLAME_DEEP}  🔥   _   _       _  __          ___               _       ____      🔥  {RESET}",
        f"{FLAME_ORANGE}      | | | | ___ | |_\\ \\        / / |__   ___  ___| |___  |  _ \\ __ _    {RESET}",
        f"{FLAME_LIGHT}      | |_| |/ _ \\| __|\\ \\  /\\  / /| '_ \\ / _ \\/ _ \\ / __| | |_) / _` |   {RESET}",
        f"{GOLD}      |  _  | (_) | |_  \\ \\/  \\/ / | | | |  __/  __/ \\__ \\ |  _ < (_| |   {RESET}",
        f"{YELLOW}      |_| |_|\\___/ \\__|  \\__/ \\__/  |_| |_|\\___|\\___|_|___/ |_| \\_\\__,_|   {RESET}"
    ]


class HotWheelsTerminalDashboard:
    def __init__(self, bot):
        self.bot = bot
        self.is_running = False
        self.log_history = deque(maxlen=60)
        self.start_time = time.time()
        
        # Letzter Scan
        self.last_car_name = "Noch keine Analyse"
        self.last_car_hunt = "none"
        self.last_car_brand = "Hot Wheels"
        self.last_car_color = ""
        self.last_car_series = ""
        self.last_car_time = ""
        self.last_scan_timestamp = None
        self.total_scans = 0

        # Dashboard-Zustände & QoL Features
        self.mode = "dashboard"  # "dashboard", "collection", "wishlist", "search", "help", "edit"
        self.is_paused = False
        self.sound_enabled = True
        self.expanded_logs = False
        self.pulse_state = False
        self.collection_page = 0
        self.search_query = ""

        # In-Terminal Editor State
        self.edit_stage = "enter_id"  # "enter_id", "fields"
        self.edit_id_buffer = ""
        self.edit_car = None
        self.edit_fields = []
        self.edit_field_idx = 0
        self.edit_buffer = ""
        self.edit_new_data = {}

        self._task = None
        self._kb_task = None

    def log(self, message: str, category: str = "INFO"):
        """Fügt einen Eintrag zum Live-Log hinzu und formatiert Kategorie-Badges."""
        now = datetime.now().strftime("%H:%M:%S")
        cat_colors = {
            "SCAN": FLAME_ORANGE,
            "HUNT": GOLD,
            "TH": RED,
            "BUY": GREEN,
            "DUP": CYAN,
            "ERR": RED,
            "INFO": WHITE,
            "CMD": PURPLE
        }
        color = cat_colors.get(category, WHITE)
        entry = f"{GRAY}[{now}]{RESET} {color}[{category:<4}]{RESET} {message}"
        self.log_history.append(entry)

        if not self.is_running:
            print(f"[{now}] [{category}] {message}", flush=True)

    def trigger_update(self, message: str = "", category: str = "INFO"):
        """Erzwingt eine sofortige Neuzeichnung des Dashboards und loggt optional ein Ereignis."""
        if message:
            self.log(message, category=category)
        if self.is_running and not self.is_paused:
            self._draw_screen()

    def update_last_scan(self, model_name: str, hunt_status: str, brand: str = "Hot Wheels", color: str = "", series: str = ""):
        """Aktualisiert die Telemetriedaten des zuletzt gescannten Autos."""
        self.last_car_name = model_name
        self.last_car_hunt = hunt_status
        self.last_car_brand = brand or "Hot Wheels"
        self.last_car_color = color or ""
        self.last_car_series = series or ""
        self.last_car_time = datetime.now().strftime("%H:%M:%S")
        self.last_scan_timestamp = time.time()
        self.total_scans += 1

        if hunt_status in ("treasure_hunt", "super_treasure_hunt", "super_chase"):
            self.trigger_alert_beep()

        if self.is_running and not self.is_paused:
            self._draw_screen()

    def trigger_alert_beep(self):
        """Spielt einen kurzen, prägnanten Piepton bei seltenen Funden ab."""
        if not self.sound_enabled:
            return
        try:
            if sys.platform == "win32":
                import winsound
                winsound.Beep(988, 120)
                winsound.Beep(1318, 200)
            else:
                sys.stdout.write('\a')
                sys.stdout.flush()
        except Exception:
            pass

    def update_console_title(self, text: str):
        """Setzt den Fenstertitel im Terminal dynamisch."""
        if sys.platform == "win32":
            try:
                import ctypes
                ctypes.windll.kernel32.SetConsoleTitleW(text)
            except Exception:
                pass
        else:
            sys.stdout.write(f"\033]0;{text}\007")
            sys.stdout.flush()

    def get_process_memory(self) -> float:
        """Gibt den RAM-Verbrauch des Prozesses in MB zurück."""
        try:
            import psutil
            process = psutil.Process(os.getpid())
            return process.memory_info().rss / (1024 * 1024)
        except Exception:
            pass

        if sys.platform == "win32":
            try:
                import ctypes
                from ctypes import wintypes
                class PROCESS_MEMORY_COUNTERS(ctypes.Structure):
                    _fields_ = [
                        ('cb', wintypes.DWORD),
                        ('PageFaultCount', wintypes.DWORD),
                        ('PeakWorkingSetSize', ctypes.c_size_t),
                        ('WorkingSetSize', ctypes.c_size_t),
                        ('QuotaPeakPagedPoolUsage', ctypes.c_size_t),
                        ('QuotaPagedPoolUsage', ctypes.c_size_t),
                        ('QuotaPeakNonPagedPoolUsage', ctypes.c_size_t),
                        ('QuotaNonPagedPoolUsage', ctypes.c_size_t),
                        ('PagefileUsage', ctypes.c_size_t),
                        ('PeakPagefileUsage', ctypes.c_size_t),
                    ]
                counters = PROCESS_MEMORY_COUNTERS()
                counters.cb = ctypes.sizeof(PROCESS_MEMORY_COUNTERS)
                ctypes.windll.psapi.GetProcessMemoryInfo(ctypes.windll.kernel32.GetCurrentProcess(), ctypes.byref(counters), counters.cb)
                return counters.WorkingSetSize / (1024 * 1024)
            except Exception:
                pass
        else:
            try:
                with open("/proc/self/statm", "r", encoding="utf-8") as f:
                    pages = int(f.read().split()[1])
                return (pages * os.sysconf("SC_PAGE_SIZE")) / (1024 * 1024)
            except Exception:
                try:
                    import resource
                    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0
                except Exception:
                    pass
        return 28.5

    def export_csv_action(self):
        """Exportiert die aktuelle Datenbank sofort als CSV-Datei."""
        try:
            csv_data = db.export_collection_csv()
            out_path = os.path.join(os.path.dirname(__file__), "hotwheels_sammlung.csv")
            with open(out_path, "w", encoding="utf-8-sig") as f:
                f.write(csv_data)
            stats = db.get_stats()
            self.log(f"✅ Sammlung ({stats['total']} Autos) exportiert nach: hotwheels_sammlung.csv", category="INFO")
            if self.sound_enabled and sys.platform == "win32":
                try:
                    import winsound
                    winsound.Beep(1000, 100)
                except Exception:
                    pass
        except Exception as e:
            self.log(f"Fehler beim CSV-Export: {e}", category="ERR")

    def simulate_test_scan(self):
        """Simuliert eine Test-Erkennung für Diagnose & Terminal-Showcase."""
        test_models = [
            ("Porsche 911 GT3 RS", "super_treasure_hunt", "Hot Wheels", "Spectraflame Blau", "HW Exotics"),
            ("Nissan Skyline GT-R (R34)", "treasure_hunt", "Hot Wheels", "Candy Red", "HW J-Imports"),
            ("Audi RS6 Avant", "none", "Matchbox", "Nardograu", "MBX Wagons"),
            ("Mazda 787B Renndekor", "super_chase", "Hot Wheels", "Orange/Grün", "Car Culture"),
        ]
        import random
        model, hunt, brand, col, ser = random.choice(test_models)
        self.update_last_scan(model, hunt, brand=brand, color=col, series=ser)
        self.log(f"Test-Erkennung simuliert: {brand} {model} [{hunt}]", category="SCAN")
        if hunt != "none":
            self.log(f"ALARM: Seltenes Sammler-Modell ({hunt.upper()}) entdeckt!", category="HUNT")

    def start(self):
        """Startet den Dashboard-Render-Loop zuverlässig in jeder Terminal-Umgebung."""
        if self.is_running:
            return
        if os.environ.get("HOTWHEELS_HEADLESS") == "1" or not sys.stdout.isatty():
            print("[INFO] HotWheels Terminal läuft im Headless-Logging-Modus.", flush=True)
            return

        self.is_running = True

        try:
            if sys.platform == "win32":
                os.system("cls")
            sys.stdout.write(HIDE_CURSOR)
            sys.stdout.write(CLEAR_SCREEN)
            sys.stdout.flush()
        except Exception:
            pass

        self._task = asyncio.create_task(self._render_loop())
        if sys.platform == "win32":
            self._kb_task = asyncio.create_task(self._keyboard_loop())

    def stop(self):
        """Stoppt das Dashboard sauber und stellt den Cursor wieder her."""
        self.is_running = False
        if self._task and not self._task.done():
            self._task.cancel()
        if self._kb_task and not self._kb_task.done():
            self._kb_task.cancel()
        try:
            sys.stdout.write(SHOW_CURSOR)
            sys.stdout.write("\n\n" + RESET)
            sys.stdout.flush()
        except Exception:
            pass

    async def _render_loop(self):
        while self.is_running:
            try:
                if not self.is_paused:
                    self.pulse_state = not self.pulse_state
                    self._draw_screen()
            except Exception:
                pass

            await asyncio.sleep(0.9)

    def _draw_screen(self):
        """Erstellt den gesamten Bildschirmpuffer je nach aktuellem Anzeigemodus."""
        term = shutil.get_terminal_size((80, 24))
        term_cols = max(60, term.columns)
        term_lines = max(20, term.lines)
        box_w = max(60, min(76, term_cols - 4))

        output = []
        output.extend(get_banner())

        # Header-Titel & Version
        title_line = pad_line(f"  🏁 {BOLD}{WHITE}HOT WHEELS & DIECAST RADAR • TERMINAL COCKPIT v2.0{RESET}", box_w)
        output.append(title_line)

        # Modus-Verzweigung
        if self.mode == "collection":
            output.extend(self._render_collection_view(box_w, term_lines))
        elif self.mode == "wishlist":
            output.extend(self._render_wishlist_view(box_w, term_lines))
        elif self.mode == "search":
            output.extend(self._render_search_view(box_w, term_lines))
        elif self.mode == "edit":
            output.extend(self._render_edit_view(box_w, term_lines))
        elif self.mode == "help":
            output.extend(self._render_help_view(box_w, term_lines))
        else:
            output.extend(self._render_dashboard_view(box_w, term_lines))

        # Schnelltasten-Statusleiste unten (zweizeilig, umbruchsicher)
        output.extend(self._render_bottom_bar(box_w))

        # Puffer zeilenweise mit Line-Clear (\033[2K) zeichnen und unten mit \033[J bereinigen
        buf = ["\033[H"]
        for line in output:
            buf.append(f"\033[2K{line}")
        buf.append("\033[J")
        sys.stdout.write("\n".join(buf))
        sys.stdout.flush()

    def _render_dashboard_view(self, box_w: int, term_lines: int = 24) -> list[str]:
        """Hauptansicht des Dashboards mit Telemetrie, Sammlungs-Stats, Scanner & Log."""
        lines = []

        # 1. Telemetrie-Karte
        uptime_sec = max(0, int(time.time() - self.start_time)) if self.start_time else 0
        hrs, rem = divmod(uptime_sec, 3600)
        mins, secs = divmod(rem, 60)
        uptime_str = f"{hrs:02d}:{mins:02d}:{secs:02d}"

        mem_mb = self.get_process_memory()

        # Bot-Status ermitteln
        is_ready = False
        guild_count = 0
        if self.bot:
            try:
                is_ready = self.bot.is_ready()
                guild_count = len(self.bot.guilds)
            except Exception:
                pass

        if is_ready:
            pulse_icon = f"{GREEN}●{RESET}" if self.pulse_state else f"{GREEN}◉{RESET}"
            status_badge = f"{pulse_icon} {GREEN}ONLINE{RESET}"
        else:
            pulse_icon = f"{GOLD}●{RESET}" if self.pulse_state else f"{GOLD}○{RESET}"
            status_badge = f"{pulse_icon} {GOLD}VERBINDEN...{RESET}"

        ping_ms = 0
        try:
            if self.bot and hasattr(self.bot, "latency") and self.bot.latency is not None:
                lat = float(self.bot.latency)
                if not math.isnan(lat) and not math.isinf(lat) and lat > 0:
                    ping_ms = round(lat * 1000)
        except Exception:
            ping_ms = 0
        if ping_ms == 0:
            ping_display = f"{GRAY}-- ms{RESET}"
            ping_icon = "🟡"
        elif ping_ms < 60:
            ping_display = f"{GREEN}{ping_ms}ms{RESET}"
            ping_icon = "🟢"
        elif ping_ms < 150:
            ping_display = f"{GOLD}{ping_ms}ms{RESET}"
            ping_icon = "🟡"
        else:
            ping_display = f"{RED}{ping_ms}ms{RESET}"
            ping_icon = "🔴"

        # RAM Fortschrittsbalken
        ram_pct = min(1.0, max(0.0, mem_mb / 100.0))
        filled_bars = int(ram_pct * 8)
        ram_bar = f"{GREEN}{'█' * filled_bars}{DARK_GRAY}{'░' * (8 - filled_bars)}{RESET}"

        sound_badge = f"{GREEN}🔔 AN{RESET}" if self.sound_enabled else f"{DARK_GRAY}🔕 AUS{RESET}"
        engine_badge = f"{GREEN}▶ LIVE{RESET}" if not self.is_paused else f"{GOLD}⏸️ PAUSE{RESET}"

        # Console Title Update
        stats = db.get_stats()
        self.update_console_title(f"HotWheels Radar Cockpit • 🏎️ {stats['total']} Autos • 💎 {stats.get('th_total', 0)} Hunts • ⚡ {ping_ms}ms • [{guild_count} Server]")

        telem_lines = [
            f"{BOLD}Status:{RESET} {status_badge}  │  {BOLD}Ping:{RESET} {ping_icon} {ping_display}  │  {BOLD}RAM:{RESET} {GOLD}{mem_mb:.1f} MB{RESET} [{ram_bar}] {DARK_GRAY}(IDE aus!){RESET}",
            f"{BOLD}Uptime:{RESET} {WHITE}{uptime_str}{RESET}  │  {BOLD}Alarm:{RESET} {sound_badge}  │  {BOLD}Modus:{RESET} {engine_badge}  │  {BOLD}Server:{RESET} {CYAN}{guild_count}{RESET}"
        ]
        lines.extend(render_card("⚡ SYSTEM-TELEMETRIE & STATUS", telem_lines, width=box_w, title_color=FLAME_LIGHT))

        # 2. Sammlungs- & Jagd-Radar Karte
        top_makes = list(stats.get("brands", {}).items())[:3]
        top_str = " • ".join([f"{m} ({c})" for m, c in top_makes]) if top_makes else "Noch keine Autos erfasst"

        th_cnt = stats.get("th_total", 0)
        types = stats.get("diecast_types", {})
        hw_cnt = types.get("Hot Wheels", 0)
        mb_cnt = types.get("Matchbox", 0)
        oth_cnt = stats["total"] - hw_cnt - mb_cnt

        radar_lines = [
            f"{BOLD}🚗 Autos:{RESET} {WHITE}{stats['total']}{RESET} ({stats.get('distinct', 0)} Unikate)  │  {BOLD}🔥 Hunts:{RESET} {GOLD}{th_cnt}{RESET} Trophäen  │  {BOLD}HW/MB:{RESET} {GRAY}{hw_cnt}/{mb_cnt}{RESET}",
            f"{BOLD}🏆 Top-Marken:{RESET} {CYAN}{top_str}{RESET}"
        ]
        lines.extend(render_card("🏆 SAMMLUNGS-RADAR & JAGD-TROPHÄEN", radar_lines, width=box_w, title_color=GOLD))

        # 3. Letzter Scan Karte
        if self.last_car_hunt == "super_treasure_hunt":
            badge = f"{GOLD}💎 [SUPER TREASURE HUNT! ($TH)]{RESET}"
        elif self.last_car_hunt == "treasure_hunt":
            badge = f"{FLAME_ORANGE}🔥 [TREASURE HUNT! (TH)]{RESET}"
        elif self.last_car_hunt == "super_chase":
            badge = f"{RED}⭐ [SUPER CHASE!]{RESET}"
        else:
            badge = f"{GRAY}⚪ [Standard Mainline]{RESET}"

        last_scan_lines = [
            f"{BOLD}Auto:{RESET} {WHITE}{self.last_car_brand} {self.last_car_name}{RESET}  {badge}",
            f"{BOLD}Farbe:{RESET} {self.last_car_color or 'N/A'}  │  {BOLD}Serie:{RESET} {self.last_car_series or 'N/A'}  │  {BOLD}Zeit:{RESET} {WHITE}{self.last_car_time or 'Kein Scan'}{RESET}"
        ]
        lines.extend(render_card("🎯 LETZTER RADAR-SCAN (LIVE-ERKENNUNG)", last_scan_lines, width=box_w, title_color=CYAN))

        # 4. Aktivitäten-Log (dynamisch an Fensterhöhe angepasst)
        static_lines = 21  # Feste Zeilen für Banner, Titel, Telemetrie, Sammlung, Scan und Footer
        if self.expanded_logs:
            max_logs = max(5, min(14, term_lines - 12))
        else:
            max_logs = max(2, min(6, term_lines - static_lines))

        logs = list(self.log_history)
        recent_logs = logs[-max_logs:] if logs else []
        log_rows = []

        if not recent_logs:
            log_rows.append(f"{DARK_GRAY}  Keine Aktivitäten vorhanden. Warte auf Bild-Uploads in Discord...{RESET}")
        else:
            for log_entry in recent_logs:
                log_rows.append(f"  {log_entry}")

        while len(log_rows) < max_logs:
            log_rows.append(f"{DARK_GRAY}  ·{RESET}")

        log_title = f"📜 AKTIVITÄTEN-FEED ({len(logs)} Ereignisse) [Taste L zum Erweitern]"
        lines.extend(render_card(log_title, log_rows, width=box_w, title_color=WHITE))

        return lines

    def _render_collection_view(self, box_w: int, term_lines: int = 24) -> list[str]:
        """Interaktiver Sammlungs-Explorer im Terminal."""
        cars = db.get_user_cars(sort_by_top_brands=True)
        page_size = 9
        total_pages = max(1, (len(cars) + page_size - 1) // page_size)
        self.collection_page = max(0, min(self.collection_page, total_pages - 1))

        start_idx = self.collection_page * page_size
        page_cars = cars[start_idx:start_idx + page_size]

        lines = [
            f"{BOLD}{GRAY}{'ID':<5} {'Typ':<11} {'Marke':<13} {'Modell':<22} {'Menge':<6} {'Seltenheit':<9}{RESET}",
            f"{DARK_GRAY}{'─' * (box_w - 6)}{RESET}"
        ]

        if not page_cars:
            lines.append(f"{YELLOW}Keine Autos in der Datenbank gefunden.{RESET}")
        else:
            for c in page_cars:
                c_id = f"#{c.get('id', '?')}"
                brand = (c.get('brand') or 'HW')[:10]
                make = (c.get('make') or 'Unknown')[:12]
                model = (c.get('model_name') or 'Unknown')[:21]
                qty = f"{c.get('quantity', 1)}x"
                hunt = c.get('hunt_status', 'none')
                if hunt == "super_treasure_hunt":
                    h_badge = f"{GOLD}💎 $TH{RESET}"
                elif hunt == "treasure_hunt":
                    h_badge = f"{FLAME_ORANGE}🔥 TH{RESET}"
                elif hunt == "super_chase":
                    h_badge = f"{RED}⭐ Chase{RESET}"
                else:
                    h_badge = f"{GRAY}Mainline{RESET}"

                lines.append(f"{CYAN}{c_id:<5}{RESET} {WHITE}{brand:<11}{RESET} {GOLD}{make:<13}{RESET} {WHITE}{model:<22}{RESET} {GREEN}{qty:<6}{RESET} {h_badge:<9}")

        while len(lines) < page_size + 3:
            lines.append(f"{DARK_GRAY}·{RESET}")

        lines.append(f"{DARK_GRAY}{'─' * (box_w - 6)}{RESET}")
        lines.append(f"{BOLD}Steuerung:{RESET} {WHITE}[N]{RESET} Weiter │ {WHITE}[P]{RESET} Zurück │ {WHITE}[E]{RESET} {GOLD}Auto bearbeiten{RESET} │ {WHITE}[ESC/D]{RESET} Cockpit")

        title = f"🏎️  SAMMLUNGS-EXPLORER (Seite {self.collection_page + 1}/{total_pages} • {len(cars)} Autos)"
        return render_card(title, lines, width=box_w, title_color=FLAME_LIGHT)

    def _render_wishlist_view(self, box_w: int, term_lines: int = 24) -> list[str]:
        """Interaktiver Wunschlisten-Viewer im Terminal."""
        items = db.get_wishlist()
        lines = [
            f"{BOLD}{GRAY}{'ID':<5} {'Marke':<12} {'Gesuchtes Modell':<26} {'Notizen / Kriterien':<22}{RESET}",
            f"{DARK_GRAY}{'─' * (box_w - 6)}{RESET}"
        ]

        if not items:
            lines.append(f"{YELLOW}Wunschliste ist aktuell leer! Trage Wünsche in Discord per /wunschliste_hinzufuegen ein.{RESET}")
        else:
            for it in items[:10]:
                it_id = f"#{it.get('id', '?')}"
                brand = (it.get('brand') or 'Hot Wheels')[:11]
                model = (it.get('model_name') or '')[:25]
                notes = (it.get('notes') or '-')[:21]
                lines.append(f"{CYAN}{it_id:<5}{RESET} {GOLD}{brand:<12}{RESET} {WHITE}{model:<26}{RESET} {GRAY}{notes:<22}{RESET}")

        while len(lines) < 12:
            lines.append(f"{DARK_GRAY}·{RESET}")

        lines.append(f"{DARK_GRAY}{'─' * (box_w - 6)}{RESET}")
        lines.append(f"{BOLD}Steuerung:{RESET} {WHITE}[ESC/D]{RESET} Zurück zum Cockpit")

        title = f"🎯 WUNSCHLISTE & JAGDLISTE ({len(items)} gesuchte Modelle)"
        return render_card(title, lines, width=box_w, title_color=GOLD)

    def _render_search_view(self, box_w: int, term_lines: int = 24) -> list[str]:
        """Terminal Blitz-Suche mit direkter Duplikat-Auswertung."""
        lines = [
            f"{BOLD}Suchbegriff:{RESET} {GOLD}{self.search_query}_{RESET}",
            f"{DARK_GRAY}{'─' * (box_w - 6)}{RESET}"
        ]

        if not self.search_query.strip():
            lines.append(f"{GRAY}Tippe einen Automodell- oder Markennamen ein (z.B. 'Porsche', 'Skyline', '911').{RESET}")
            lines.append(f"{DARK_GRAY}Drücke [ENTER] zum Suchen oder [ESC] zum Abbrechen.{RESET}")
        else:
            results = db.search_cars(query=self.search_query)
            if not results:
                lines.append(f"{GREEN}✅ Keine Treffer in deiner Sammlung! (Modell ist noch NICHT vorhanden!){RESET}")
            else:
                lines.append(f"{FLAME_ORANGE}⚠️ Treffer in deiner Sammlung gefunden ({len(results)} Treffer):{RESET}")
                for r in results[:7]:
                    c_id = f"#{r.get('id', '?')}"
                    model = r.get('model_name', 'Unknown')
                    col = r.get('color') or 'Farbe unb.'
                    qty = r.get('quantity', 1)
                    hunt = r.get('hunt_status', 'none')
                    h_tag = f" {GOLD}[$TH]{RESET}" if hunt == "super_treasure_hunt" else (f" {FLAME_ORANGE}[TH]{RESET}" if hunt == "treasure_hunt" else "")
                    lines.append(f"  ● {CYAN}{c_id}{RESET} {WHITE}{model}{RESET} ({col}) - {GREEN}{qty}x vorhanden{RESET}{h_tag}")

        while len(lines) < 11:
            lines.append(f"{DARK_GRAY}·{RESET}")

        lines.append(f"{DARK_GRAY}{'─' * (box_w - 6)}{RESET}")
        lines.append(f"{BOLD}Tasten:{RESET} Tippe Buchstaben │ {WHITE}[BACKSPACE]{RESET} Löschen │ {WHITE}[ESC]{RESET} Schließen")

        return render_card("🔍 TERMINAL-BLITZSUCHE & DUPLIKAT-CHECK", lines, width=box_w, title_color=CYAN)

    def _render_edit_view(self, box_w: int, term_lines: int = 24) -> list[str]:
        """Interaktiver Terminal-Editor für Autos."""
        lines = []
        if self.edit_stage == "enter_id":
            lines.append(f"{BOLD}Welches Auto möchtest du bearbeiten?{RESET}")
            lines.append(f"{GRAY}Gib die Sammlungs-ID ein (z.B. 1, 14, 42):{RESET}")
            lines.append(f"")
            lines.append(f"  {BOLD}Auto-ID eingeben:{RESET} {GOLD}#{self.edit_id_buffer}_{RESET}")
            lines.append(f"")
            while len(lines) < 9:
                lines.append(f"{DARK_GRAY}·{RESET}")
            lines.append(f"{DARK_GRAY}{'─' * (box_w - 6)}{RESET}")
            lines.append(f"{BOLD}Tasten:{RESET} Ziffern tippen │ {WHITE}[ENTER]{RESET} Bestätigen │ {WHITE}[ESC]{RESET} Abbrechen")
            return render_card("✏️ AUTO BEARBEITEN (ID WÄHLEN)", lines, width=box_w, title_color=FLAME_LIGHT)

        car = self.edit_car
        field_key, field_name, current_val = self.edit_fields[self.edit_field_idx]

        lines.append(f"Modell: {BOLD}{WHITE}#{car['id']} {car.get('brand')} {car.get('model_name')}{RESET}")
        lines.append(f"{DARK_GRAY}{'─' * (box_w - 6)}{RESET}")
        lines.append(f"Schritt {self.edit_field_idx + 1} von {len(self.edit_fields)}: {BOLD}{GOLD}{field_name}{RESET}")
        lines.append(f"Bisheriger Wert: {WHITE}{current_val or '(leer)'}{RESET}")

        if field_key == "series":
            series_list = db.get_user_series()
            if series_list:
                lines.append(f"{GRAY}Ziffer [1-3] tippen für Serie aus Sammlung:{RESET}")
                for s_i, s_n in enumerate(series_list[:3]):
                    lines.append(f"  {CYAN}[{s_i+1}]{RESET} {WHITE}{s_n[:box_w-16]}{RESET}")

        lines.append(f"")
        lines.append(f"Neuer Wert (Enter drücken = bisherigen Wert beibehalten):")
        lines.append(f"  > {CYAN}{self.edit_buffer}_{RESET}")
        lines.append(f"")
        while len(lines) < 9:
            lines.append(f"{DARK_GRAY}·{RESET}")
        lines.append(f"{DARK_GRAY}{'─' * (box_w - 6)}{RESET}")
        lines.append(f"{BOLD}Tasten:{RESET} Text tippen │ {WHITE}[ENTER]{RESET} Übernehmen │ {WHITE}[ESC]{RESET} Abbrechen")
        return render_card(f"✏️ AUTO #{car['id']} BEARBEITEN ({self.edit_field_idx + 1}/{len(self.edit_fields)})", lines, width=box_w, title_color=FLAME_LIGHT)

    def _render_help_view(self, box_w: int, term_lines: int = 24) -> list[str]:
        """Interaktive Befehlsübersicht (kompakt ohne Zeilenumbruch)."""
        lines = [
            f"{BOLD}{WHITE}TASTATUR-SHORTCUTS & BEDIENUNG:{RESET}",
            f"",
            f"  {BOLD}{WHITE}[S]{RESET} {GOLD}Sammlung{RESET}       ─ Seitenansicht aller Autos",
            f"  {BOLD}{WHITE}[E]{RESET} {GOLD}Auto bearbeiten{RESET}─ Auto per ID auswählen & Daten ändern",
            f"  {BOLD}{WHITE}[W]{RESET} {GOLD}Wunschliste{RESET}    ─ Gesuchte Modelle & Kriterien anzeigen",
            f"  {BOLD}{WHITE}[F]{RESET} {GOLD}Blitz-Suche{RESET}    ─ Modell suchen & Duplikat prüfen",
            f"  {BOLD}{WHITE}[X]{RESET} {GOLD}CSV-Export{RESET}     ─ Speichert hotwheels_sammlung.csv",
            f"  {BOLD}{WHITE}[B]{RESET} {GOLD}Audio-Alarm{RESET}    ─ Warnton für Treasure Hunts (an/aus)",
            f"  {BOLD}{WHITE}[T]{RESET} {GOLD}Test-Scan{RESET}      ─ Simuliert Erkennungs-Scan",
            f"  {BOLD}{WHITE}[L]{RESET} {GOLD}Log-Modus{RESET}      ─ Feed vergrößern / verkleinern",
            f"  {BOLD}{WHITE}[SPACE]{RESET} {GOLD}Pause{RESET}      ─ Bildschirm anhalten",
            f"  {BOLD}{WHITE}[C]{RESET} {GOLD}Neu zeichnen{RESET}  ─ Bild leeren und aktualisieren",
            f"  {BOLD}{WHITE}[Q]{RESET} {GOLD}Bot beenden{RESET}   ─ Beendet den Bot sauber",
            f"",
            f"{DARK_GRAY}{'─' * (box_w - 6)}{RESET}",
            f"{BOLD}Steuerung:{RESET} Beliebige Taste oder {WHITE}[ESC]{RESET} drücken."
        ]
        return render_card("⌨️  HOTWHEELS TERMINAL - BEDIENUNG & HILFE", lines, width=box_w, title_color=WHITE)

    def _render_bottom_bar(self, box_w: int) -> list[str]:
        """Kompakte zweizeilige Tastenleiste am unteren Bildschirmrand."""
        l1 = f"  {BOLD}[S]{RESET} {GRAY}Sammlung{RESET} │ {BOLD}[E]{RESET} {GOLD}Bearbeiten{RESET} │ {BOLD}[W]{RESET} {GRAY}Wunschliste{RESET} │ {BOLD}[F]{RESET} {GRAY}Suche{RESET} │ {BOLD}[X]{RESET} {GRAY}Export{RESET}"
        l2 = f"  {BOLD}[B]{RESET} {GRAY}Alarm{RESET}    │ {BOLD}[T]{RESET} {GRAY}Test-Scan{RESET}  │ {BOLD}[L]{RESET} {GRAY}Logs{RESET}        │ {BOLD}[SPACE]{RESET} {GRAY}Pause{RESET} │ {BOLD}[Q]{RESET} {GRAY}Ende{RESET}"
        return [pad_line(l1, box_w), pad_line(l2, box_w)]

    async def _keyboard_loop(self):
        """Asynchrone Erfassung von Benutzereingaben über msvcrt."""
        import msvcrt
        while self.is_running:
            if msvcrt.kbhit():
                char = msvcrt.getwch()

                # 1. Modus: Sucheingabe
                if self.mode == "search":
                    if char in ('\r', '\n'):
                        pass
                    elif char == '\x1b':  # ESC
                        self.mode = "dashboard"
                        self.search_query = ""
                        self._draw_screen()
                    elif char in ('\x08', '\b'):  # Backspace
                        self.search_query = self.search_query[:-1]
                        self._draw_screen()
                    elif char.isprintable():
                        self.search_query += char
                        self._draw_screen()
                    await asyncio.sleep(0.05)
                    continue

                # 2. Modus: In-Terminal Auto-Editor
                if self.mode == "edit":
                    if char == '\x1b':  # ESC
                        self.mode = "collection"
                        self.edit_id_buffer = ""
                        self._draw_screen()
                        await asyncio.sleep(0.05)
                        continue

                    if self.edit_stage == "enter_id":
                        if char in ('\r', '\n'):
                            raw = self.edit_id_buffer.strip().lstrip("#")
                            if raw.isdigit():
                                car_id = int(raw)
                                c = db.get_car_by_id(car_id)
                                if c:
                                    self.edit_car = c
                                    self.edit_stage = "fields"
                                    self.edit_field_idx = 0
                                    self.edit_buffer = ""
                                    self.edit_new_data = {}
                                    self.edit_fields = [
                                        ("model_name", "Modellname", c.get("model_name", "")),
                                        ("brand", "Typ/Marke (Hot Wheels, Matchbox, Diecast)", c.get("brand", "Hot Wheels")),
                                        ("series", "Reihe/Serie", c.get("series", "")),
                                        ("car_number", "Sammlernummer", c.get("car_number", "")),
                                        ("color", "Farbe & Design", c.get("color", "")),
                                        ("quantity", "Stückzahl", str(c.get("quantity", 1))),
                                        ("hunt_status", "Hunt (none, th, sth, chase)", c.get("hunt_status", "none"))
                                    ]
                                else:
                                    self.log(f"Auto #{car_id} nicht in Datenbank gefunden!", category="ERR")
                                    self.edit_id_buffer = ""
                            self._draw_screen()
                        elif char in ('\x08', '\b'):
                            self.edit_id_buffer = self.edit_id_buffer[:-1]
                            self._draw_screen()
                        elif char.isdigit():
                            self.edit_id_buffer += char
                            self._draw_screen()
                        await asyncio.sleep(0.05)
                        continue

                    elif self.edit_stage == "fields":
                        if char in ('\r', '\n'):
                            field_key, field_name, current_val = self.edit_fields[self.edit_field_idx]
                            val = self.edit_buffer.strip() if self.edit_buffer.strip() else current_val
                            self.edit_new_data[field_key] = val
                            self.edit_field_idx += 1
                            self.edit_buffer = ""

                            if self.edit_field_idx >= len(self.edit_fields):
                                # Alle Felder fertig -> Speichern!
                                new_qty = 1
                                raw_q = self.edit_new_data.get("quantity", "1")
                                if str(raw_q).isdigit() and int(raw_q) > 0:
                                    new_qty = int(raw_q)

                                success, updated = db.update_car(
                                    car_id=self.edit_car["id"],
                                    user_id=self.edit_car.get("user_id", ""),
                                    model_name=self.edit_new_data.get("model_name"),
                                    brand=self.edit_new_data.get("brand"),
                                    series=self.edit_new_data.get("series"),
                                    car_number=self.edit_new_data.get("car_number"),
                                    color=self.edit_new_data.get("color"),
                                    quantity=new_qty,
                                    hunt_status=self.edit_new_data.get("hunt_status", "none")
                                )
                                if success:
                                    self.log(f"Auto #{self.edit_car['id']} erfolgreich im Terminal aktualisiert!", category="BUY")
                                else:
                                    self.log(f"Fehler beim Aktualisieren von Auto #{self.edit_car['id']}", category="ERR")
                                self.mode = "collection"

                            self._draw_screen()
                        elif char in ('\x08', '\b'):
                            self.edit_buffer = self.edit_buffer[:-1]
                            self._draw_screen()
                        elif char.isprintable():
                            field_key = self.edit_fields[self.edit_field_idx][0]
                            if field_key == "series" and char in ('1', '2', '3') and not self.edit_buffer:
                                s_list = db.get_user_series()
                                idx = int(char) - 1
                                if idx < len(s_list):
                                    self.edit_buffer = s_list[idx]
                                    self._draw_screen()
                                    continue
                            self.edit_buffer += char
                            self._draw_screen()
                        await asyncio.sleep(0.05)
                        continue

                # 3. Standard-Tasten
                key = char.lower()

                if key == "q":
                    self.log("Beende Bot per Tastendruck...", category="INFO")
                    await self.bot.close()
                    break

                elif key == "s":
                    if self.mode == "collection":
                        self.mode = "dashboard"
                    else:
                        self.mode = "collection"
                        self.collection_page = 0
                    self._draw_screen()

                elif key == "e":
                    self.mode = "edit"
                    self.edit_stage = "enter_id"
                    self.edit_id_buffer = ""
                    self._draw_screen()

                elif key == "w":
                    self.mode = "dashboard" if self.mode == "wishlist" else "wishlist"
                    self._draw_screen()

                elif key == "f":
                    self.mode = "search"
                    self.search_query = ""
                    self._draw_screen()

                elif key == "h":
                    self.mode = "dashboard" if self.mode == "help" else "help"
                    self._draw_screen()

                elif key == "d" or char == '\x1b':  # ESC oder D -> Zurück zu Dashboard
                    self.mode = "dashboard"
                    self._draw_screen()

                elif key == "n" and self.mode == "collection":
                    self.collection_page += 1
                    self._draw_screen()

                elif key == "p" and self.mode == "collection":
                    self.collection_page = max(0, self.collection_page - 1)
                    self._draw_screen()

                elif key == "b":
                    self.sound_enabled = not self.sound_enabled
                    state_str = "AKTIVIERT" if self.sound_enabled else "DEAKTIVIERT"
                    self.log(f"Treasure Hunt Audio-Alarm wurde {state_str}.", category="INFO")
                    if self.sound_enabled:
                        self.trigger_alert_beep()
                    self._draw_screen()

                elif key == "x":
                    self.export_csv_action()
                    self._draw_screen()

                elif key == "t":
                    self.simulate_test_scan()
                    self._draw_screen()

                elif key == "l":
                    self.expanded_logs = not self.expanded_logs
                    self._draw_screen()

                elif char == " ":  # Leertaste -> Pause toggle
                    self.is_paused = not self.is_paused
                    p_state = "PAUSIERT (Drücke Leertaste zum Fortsetzen)" if self.is_paused else "FORTGESETZT"
                    self.log(f"Cockpit-Aktualisierung {p_state}.", category="INFO")
                    self._draw_screen()

                elif key == "c":
                    try:
                        sys.stdout.write(CLEAR_SCREEN)
                        sys.stdout.flush()
                    except Exception:
                        pass
                    self._draw_screen()

            await asyncio.sleep(0.05)

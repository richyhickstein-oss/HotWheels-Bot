import sqlite3
import os
import re
import difflib
import csv
import io
from datetime import datetime
from collections import Counter

DB_PATH = os.path.join(os.path.dirname(__file__), "hotwheels.db")

KNOWN_MAKES_MAP = {
    "porsche": "Porsche",
    "mazda": "Mazda",
    "ferrari": "Ferrari",
    "nissan": "Nissan",
    "toyota": "Toyota",
    "bmw": "BMW",
    "mercedes": "Mercedes-Benz",
    "mercedes-benz": "Mercedes-Benz",
    "audi": "Audi",
    "lamborghini": "Lamborghini",
    "mclaren": "McLaren",
    "ford": "Ford",
    "dodge": "Dodge",
    "chevrolet": "Chevrolet",
    "chevy": "Chevrolet",
    "corvette": "Chevrolet",
    "camaro": "Chevrolet",
    "honda": "Honda",
    "volkswagen": "Volkswagen",
    "vw": "Volkswagen",
    "subaru": "Subaru",
    "mitsubishi": "Mitsubishi",
    "aston martin": "Aston Martin",
    "alfa romeo": "Alfa Romeo",
    "bugatti": "Bugatti",
    "koenigsegg": "Koenigsegg",
    "pagani": "Pagani",
    "lotus": "Lotus",
    "jaguar": "Jaguar",
    "land rover": "Land Rover",
    "jeep": "Jeep",
    "tesla": "Tesla",
    "pontiac": "Pontiac",
    "plymouth": "Plymouth",
    "shelby": "Shelby",
    "acura": "Acura",
    "datsun": "Datsun",
    "volvo": "Volvo",
    "renault": "Renault",
    "peugeot": "Peugeot",
    "fiat": "Fiat",
    "lancia": "Lancia",
    "mini": "Mini",
    "maserati": "Maserati",
    "bentley": "Bentley",
    "rolls-royce": "Rolls-Royce",
    "cadillac": "Cadillac",
    "viper": "Dodge",
    "charger": "Dodge",
    "challenger": "Dodge",
    "mustang": "Ford",
    "supra": "Toyota",
    "skyline": "Nissan",
    "silvia": "Nissan",
    "miata": "Mazda",
    "rx-7": "Mazda",
    "rx7": "Mazda",
    "nsx": "Honda",
    "red bull": "Red Bull",
    "redbull": "Red Bull",
    "racing bulls": "Red Bull",
    "visa cash app racing bulls": "Red Bull",
    "visa cash app rb": "Red Bull",
    "vcarb": "Red Bull",
}

def get_car_make(model_name: str, fallback_brand: str = "Hot Wheels") -> str:
    """Ermittelt die reale Automarke (z.B. Porsche, Mazda, Ferrari) aus dem Modellnamen."""
    raw = (model_name or "").strip()
    name_clean = re.sub(r"^['’`]?\d{2,4}\s+", "", raw).lower()

    # 1. Mehrwort-Marken & feste Team-Bezeichnungen zuerst
    multi_makes = [
        "visa cash app racing bulls",
        "visa cash app rb",
        "racing bulls",
        "mercedes-benz",
        "aston martin",
        "rolls-royce",
        "alfa romeo",
        "land rover",
        "red bull",
        "redbull",
    ]
    for multi in multi_makes:
        if multi in name_clean:
            return KNOWN_MAKES_MAP[multi]

    # 2. Wortweises Prüfen
    words = re.findall(r"[a-zA-Z0-9\-]+", name_clean)
    for w in words:
        if w in KNOWN_MAKES_MAP:
            return KNOWN_MAKES_MAP[w]

    # 3. Spezielle F1-Kürzel für Red Bull / Racing Bulls (z.B. RB19, RB 20, VCARB 01)
    if re.search(r"\b(?:rb(?:\s*-?\d+)?|vcarb(?:\s*-?\d+)?)\b", name_clean):
        return "Red Bull"

    # 4. Präfix-Prüfung
    for key, proper_name in KNOWN_MAKES_MAP.items():
        if name_clean.startswith(key):
            return proper_name

    # 4. Fallback für Fantasiemodelle (Mad Manga, Bone Shaker, etc.)
    fb = (fallback_brand or "").strip()
    if fb.lower() in ("hot wheels", "hotwheels", "hw", ""):
        return "HW Originals"
    if fb.lower() in ("matchbox", "mb"):
        return "Matchbox Originals"
    if fb.lower() in ("diecast", "sonstige", "sonstiges"):
        return "Diecast Originals"
    return fb

def get_connection():
    conn = sqlite3.connect(DB_PATH, timeout=15.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout = 5000")
    return conn

def init_db():
    """Initialisiert die SQLite-Datenbanktabellen."""
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("PRAGMA journal_mode = WAL")
        cursor.execute("PRAGMA synchronous = NORMAL")
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS cars (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id TEXT NOT NULL,
                user_name TEXT,
                brand TEXT NOT NULL,
                model_name TEXT NOT NULL,
                color TEXT,
                series TEXT,
                image_url TEXT,
                added_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                hunt_status TEXT DEFAULT 'none',
                car_number TEXT DEFAULT '',
                quantity INTEGER DEFAULT 1,
                source_channel_id TEXT DEFAULT '',
                source_message_id TEXT DEFAULT ''
            )
        """)
        # Migration: Spalten hinzufügen, falls alte DB vorhanden ist
        cursor.execute("PRAGMA table_info(cars)")
        columns = [row["name"] for row in cursor.fetchall()]
        if "hunt_status" not in columns:
            cursor.execute("ALTER TABLE cars ADD COLUMN hunt_status TEXT DEFAULT 'none'")
        if "car_number" not in columns:
            cursor.execute("ALTER TABLE cars ADD COLUMN car_number TEXT DEFAULT ''")
        if "quantity" not in columns:
            cursor.execute("ALTER TABLE cars ADD COLUMN quantity INTEGER DEFAULT 1")
        if "source_channel_id" not in columns:
            cursor.execute("ALTER TABLE cars ADD COLUMN source_channel_id TEXT DEFAULT ''")
        if "source_message_id" not in columns:
            cursor.execute("ALTER TABLE cars ADD COLUMN source_message_id TEXT DEFAULT ''")
        cursor.execute("UPDATE cars SET quantity = 1 WHERE quantity IS NULL OR quantity < 1")

        # Einstellungen pro Nutzer (Privatsphäre, Partner, Rollen etc.)
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS user_settings (
                user_id TEXT PRIMARY KEY,
                visibility TEXT DEFAULT 'public',
                partner_id TEXT DEFAULT '',
                wishlist_alerts INTEGER DEFAULT 1,
                role TEXT DEFAULT 'collector',
                scout_target_id TEXT DEFAULT '',
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        # Migration: Spalten zu user_settings hinzufügen, falls alte DB vorhanden ist
        cursor.execute("PRAGMA table_info(user_settings)")
        u_cols = [row["name"] for row in cursor.fetchall()]
        if "role" not in u_cols:
            cursor.execute("ALTER TABLE user_settings ADD COLUMN role TEXT DEFAULT 'collector'")
        if "scout_target_id" not in u_cols:
            cursor.execute("ALTER TABLE user_settings ADD COLUMN scout_target_id TEXT DEFAULT ''")

        # Wunschliste / Jagdliste für seltene oder gesuchte Modelle
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS wishlist (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id TEXT NOT NULL,
                model_name TEXT NOT NULL,
                brand TEXT DEFAULT 'Hot Wheels',
                notes TEXT DEFAULT '',
                added_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)

        # Shopping-Beute (von Scouts oder Buddies im Laden mitgebrachte Autos)
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS shopping_loot (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                scout_id TEXT NOT NULL,
                scout_name TEXT,
                target_user_id TEXT NOT NULL,
                target_user_name TEXT DEFAULT '',
                brand TEXT NOT NULL,
                model_name TEXT NOT NULL,
                color TEXT DEFAULT '',
                series TEXT DEFAULT '',
                car_number TEXT DEFAULT '',
                hunt_status TEXT DEFAULT 'none',
                image_url TEXT DEFAULT '',
                notes TEXT DEFAULT '',
                status TEXT DEFAULT 'pending',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)

        # Server-spezifische Radar-Kanäle
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS server_channels (
                guild_id TEXT PRIMARY KEY,
                channel_id TEXT NOT NULL,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)

        conn.commit()

def add_car(user_id: str, user_name: str, brand: str, model_name: str, color: str, series: str = "", image_url: str = "", hunt_status: str = "none", car_number: str = "", quantity: int = 1, source_channel_id: str = "", source_message_id: str = "") -> tuple[int, bool, int]:
    """
    Fügt ein Auto zur Sammlung eines Nutzers hinzu.
    Unterstützt konfigurierbare Stückzahlen (quantity) und Typen (Hot Wheels, Matchbox, Diecast).
    Falls das exakt identische Auto bereits vorhanden ist (gleiches Modell + gleiche Farbe + gleicher Typ + gleicher Hunt-Status),
    wird die Stückzahl erhöht und KEINE neue ID vergeben.
    Rückgabe: (car_id, is_new, total_quantity)
    """
    qty_to_add = max(1, int(quantity))
    is_dup, match, status = check_duplicate(user_id, model_name, color=color, brand=brand, series=series, car_number=car_number)

    with get_connection() as conn:
        cursor = conn.cursor()
        # Wenn ein exaktes Duplikat vorliegt (auch gleicher Hunt-Status)
        if status == "exact_match" and match and match.get("hunt_status") == hunt_status:
            existing_id = match["id"]
            current_qty = match.get("quantity") or 1
            new_qty = current_qty + qty_to_add
            cursor.execute("UPDATE cars SET quantity = ? WHERE id = ?", (new_qty, existing_id))
            if image_url and not match.get("image_url"):
                cursor.execute(
                    "UPDATE cars SET image_url = ?, source_channel_id = ?, source_message_id = ? WHERE id = ?",
                    (image_url, str(source_channel_id or ""), str(source_message_id or ""), existing_id)
                )
            conn.commit()
            return existing_id, False, new_qty

        # Neues Auto anlegen
        cursor.execute("""
            INSERT INTO cars (user_id, user_name, brand, model_name, color, series, image_url, added_at, hunt_status, car_number, quantity, source_channel_id, source_message_id)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (str(user_id), user_name, brand, model_name, color, series, image_url, datetime.now().strftime("%Y-%m-%d %H:%M:%S"), hunt_status, car_number, qty_to_add, str(source_channel_id or ""), str(source_message_id or "")))
        conn.commit()
        return cursor.lastrowid, True, qty_to_add


def update_car_image_url(car_id: int, image_url: str) -> bool:
    """Aktualisiert die gespeicherte Bild-URL eines Autos (z.B. nach CDN-Refresh)."""
    if not image_url:
        return False
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("UPDATE cars SET image_url = ? WHERE id = ?", (image_url, car_id))
        conn.commit()
        return cursor.rowcount > 0

def get_user_cars(user_id: str = None, sort_by_top_brands: bool = False) -> list[dict]:
    """
    Gibt alle Autos eines Nutzers zurück (oder aller Nutzer, falls user_id leer/None ist).
    Wenn sort_by_top_brands=True: Sortiert Autos so, dass die Automarken mit den
    meisten Fahrzeugen (z.B. Porsche, Mazda, Ferrari) ganz oben stehen!
    """
    with get_connection() as conn:
        cursor = conn.cursor()
        if user_id:
            cursor.execute("SELECT * FROM cars WHERE user_id = ? ORDER BY added_at DESC", (str(user_id),))
        else:
            cursor.execute("SELECT * FROM cars ORDER BY added_at DESC")
        rows = cursor.fetchall()
        cars = [dict(row) for row in rows]
        for c in cars:
            c["make"] = get_car_make(c.get("model_name", ""), c.get("brand", "Hot Wheels"))

        if sort_by_top_brands and cars:
            make_counts = Counter()
            for c in cars:
                make_counts[c["make"]] += (c.get("quantity") or 1)

            # Sortieren: 1. Häufigste Marke zuerst, 2. Alphabetisch nach Marke, 3. Nach ID
            cars.sort(key=lambda c: (-make_counts[c["make"]], c["make"], c["id"]))

        return cars

def get_user_series(user_id: str = None) -> list[str]:
    """
    Gibt alle bereits genutzten Reihen / Serien eines Nutzers zurück.
    Sortiert nach Häufigkeit (am häufigsten genutzte Serien zuerst, z.B. Replay the Classics).
    """
    with get_connection() as conn:
        cursor = conn.cursor()
        if user_id:
            cursor.execute("""
                SELECT series, COUNT(*) as cnt FROM cars
                WHERE user_id = ? AND series IS NOT NULL AND TRIM(series) != ''
                GROUP BY series
                ORDER BY cnt DESC, series COLLATE NOCASE ASC
            """, (str(user_id),))
        else:
            cursor.execute("""
                SELECT series, COUNT(*) as cnt FROM cars
                WHERE series IS NOT NULL AND TRIM(series) != ''
                GROUP BY series
                ORDER BY cnt DESC, series COLLATE NOCASE ASC
            """)
        rows = cursor.fetchall()
        return [row[0].strip() for row in rows if row[0] and row[0].strip()]

def check_duplicate(user_id: str, model_name: str, color: str = "", brand: str = "", series: str = "", car_number: str = "") -> tuple[bool, dict | None, str]:
    """
    Prüft präzise nach echten Sammler-Kriterien, ob der Nutzer dieses Auto bereits besitzt.
    Rückgabe: (ist_duplikat, matchendes_auto, status_text)
    Status:
      - 'exact_match': Absolut identisches Sammlerstück (gleiche Marke, Modell, Serie, Nummer und gleiches Design/Farbe).
                       Erhöht bei add_car die Stückzahl (quantity += 1).
      - 'variant_match': Gleiches Modell, aber ANDERE Serie / Edition (z.B. Einzelfahrzeug vs. Team Display/Transport),
                         andere Gussnummer oder anderes Design / andere Lackierung.
                         Wird bei add_car als NEUES, separates Sammler-Auto angelegt!
      - 'none': Kein Match (neues Modell).
    """
    if not user_id:
        return False, None, "none"

    user_cars = get_user_cars(user_id)
    if not user_cars:
        return False, None, "none"

    # 1. Marken-Filter (Hot Wheels vs. Matchbox vs. Diecast)
    if brand:
        b_clean = brand.strip().lower()
        same_brand_cars = [c for c in user_cars if (c.get("brand") or "").strip().lower() == b_clean]
        if same_brand_cars:
            user_cars = same_brand_cars
        else:
            return False, None, "none"

    def normalize_str(s: str) -> str:
        if not s:
            return ""
        s = s.replace("ß", "ss")
        cleaned = re.sub(r"[^\w\s]", " ", s.lower())
        return " ".join(cleaned.split())

    norm_model = normalize_str(model_name)
    norm_color = normalize_str(color)
    norm_series = normalize_str(series)
    norm_num = normalize_str(car_number)

    generic_colors = {"", "unbekannt", "unknown", "na", "n a", "-"}

    package_keywords = {
        "team display", "team transport", "display", "transport", "transporter",
        "multipack", "5 pack", "set", "pack", "hauler", "truck", "rig"
    }

    # Finde alle Autos desselben Modells (Ähnlichkeit >= 0.88)
    matching_model_cars = []
    for car in user_cars:
        exist_model = normalize_str(car.get("model_name") or "")
        if not exist_model:
            continue

        if norm_model == exist_model:
            score = 1.0
        else:
            score = difflib.SequenceMatcher(None, norm_model, exist_model).ratio()

        if score >= 0.88:
            matching_model_cars.append((score, car))

    if not matching_model_cars:
        return False, None, "none"

    # Sortiere nach bester Modell-Übereinstimmung
    matching_model_cars.sort(key=lambda x: x[0], reverse=True)
    best_candidate = matching_model_cars[0][1]

    # Prüfe alle Kandidaten desselben Modells:
    # Falls einer davon in Serie, Nummer UND Design/Farbe übereinstimmt -> exact_match!
    for score, car in matching_model_cars:
        exist_series = normalize_str(car.get("series") or "")
        exist_color = normalize_str(car.get("color") or "")
        exist_num = normalize_str(car.get("car_number") or "")

        # A) Serien-Abgleich (z.B. Einzelfahrzeug vs. Team Display vs. Mainline)
        series_conflict = False
        if norm_series and exist_series:
            if norm_series != exist_series:
                series_ratio = difflib.SequenceMatcher(None, norm_series, exist_series).ratio()
                p1 = any(pk in norm_series for pk in package_keywords)
                p2 = any(pk in exist_series for pk in package_keywords)
                if p1 != p2 or series_ratio < 0.75:
                    series_conflict = True
        elif norm_series or exist_series:
            s_check = norm_series or exist_series
            if any(pk in s_check for pk in package_keywords):
                series_conflict = True

        # B) Guss-/Fahrzeugnummer-Check (z.B. #2 vs. #3 oder 2/5 vs 3/5)
        num_conflict = False
        if norm_num and exist_num:
            if norm_num != exist_num:
                num_conflict = True

        # C) Farb- & Design-Check
        color_conflict = False
        has_new_color = norm_color not in generic_colors
        has_exist_color = exist_color not in generic_colors

        if has_new_color and has_exist_color:
            if norm_color != exist_color:
                # Unterscheidung bei Startnummern/Race Numbers (z.B. Nr 66 vs Nr 12)
                nums_new = set(re.findall(r"\b\d+\b", norm_color))
                nums_exist = set(re.findall(r"\b\d+\b", exist_color))
                if nums_new and nums_exist and nums_new != nums_exist:
                    color_conflict = True
                else:
                    color_ratio = difflib.SequenceMatcher(None, norm_color, exist_color).ratio()
                    if color_ratio < 0.85:
                        color_conflict = True

        # Wenn weder Serie noch Nummer noch Design abweichen -> Exakter Treffer!
        if not series_conflict and not num_conflict and not color_conflict:
            return True, car, "exact_match"

    # Wenn kein Eintrag exakt übereinstimmt, aber das Modell existiert -> Sammler-Variante!
    return False, best_candidate, "variant_match"

def search_cars(user_id: str = None, query: str = "") -> list[dict]:
    """
    Sucht intelligent nach Begriffen im Modell, Serie, Nummer, Farbe oder Marke.
    Toleriert Tippfehler (z.B. Porche -> Porsche) und Singular/Plural (z.B. Designs -> Design).
    """
    all_cars = get_user_cars(user_id, sort_by_top_brands=True)
    if not all_cars:
        return []

    q = query.strip().lower()
    if not q:
        return all_cars

    # Plural-Stamm (z.B. 'designs' -> 'design')
    q_stem = q[:-1] if q.endswith("s") and len(q) > 3 else q
    q_words = [w for w in q.split() if w]

    results = []
    for car in all_cars:
        fields = [
            car.get("model_name") or "",
            car.get("series") or "",
            car.get("color") or "",
            car.get("car_number") or "",
            car.get("brand") or "",
            car.get("make") or ""
        ]
        fields_lower = [f.strip().lower() for f in fields if f]
        combined_text = " ".join(fields_lower)

        matched = False

        # 1. Direkte Treffer & Singular/Plural
        if q in combined_text or q_stem in combined_text:
            matched = True
        elif any(f in q for f in fields_lower if len(f) >= 4):
            matched = True
        elif all(w in combined_text or (w[:-1] in combined_text if w.endswith("s") and len(w) > 3 else False) for w in q_words):
            matched = True

        # 2. Unscharfer Abgleich / Fuzzy Matching
        if not matched:
            for f in fields_lower:
                if difflib.SequenceMatcher(None, q, f).ratio() >= 0.72:
                    matched = True
                    break
                for word in f.split():
                    if difflib.SequenceMatcher(None, q, word).ratio() >= 0.75:
                        matched = True
                        break
                if matched:
                    break

        if matched:
            results.append(car)

    return results

def get_car_by_id(car_id: int, user_id: str = None) -> dict | None:
    """Gibt ein bestimmtes Auto anhand der ID zurück."""
    with get_connection() as conn:
        cursor = conn.cursor()
        if user_id:
            cursor.execute("SELECT * FROM cars WHERE id = ? AND user_id = ?", (car_id, str(user_id)))
        else:
            cursor.execute("SELECT * FROM cars WHERE id = ?", (car_id,))
        row = cursor.fetchone()
        if not row:
            return None
        c = dict(row)
        c["make"] = get_car_make(c.get("model_name", ""), c.get("brand", "Hot Wheels"))
        return c

def update_car(car_id: int, user_id: str, brand: str = None, model_name: str = None, color: str = None, series: str = None, car_number: str = None, quantity: int = None, hunt_status: str = None) -> tuple[bool, dict | None]:
    """
    Aktualisiert die Daten eines vorhandenen Autos.
    Rückgabe: (erfolg, aktualisiertes_auto_dict)
    """
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM cars WHERE id = ? AND user_id = ?", (car_id, str(user_id)))
        row = cursor.fetchone()
        if not row:
            return False, None

        car = dict(row)
        new_brand = brand.strip() if brand is not None else car.get("brand", "Hot Wheels")
        new_model = model_name.strip() if model_name is not None else car.get("model_name", "")
        new_color = color.strip() if color is not None else car.get("color", "")
        new_series = series.strip() if series is not None else car.get("series", "")
        new_num = car_number.strip() if car_number is not None else car.get("car_number", "")
        new_qty = max(1, int(quantity)) if quantity is not None else (car.get("quantity") or 1)
        new_hunt = hunt_status.strip() if hunt_status is not None else car.get("hunt_status", "none")

        cursor.execute("""
            UPDATE cars
            SET brand = ?, model_name = ?, color = ?, series = ?, car_number = ?, quantity = ?, hunt_status = ?
            WHERE id = ? AND user_id = ?
        """, (new_brand, new_model, new_color, new_series, new_num, new_qty, new_hunt, car_id, str(user_id)))
        conn.commit()

        cursor.execute("SELECT * FROM cars WHERE id = ? AND user_id = ?", (car_id, str(user_id)))
        updated_row = cursor.fetchone()
        c = dict(updated_row)
        c["make"] = get_car_make(c.get("model_name", ""), c.get("brand", "Hot Wheels"))
        return True, c

def rename_user_series(user_id: str, old_series: str, new_series: str) -> tuple[int, list[dict]]:
    """
    Benennt eine Reihe / Serie für alle Autos des Nutzers auf einmal um.
    Rückgabe: (anzahl_aktualisiert, liste_betroffener_autos)
    """
    if not user_id or not old_series or not new_series:
        return 0, []

    old_clean = old_series.strip()
    new_clean = new_series.strip()

    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT id, brand, model_name, car_number, color, series, quantity
            FROM cars
            WHERE user_id = ? AND lower(trim(series)) = lower(trim(?))
            ORDER BY id ASC
        """, (str(user_id), old_clean))
        rows = cursor.fetchall()
        affected = [dict(r) for r in rows]

        if not affected:
            return 0, []

        cursor.execute("""
            UPDATE cars
            SET series = ?
            WHERE user_id = ? AND lower(trim(series)) = lower(trim(?))
        """, (new_clean, str(user_id), old_clean))
        conn.commit()

        return len(affected), affected

def remove_car(car_id: int, user_id: str, remove_all: bool = False) -> tuple[bool, dict | None, str]:
    """
    Löscht ein Auto oder reduziert dessen Stückzahl.
    - Wenn quantity > 1 und remove_all=False: quantity = quantity - 1 (ID bleibt unverändert!).
    - Wenn quantity == 1 oder remove_all=True: Auto wird gelöscht und alle nachfolgenden IDs rücken um 1 auf.
    Rückgabe: (erfolg, car_dict, action_taken) ['reduced', 'deleted', 'not_found']
    """
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM cars WHERE id = ? AND user_id = ?", (car_id, str(user_id)))
        row = cursor.fetchone()
        if not row:
            return False, None, "not_found"

        car = dict(row)
        current_qty = car.get("quantity") or 1

        if current_qty > 1 and not remove_all:
            new_qty = current_qty - 1
            cursor.execute("UPDATE cars SET quantity = ? WHERE id = ?", (new_qty, car_id))
            conn.commit()
            car["quantity"] = new_qty
            return True, car, "reduced"
        else:
            cursor.execute("DELETE FROM cars WHERE id = ?", (car_id,))

            cursor.execute("SELECT id FROM cars WHERE id > ? ORDER BY id ASC", (car_id,))
            subsequent_rows = cursor.fetchall()
            for s_row in subsequent_rows:
                old_id = s_row["id"]
                cursor.execute("UPDATE cars SET id = ? WHERE id = ?", (old_id - 1, old_id))

            cursor.execute("SELECT MAX(id) as max_id FROM cars")
            max_row = cursor.fetchone()
            new_max = max_row["max_id"] if (max_row and max_row["max_id"] is not None) else 0

            cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='sqlite_sequence'")
            if cursor.fetchone():
                cursor.execute("UPDATE sqlite_sequence SET seq = ? WHERE name = 'cars'", (new_max,))

            conn.commit()
            return True, car, "deleted"

def get_stats(user_id: str = None) -> dict:
    """Gibt Statistiken für einen Nutzer zurück, sortiert nach den beliebtesten Automarken (z.B. Porsche, Mazda, Ferrari) und Typen."""
    cars = get_user_cars(user_id)
    if not cars:
        return {"total": 0, "distinct": 0, "brands": {}, "diecast_types": {}, "th_total": 0}

    make_counts = Counter()
    type_counts = Counter()
    th_total = 0
    total_cars = 0

    for c in cars:
        qty = c.get("quantity") or 1
        total_cars += qty
        make = c.get("make") or get_car_make(c.get("model_name", ""), c.get("brand", "Hot Wheels"))
        make_counts[make] += qty

        # Typ zählen (Hot Wheels, Matchbox, Diecast)
        raw_b = (c.get("brand") or "Hot Wheels").strip()
        if raw_b.lower() in ("hot wheels", "hotwheels", "hw"):
            t_name = "Hot Wheels"
        elif raw_b.lower() in ("matchbox", "mb"):
            t_name = "Matchbox"
        else:
            t_name = "Diecast"
        type_counts[t_name] += qty

        if c.get("hunt_status") in ("treasure_hunt", "super_treasure_hunt", "super_chase"):
            th_total += qty

    sorted_brands = dict(make_counts.most_common())
    sorted_types = dict(type_counts.most_common())

    return {
        "total": total_cars,
        "distinct": len(cars),
        "brands": sorted_brands,
        "diecast_types": sorted_types,
        "th_total": th_total
    }

# ==========================================
# EINSTELLUNGEN & PRIVATSPHÄRE
# ==========================================

def get_user_settings(user_id: str) -> dict:
    """Gibt die Einstellungen eines Nutzers zurück oder legt Standardwerte an."""
    uid = str(user_id)
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM user_settings WHERE user_id = ?", (uid,))
        row = cursor.fetchone()
        if row:
            res = dict(row)
            if "role" not in res or not res["role"]:
                res["role"] = "collector"
            if "scout_target_id" not in res:
                res["scout_target_id"] = ""
            return res
        cursor.execute("""
            INSERT OR IGNORE INTO user_settings (user_id, visibility, partner_id, wishlist_alerts, role, scout_target_id)
            VALUES (?, 'public', '', 1, 'collector', '')
        """, (uid,))
        conn.commit()
        return {"user_id": uid, "visibility": "public", "partner_id": "", "wishlist_alerts": 1, "role": "collector", "scout_target_id": ""}

def update_user_settings(user_id: str, visibility: str = None, partner_id: str = None, wishlist_alerts: int = None, role: str = None, scout_target_id: str = None) -> dict:
    """Aktualisiert die Einstellungen eines Nutzers."""
    current = get_user_settings(user_id)
    new_vis = visibility if visibility is not None else current.get("visibility", "public")
    new_partner = partner_id if partner_id is not None else current.get("partner_id", "")
    new_alerts = wishlist_alerts if wishlist_alerts is not None else current.get("wishlist_alerts", 1)
    new_role = role if role is not None else current.get("role", "collector")
    new_scout_target = scout_target_id if scout_target_id is not None else current.get("scout_target_id", "")

    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("""
            UPDATE user_settings 
            SET visibility = ?, partner_id = ?, wishlist_alerts = ?, role = ?, scout_target_id = ?, updated_at = CURRENT_TIMESTAMP
            WHERE user_id = ?
        """, (new_vis, new_partner, new_alerts, new_role, new_scout_target, str(user_id)))
        conn.commit()
    return {"user_id": str(user_id), "visibility": new_vis, "partner_id": new_partner, "wishlist_alerts": new_alerts, "role": new_role, "scout_target_id": new_scout_target}

def get_user_role(user_id: str) -> str:
    """Gibt 'collector' oder 'scout' zurück (Standard: collector)."""
    settings = get_user_settings(user_id)
    return settings.get("role", "collector")

def get_scout_target(user_id: str) -> str:
    """Gibt die Ziel-User-ID zurück, für die der Scout Ausschau hält."""
    settings = get_user_settings(user_id)
    target = settings.get("scout_target_id", "").strip()
    if target:
        return target
    partner = settings.get("partner_id", "").strip()
    if partner:
        return partner
    return ""

def get_all_collectors() -> list[dict]:
    """Gibt alle Nutzer zurück, die Sammler sind oder bereits Autos besitzen."""
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT DISTINCT user_id, user_name FROM cars WHERE user_id != ''")
        rows = cursor.fetchall()
        collectors = {str(row["user_id"]): row["user_name"] or f"Sammler {row['user_id']}" for row in rows}
        
        cursor.execute("SELECT user_id FROM user_settings WHERE role = 'collector'")
        for r in cursor.fetchall():
            uid = str(r["user_id"])
            if uid not in collectors:
                collectors[uid] = f"Sammler {uid}"
                
        return [{"user_id": uid, "user_name": name} for uid, name in collectors.items()]

def add_shopping_loot(scout_id: str, scout_name: str, target_user_id: str, target_user_name: str, brand: str, model_name: str, color: str = "", series: str = "", car_number: str = "", hunt_status: str = "none", image_url: str = "", notes: str = "") -> int:
    """Fügt ein im Laden gekauftes Auto zur Beuteliste für einen Sammler hinzu."""
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("""
            INSERT INTO shopping_loot (scout_id, scout_name, target_user_id, target_user_name, brand, model_name, color, series, car_number, hunt_status, image_url, notes, status)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending')
        """, (str(scout_id), scout_name, str(target_user_id), target_user_name, brand, model_name, color, series, car_number, hunt_status, image_url, notes))
        conn.commit()
        return cursor.lastrowid

def get_pending_loot(target_user_id: str = None, scout_id: str = None) -> list[dict]:
    """Gibt alle noch nicht vom Sammler übernommenen Beute-Autos zurück."""
    with get_connection() as conn:
        cursor = conn.cursor()
        if target_user_id:
            cursor.execute("SELECT * FROM shopping_loot WHERE target_user_id = ? AND status = 'pending' ORDER BY created_at ASC", (str(target_user_id),))
        elif scout_id:
            cursor.execute("SELECT * FROM shopping_loot WHERE scout_id = ? AND status = 'pending' ORDER BY created_at ASC", (str(scout_id),))
        else:
            cursor.execute("SELECT * FROM shopping_loot WHERE status = 'pending' ORDER BY created_at ASC")
        return [dict(row) for row in cursor.fetchall()]

def get_loot_item(loot_id: int) -> dict | None:
    """Holt einen bestimmten Beute-Eintrag anhand seiner ID."""
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM shopping_loot WHERE id = ?", (loot_id,))
        row = cursor.fetchone()
        return dict(row) if row else None

def update_loot_status(loot_id: int, status: str) -> bool:
    """Setzt den Status eines Beute-Autos auf 'claimed' oder 'dismissed'."""
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("UPDATE shopping_loot SET status = ? WHERE id = ?", (status, loot_id))
        conn.commit()
        return cursor.rowcount > 0

def delete_loot_item(loot_id: int) -> bool:
    """Löscht einen Eintrag aus der Beuteliste."""
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("DELETE FROM shopping_loot WHERE id = ?", (loot_id,))
        conn.commit()
        return cursor.rowcount > 0

def set_server_channel(guild_id: str, channel_id: str):
    """Speichert den konfigurierten Radar-Channel für einen Discord-Server."""
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("""
            INSERT INTO server_channels (guild_id, channel_id, updated_at)
            VALUES (?, ?, CURRENT_TIMESTAMP)
            ON CONFLICT(guild_id) DO UPDATE SET channel_id = excluded.channel_id, updated_at = CURRENT_TIMESTAMP
        """, (str(guild_id), str(channel_id)))
        conn.commit()

def get_server_channel(guild_id: str) -> str:
    """Holt den konfigurierten Radar-Channel für einen Discord-Server."""
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT channel_id FROM server_channels WHERE guild_id = ?", (str(guild_id),))
        row = cursor.fetchone()
        return row["channel_id"] if row else ""

def can_view_collection(owner_id: str, viewer_id: str) -> bool:
    """Prüft, ob der Viewer die Sammlung des Owners sehen darf."""
    owner_str = str(owner_id)
    viewer_str = str(viewer_id)
    if owner_str == viewer_str:
        return True

    viewer_settings = get_user_settings(viewer_str)
    # Wenn der Viewer ein Scout für diesen Owner ist:
    if viewer_settings.get("role") == "scout" and viewer_settings.get("scout_target_id") == owner_str:
        return True

    owner_settings = get_user_settings(owner_str)
    vis = owner_settings.get("visibility", "public")

    if vis == "public":
        return True
    elif vis == "partner":
        return (owner_settings.get("partner_id") == viewer_str) or (viewer_settings.get("partner_id") == owner_str)
    else:  # 'private'
        return False

def get_user_partner(user_id: str, fallback_env: str = "") -> str:
    """Ermittelt den verknüpften Partner eines Nutzers (aus DB oder Fallback aus .env)."""
    settings = get_user_settings(user_id)
    p_id = settings.get("partner_id", "").strip()
    if p_id:
        return p_id
    if fallback_env and fallback_env not in ("123456789012345678", "0", ""):
        return fallback_env.strip()
    return ""

# ==========================================
# WUNSCHLISTE & JAGDLISTE
# ==========================================

def add_to_wishlist(user_id: str, model_name: str, brand: str = "Hot Wheels", notes: str = "") -> int:
    """Fügt ein Modell zur Wunschliste eines Nutzers hinzu."""
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("""
            INSERT INTO wishlist (user_id, model_name, brand, notes, added_at)
            VALUES (?, ?, ?, ?, ?)
        """, (str(user_id), model_name.strip(), brand, notes.strip(), datetime.now().strftime("%Y-%m-%d %H:%M:%S")))
        new_id = cursor.lastrowid
        conn.commit()
        return new_id

def get_wishlist(user_id: str = None) -> list[dict]:
    """Gibt alle Einträge auf der Wunschliste eines Nutzers zurück (oder aller Nutzer)."""
    with get_connection() as conn:
        cursor = conn.cursor()
        if user_id:
            cursor.execute("SELECT * FROM wishlist WHERE user_id = ? ORDER BY id ASC", (str(user_id),))
        else:
            cursor.execute("SELECT * FROM wishlist ORDER BY id ASC")
        return [dict(r) for r in cursor.fetchall()]

def remove_from_wishlist(user_id: str, item_id_or_model: str) -> tuple[bool, str]:
    """Entfernt ein Modell anhand der ID oder des Modellnamens von der Wunschliste."""
    target = item_id_or_model.strip()
    with get_connection() as conn:
        cursor = conn.cursor()
        if target.isdigit():
            cursor.execute("SELECT * FROM wishlist WHERE user_id = ? AND id = ?", (str(user_id), int(target)))
            item = cursor.fetchone()
            if item:
                cursor.execute("DELETE FROM wishlist WHERE id = ?", (int(target),))
                conn.commit()
                return True, item["model_name"]
        else:
            cursor.execute("SELECT * FROM wishlist WHERE user_id = ? AND LOWER(model_name) LIKE ?", (str(user_id), f"%{target.lower()}%"))
            item = cursor.fetchone()
            if item:
                cursor.execute("DELETE FROM wishlist WHERE id = ?", (item["id"],))
                conn.commit()
                return True, item["model_name"]
        return False, ""

def check_wishlist_match(user_id: str, model_name: str) -> dict | None:
    """Prüft, ob ein gescanntes Modell auf der Wunschliste des Nutzers steht."""
    items = get_wishlist(user_id)
    if not items or not model_name:
        return None

    model_clean = model_name.strip().lower()
    for it in items:
        w_model = it["model_name"].strip().lower()
        if w_model in model_clean or model_clean in w_model:
            return it
        ratio = difflib.SequenceMatcher(None, model_clean, w_model).ratio()
        if ratio >= 0.70:
            return it
    return None

# ==========================================
# EXPORT & FILTER
# ==========================================

def export_collection_csv(user_id: str = None) -> str:
    """Exportiert die Autosammlung eines Nutzers als CSV-String (Excel-kompatibel mit Semikolon)."""
    cars = get_user_cars(user_id, sort_by_top_brands=True)
    output = io.StringIO()
    writer = csv.writer(output, delimiter=";", quoting=csv.QUOTE_MINIMAL)

    writer.writerow(["ID", "Typ", "Automarke", "Modell", "Reihe_Serie", "Sammlernummer", "Farbe", "Stueckzahl", "Hunt_Status", "Hinzugefuegt_Am"])

    for c in cars:
        writer.writerow([
            c.get("id", ""),
            c.get("brand", "Hot Wheels"),
            c.get("make", ""),
            c.get("model_name", ""),
            c.get("series", ""),
            c.get("car_number", ""),
            c.get("color", ""),
            c.get("quantity", 1),
            c.get("hunt_status", "none"),
            str(c.get("added_at", ""))[:19]
        ])

    return output.getvalue()

def get_filtered_cars(user_id: str = None, filter_query: str = "") -> list[dict]:
    """Gibt Autos eines Nutzers zurück, optional gefiltert nach Typ, Automarke, Hunt oder Modell."""
    cars = get_user_cars(user_id, sort_by_top_brands=True)
    if not filter_query or not filter_query.strip():
        return cars

    fq = filter_query.strip().lower()

    # Hunt filter
    if fq in ("th", "hunt", "treasure hunt", "treasure"):
        return [c for c in cars if c.get("hunt_status") in ("treasure_hunt", "super_treasure_hunt")]
    if fq in ("sth", "$th", "super", "super treasure hunt"):
        return [c for c in cars if c.get("hunt_status") == "super_treasure_hunt"]
    if fq in ("chase", "super chase"):
        return [c for c in cars if c.get("hunt_status") == "super_chase"]

    # Diecast Brand filter
    if fq in ("hot wheels", "hotwheels", "hw"):
        return [c for c in cars if (c.get("brand") or "").lower() in ("hot wheels", "hw")]
    if fq in ("matchbox", "mb"):
        return [c for c in cars if (c.get("brand") or "").lower() in ("matchbox", "mb")]
    if fq in ("diecast", "sonstige", "sonstiges"):
        return [c for c in cars if (c.get("brand") or "").lower() not in ("hot wheels", "matchbox")]

    # Automotive make / general search
    filtered = []
    for c in cars:
        make = (c.get("make") or "").lower()
        model = (c.get("model_name") or "").lower()
        series = (c.get("series") or "").lower()
        color = (c.get("color") or "").lower()
        num = (c.get("car_number") or "").lower()

        if fq == make or fq in make:
            filtered.append(c)
        elif fq in model or fq in series or fq in color or fq in num:
            filtered.append(c)
        else:
            if difflib.SequenceMatcher(None, fq, make).ratio() >= 0.75 or difflib.SequenceMatcher(None, fq, model).ratio() >= 0.70:
                filtered.append(c)
    return filtered

# HotWheels & Matchbox Radar Discord Bot - Setup & Anforderungen

Dieses Dokument fasst alle Voraussetzungen, Schritte und Zugangsdaten zusammen, die für die Inbetriebnahme des Bots benötigt werden.

---

## 1. Was der Nutzer vorbereiten / besorgen muss

### A. Discord Bot Token & Berechtigungen
1. Gehe auf das **[Discord Developer Portal](https://discord.com/developers/applications)**.
2. Klicke auf **"New Application"** und nenne sie z. B. `HotWheels-Radar`.
3. Gehe links auf **"Bot"**:
   - Klicke auf **"Reset Token"** und kopiere dir den Token. *(Diesen tragen wir gleich in die `.env`-Datei ein)*.
   - Aktiviere unter **"Privileged Gateway Intents"**:
     - `Message Content Intent` (damit der Bot Nachrichten und Bild-Anhänge lesen kann).
4. Gehe links auf **"OAuth2" -> "URL Generator"**:
   - Scopes: `bot`, `applications.commands`
   - Bot Permissions:
     - `Read Messages / View Channels`
     - `Send Messages`
     - `Attach Files`
     - `Embed Links`
     - `Read Message History`
     - `Add Reactions`
   - Kopiere den generierten Link und lade den Bot auf deinen Discord-Server ein.

### B. Google Gemini API-Key (Bild-KI)
1. Gehe auf **[Google AI Studio](https://aistudio.google.com/)**.
2. Erstelle einen kostenlosen **API-Key** ("Create API Key").
3. Kopiere den Key. *(Kommt ebenfalls in die `.env`)*.

### C. Discord Channel-ID & User-IDs
1. Aktiviere in Discord die Entwickler-Einstellungen (*User Settings -> Advanced -> Developer Mode*).
2. Mache einen Rechtsklick auf den Textkanal, in dem der Bot lauschen soll (z. B. `#hot-wheels`), und klicke auf **"Copy Channel ID"**.
3. Mache einen Rechtsklick auf dein Profil und das deiner Freundin und klicke jeweils auf **"Copy User ID"** (damit der Bot eure Sammlungen exakt zuordnen kann).

---

## 2. Geplante Projektstruktur
```text
hotwheels-bot/
├── .env                  # Enthält geheime Tokens & IDs (nicht teilen!)
├── .env.example          # Vorlage für Umgebungsvariablen
├── requirements.txt      # Notwendige Python-Bibliotheken
├── main.py               # Bot-Initialisierung und Start-Skript
├── database.py           # SQLite-Datenbankfunktionen (Sammlung speichern/abfragen)
├── vision.py             # Gemini API Anbindung zur Bildanalyse
├── cogs/
│   └── radar.py          # Discord-Event-Handler (Bilder empfangen, Embeds, Buttons)
└── SETUP_REQUIREMENTS.md # Diese Einrichtungs- und Anforderungsdatei
```

---

## 3. Benötigte Python-Bibliotheken
- `discord.py` >= 2.3.0
- `google-genai` (oder `google-generativeai`)
- `python-dotenv`
- `thefuzz` (für unscharfen Textabgleich von Automodellen)
- `Pillow` (Bildverarbeitung)

---

## 4. Nächste Schritte nach Erhalt der Keys
1. Projektordner `hotwheels-bot` in der IDE öffnen.
2. `.env` mit den Keys füllen (siehe `.env.example`).
3. Bot starten über `start_bot.bat` oder `python main.py`.

---

## 5. HotWheels Live Terminal Cockpit & Shortcuts
Der Bot verfügt über ein ressourcensparendes Terminal-Cockpit (~25-35 MB RAM, spart > 1 GB gegenüber der geöffneten IDE), das live im Konsolenfenster läuft:
- **`[S]` Sammlungs-Explorer**: Durchstöbere deine Autos mit ID, Marke, Modell, Farbe, Menge und Seltenheits-Badge direkt im Terminal (inkl. Seiten-Navigation `[N]` / `[P]`).
- **`[W]` Wunschliste**: Zeigt alle gesuchten Traum-Modelle und Kriterien aus der Datenbank an.
- **`[F]` Blitz-Suche**: Direktes Suchfeld im Terminal – tippe ein Modell ein (z. B. *Porsche 911*) und sieh sofort, ob du es bereits besitzt und in welcher Farbe.
- **`[B]` Audio-Alarm**: Schaltet einen akustischen Signalton (Beep) bei seltenen Treasure Hunts (`$TH`, `TH`, `Super Chase`) an oder aus.
- **`[E]` CSV-Export**: Exportiert mit einem Tastendruck deine gesamte Sammlung als Excel-kompatible `hotwheels_sammlung.csv`.
- **`[T]` Test-Scan**: Simuliert einen Erkennungs-Scan zur Diagnose von Anzeigen, Animationen und Tönen.
- **`[L]` Log-Modus**: Schaltet zwischen kompaktem (7 Zeilen) und großem Live-Log (14 Zeilen) um.
- **`[SPACE]` Pause / Freeze**: Hält das Bildschirm-Rendering an, um Logtexte entspannt zu lesen oder per Maus zu markieren und zu kopieren.
- **`[C]` Clear & Redraw**: Bereinigt das Konsolenfenster und zentriert das Cockpit neu.
- **`[H]` Hilfe**: Öffnet das interaktive Tastatur-Cheat-Sheet direkt im Terminal.
- **`[Q]` Beenden**: Fährt den Bot und das Dashboard sauber herunter.

---

## 6. Wichtige Discord-Befehle im Überblick
- **`/rolle` / `!rolle` *(oder `/start` / `/role`)*:** Öffnet das interaktive Rollen-Menü:
  - 🏎️ **Collector (Sammler):** Eigene Garage, volle Verwaltung (`/add`, `/bearbeiten`, `/loeschen`, `/stats`).
  - 🔍 **Scout (Mitbringer / Shopping-Buddy):** Hält im Laden Ausschau für einen Sammler, prüft dessen Garage, nutzt **`🛍️ Gekauft!`** und hat schlanke Befehle ohne Verwaltungs-Ballast.
- **`/beute` / `!beute` *(oder `/loot`)*:**
  - **Für Sammler:** Zeigt alle im Laden gekauften Autos an und importiert sie nacheinander mit vorausgefülltem Formular in die Sammlung.
  - **Für Scouts:** Zeigt alle von dir eingekauften Mitbringsel an.
- **`/radar_channel` / `!channel`:** Speichert den aktuellen Discord-Kanal als offiziellen Foto-Radar-Kanal für diesen Server (unterstützt Multi-Server-Betrieb).
- **`/sammlung` / `!sammlung`**: Öffnet deine Autosammlung im eleganten Card-Design (8 Modelle pro Seite, keine Textwüste mehr!).
  - 🔘 **Pfeile `◀️` / `▶️`**: Blättert durch deine Sammlung.
  - ✏️ **`Auto bearbeiten` Button & Dropdown-Menü**: Wähle ein beliebiges Auto aus, um sofort ein Formular zu öffnen und Infos (Farbe, Serie, Nummer, Menge, Hunt) nachträglich anzupassen.
  - 🔍 **`Details ansehen`**: Öffnet ein Auto mit Großansicht und allen Specs.
- **`/bearbeiten <id>` / `!bearbeiten <id>`**: Öffnet direkt das Bearbeitungs-Formular für ein Modell per ID.
- **`/auto <id>` / `!auto <id>`**: Zeigt ein einzelnes Auto im Detail mit Foto, Stückzahl und Aktions-Buttons (`Bearbeiten`, `Löschen`).
- **`/suche <begriff>` / `!suche <begriff>`**: Durchsucht deine Sammlung im Card-Format nach Modellen, Farben oder Serien (für Scouts wird automatisch die Sammlung des Sammlers durchsucht!).
- **`/stats` / `!stats`**: Zeigt deine Sammler-Statistiken, Gesamtzahl, Hunts und Top-Marken-Ranking.
- **`/wishlist` / `!wishlist`**: Verwaltet deine Jagd- und Wunschliste (schlägt bei Foto-Uploads im Laden Alarm).
- **`/buddy` / `!buddy`**: Verknüpft deinen Hunting-Buddy für gemeinsamen Duplikat-Check und Wunschlisten-Alarme.
- **`/export` / `!export`**: Exportiert deine Autosammlung als Excel-kompatible CSV-Datei.




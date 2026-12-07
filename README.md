# 🏎️ HotWheels & Matchbox Radar Bot – Hosting- & Start-Anleitung

Kurze Übersicht zum Einrichten und Betreiben des Bots auf einem externen Server (Linux oder Windows).

---

## 1. Benötigte Laufzeitumgebung
- **Python 3.10 oder neuer** (empfohlen: Python 3.11 / 3.12+)
- **pip** (Python-Paketmanager)

---

## 2. Installation der Pakete

Im Projektordner (`hotwheels-bot/`) eine virtuelle Umgebung anlegen und die Abhängigkeiten installieren:

**Linux / macOS:**
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

**Windows (PowerShell):**
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

---

## 3. Umgebungsvariablen (`.env`) konfigurieren

Vorlage kopieren:
```bash
cp .env.example .env
```

Folgende Werte in der `.env` eintragen:

| Variable | Pflicht? | Beschreibung |
| :--- | :---: | :--- |
| `DISCORD_BOT_TOKEN` | **Ja** | Bot-Token aus dem [Discord Developer Portal](https://discord.com/developers/applications) (*Bot → Reset Token*). |
| `GEMINI_API_KEY` | **Ja** *(für Foto-Scanner)* | Google AI Studio API-Key ([aistudio.google.com](https://aistudio.google.com/)) für die automatische Modellauto- & TH/STH-Erkennung per Foto. |
| `HOTWHEELS_CHANNEL_ID` | Optional | Standard-Kanal-ID für den Foto-Radar (kann alternativ auf jedem Server per `/radar_channel` gesetzt werden). |
| `USER_ID_RICHY` | Optional | Numerische Discord-User-ID des Haupt-Sammlers / Bot-Owners (für `!sync`, Scout-Fallback und Beute-Zuordnung). |
| `USER_ID_FREUNDIN` | Optional | Numerische Discord-User-ID eines verknüpften Hunting-Buddies (alternativ im Discord per `/buddy @User` verknüpfbar). |

---

## 4. Discord Developer Portal – Erforderliche Intents

Unter **Bot → Privileged Gateway Intents** im [Discord Developer Portal](https://discord.com/developers/applications):

- **Message Content Intent:** ✅ **MUSS AKTIVIERT SEIN** *(erforderlich für den automatischen Foto-Radar in Kanälen sowie `!`-Textbefehle)*
- **Presence Intent:** ❌ Nicht erforderlich
- **Server Members Intent:** ❌ Nicht erforderlich

> **Hinweis zu Bot-Berechtigungen (OAuth2 → URL Generator):**  
> Scopes: `bot`, `applications.commands`  
> Permissions: `View Channels`, `Send Messages`, `Embed Links`, `Attach Files`, `Read Message History`, `Add Reactions`

---

## 5. Bot starten (Dauerbetrieb)

**Direktstart:**
```bash
python main.py
```
*(Unter Linux ggf. `python3 main.py` bzw. mit aktivierter `.venv`.)*

> **Hinweis zum Server-Betrieb:**  
> Läuft der Bot ohne interaktives Terminal (z. B. als `systemd`-Service, Docker-Container oder `nohup`) oder mit `HOTWHEELS_HEADLESS=1`, deaktiviert das Terminal-Cockpit automatisch die Bildschirm-Animationen und schreibt saubere Logzeilen nach `stdout`. Die SQLite-Datenbank wird lokal als `hotwheels.db` gespeichert; das Single-Instance-Lock verhindert doppelte Bot-Prozesse (`bot_instance.lock`).

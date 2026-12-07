import os
import sys
import asyncio
import traceback
import discord
from discord import app_commands
from discord.ext import commands
from dotenv import load_dotenv
import database as db
from terminal_ui import HotWheelsTerminalDashboard

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

# Umgebungsvariablen aus .env im Projektordner laden
load_dotenv(os.path.join(BASE_DIR, ".env"))

TOKEN = os.getenv("DISCORD_BOT_TOKEN", "").strip()
if not TOKEN:
    print("[ERROR] DISCORD_BOT_TOKEN ist nicht in der .env-Datei gesetzt!")
    sys.exit(1)

# Verhindern, dass der Bot mehrfach gleichzeitig gestartet wird (Single-Instance Lock, plattformübergreifend)
lock_file = None


def ensure_single_instance():
    global lock_file
    lock_path = os.path.join(BASE_DIR, "bot_instance.lock")
    try:
        lock_file = open(lock_path, "w", encoding="utf-8")
        if sys.platform == "win32":
            import msvcrt
            msvcrt.locking(lock_file.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except (IOError, OSError):
        print("⚠️ HINWEIS: Eine andere Instanz von Hotwheels-Radar läuft bereits! Diese doppelte Instanz wird beendet.")
        sys.exit(0)
    except ImportError:
        pass


def release_single_instance():
    global lock_file
    if lock_file is not None:
        try:
            if sys.platform == "win32":
                import msvcrt
                msvcrt.locking(lock_file.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)
        except Exception:
            pass
        try:
            lock_file.close()
        except Exception:
            pass
        lock_file = None


ensure_single_instance()

# Intents konfigurieren (Message Content Intent wird für Foto-Radar und Prefix-Befehle benötigt)
intents = discord.Intents.default()
intents.message_content = True

bot = commands.Bot(command_prefix="!", intents=intents, help_command=None)
bot.dashboard = HotWheelsTerminalDashboard(bot)
bot._commands_synced = False


@bot.event
async def on_ready():
    # Terminal UI Dashboard aktualisieren
    if hasattr(bot, "dashboard"):
        bot.dashboard.start()
        bot.dashboard.log(f"Verbunden als {bot.user.name} ({len(bot.guilds)} Server)", category="INFO")
        bot.dashboard.trigger_update()

    # Status-Aktivität setzen
    activity = discord.Activity(type=discord.ActivityType.watching, name="nach Hot Wheels & Matchbox 👀")
    try:
        await bot.change_presence(activity=activity)
    except Exception:
        pass

    # Slash-Befehle (/) einmalig global mit Discord synchronisieren (verhindert doppelte Befehle & Reconnect-Spam)
    if not getattr(bot, "_commands_synced", False):
        try:
            synced = await bot.tree.sync()
            bot._commands_synced = True
            if hasattr(bot, "dashboard"):
                bot.dashboard.log(f"{len(synced)} globale Slash-Befehle (/) synchronisiert", category="INFO")
                bot.dashboard.trigger_update()
            print(f"[Slash Commands] {len(synced)} globale Befehle erfolgreich synchronisiert.")
        except Exception as e:
            if hasattr(bot, "dashboard"):
                bot.dashboard.log(f"Slash-Sync Fehler: {e}", category="ERR")
                bot.dashboard.trigger_update()
            print(f"[Slash Commands Error] {e}")


@bot.tree.error
async def on_app_command_error(interaction: discord.Interaction, error: app_commands.AppCommandError):
    """Fängt Fehler bei Slash-Befehlen ab, loggt sie sauber und gibt dem Nutzer Feedback."""
    original = getattr(error, "original", error)
    cmd_name = interaction.command.name if interaction.command else "Unbekannt"

    if isinstance(error, app_commands.CommandOnCooldown):
        msg = f"⏳ Bitte warte noch **{error.retry_after:.1f}s**, bevor du `/{cmd_name}` wieder nutzt."
    elif isinstance(error, app_commands.MissingPermissions):
        msg = "❌ Du hast nicht die nötigen Berechtigungen für diesen Befehl."
    elif isinstance(error, app_commands.BotMissingPermissions):
        missing = ", ".join(f"`{p}`" for p in error.missing_permissions)
        msg = f"❌ Mir fehlen folgende Berechtigungen: {missing}"
    else:
        if hasattr(bot, "dashboard"):
            bot.dashboard.log(f"Slash-Fehler (/{cmd_name}): {original}", category="ERR")
        print(f"[Slash Error] /{cmd_name}: {original}")
        traceback.print_exception(type(original), original, original.__traceback__)
        msg = f"⚠️ Fehler bei `/{cmd_name}`: `{original}`"

    if len(msg) > 1900:
        msg = msg[:1890] + "...`"

    try:
        if not interaction.response.is_done():
            await interaction.response.send_message(msg, ephemeral=True)
        else:
            await interaction.followup.send(msg, ephemeral=True)
    except Exception:
        pass


async def main():
    db.init_db()
    # Dashboard direkt beim Skriptstart anzeigen
    if hasattr(bot, "dashboard"):
        bot.dashboard.start()
        bot.dashboard.log("🏎️ Starte HotWheels Radar Bot...", category="INFO")
        bot.dashboard.log("Lade Module & initialisiere Cockpit...", category="INFO")

    async with bot:
        await bot.load_extension("cogs.radar")
        if hasattr(bot, "dashboard"):
            bot.dashboard.log("Verbinde mit Discord Gateway...", category="INFO")
            bot.dashboard.trigger_update()
        await bot.start(TOKEN)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\n[Bot] Wurde durch Benutzer beendet.")
    finally:
        if hasattr(bot, "dashboard"):
            bot.dashboard.stop()
        release_single_instance()

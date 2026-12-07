import os
import re
import asyncio
import io
import time
from urllib.parse import urlparse, parse_qs
import discord
from discord import app_commands
from discord.ext import commands
from vision import analyze_car_image_async
import database as db


async def _refresh_car_image_if_expired(bot: commands.Bot, car: dict) -> dict:
    """Prüft, ob eine gespeicherte Discord-CDN-Bild-URL abgelaufen ist, und lädt sie über die Quellnachricht nach."""
    if not car:
        return car
    image_url = car.get("image_url") or ""
    ch_id = str(car.get("source_channel_id") or "")
    msg_id = str(car.get("source_message_id") or "")
    if not image_url or not (ch_id.isdigit() and msg_id.isdigit()):
        return car

    try:
        ex_vals = parse_qs(urlparse(image_url).query).get("ex")
        if not ex_vals:
            return car
        expires_at = int(ex_vals[0], 16)
        if time.time() < expires_at - 3600:
            return car

        channel = bot.get_channel(int(ch_id)) or await bot.fetch_channel(int(ch_id))
        msg = await channel.fetch_message(int(msg_id))
        if msg and msg.attachments:
            fresh_url = msg.attachments[0].url
            if fresh_url and fresh_url != image_url:
                car["image_url"] = fresh_url
                if car.get("id"):
                    db.update_car_image_url(int(car["id"]), fresh_url)
    except Exception:
        pass
    return car


class CarActionView(discord.ui.View):
    def __init__(self, bot: commands.Bot, car_data: dict, image_url: str, existing_car: dict = None, is_scout: bool = False, target_user_id: str = "", target_user_name: str = "", source_channel_id: str = "", source_message_id: str = ""):
        super().__init__(timeout=300) # 5 Minuten Timeout
        self.bot = bot
        self.car_data = car_data
        self.image_url = image_url
        self.existing_car = existing_car
        self.is_scout = is_scout
        self.target_user_id = target_user_id
        self.target_user_name = target_user_name or "Sammler"
        self.source_channel_id = source_channel_id
        self.source_message_id = source_message_id

        if is_scout:
            # Scout-Modus: Primärer Button kauft das Auto für den Sammler
            buy_btn = discord.ui.Button(
                label=f"Gekauft für {self.target_user_name[:20]}!",
                style=discord.ButtonStyle.success,
                emoji="🛍️",
                row=0
            )
            buy_btn.callback = self.buy_for_target
            self.add_item(buy_btn)

            cancel_btn = discord.ui.Button(
                label="Nicht gekauft / Verwerfen",
                style=discord.ButtonStyle.secondary,
                emoji="❌",
                row=0
            )
            cancel_btn.callback = self.cancel
            self.add_item(cancel_btn)

            if self.existing_car:
                compare_btn = discord.ui.Button(
                    label=f"{self.target_user_name[:15]}s Auto ansehen",
                    style=discord.ButtonStyle.primary,
                    emoji="📸",
                    row=1
                )
                compare_btn.callback = self.show_existing_car
                self.add_item(compare_btn)

        else:
            # Collector-Modus: In eigene Sammlung aufnehmen
            add_btn = discord.ui.Button(
                label="In meine Sammlung aufnehmen",
                style=discord.ButtonStyle.success,
                emoji="✅",
                row=0
            )
            add_btn.callback = self.add_to_collection
            self.add_item(add_btn)

            # Option für Sammler: Als Mitbringsel für jemand anderen kaufen
            gift_btn = discord.ui.Button(
                label="Als Mitbringsel kaufen",
                style=discord.ButtonStyle.primary,
                emoji="🛍️",
                row=0
            )
            gift_btn.callback = self.buy_for_target
            self.add_item(gift_btn)

            cancel_btn = discord.ui.Button(
                label="Nicht gekauft / Verwerfen",
                style=discord.ButtonStyle.secondary,
                emoji="❌",
                row=0
            )
            cancel_btn.callback = self.cancel
            self.add_item(cancel_btn)

            if self.existing_car:
                compare_btn = discord.ui.Button(
                    label="Mein vorhandenes Auto ansehen",
                    style=discord.ButtonStyle.primary,
                    emoji="📸",
                    row=1
                )
                compare_btn.callback = self.show_existing_car
                self.add_item(compare_btn)

    async def show_existing_car(self, interaction: discord.Interaction):
        if not self.existing_car:
            await interaction.response.send_message("Kein vorhandenes Auto gefunden.", ephemeral=True)
            return

        await _refresh_car_image_if_expired(self.bot, self.existing_car)

        if hasattr(self.bot, "dashboard"):
            self.bot.dashboard.log(f"Vergleich aufgerufen: {self.existing_car.get('model_name')}", category="INFO")

        num_info = f"\n> 🔢 **Nummer:** `{self.existing_car.get('car_number')}`" if self.existing_car.get("car_number") else ""
        qty_info = f"\n> 📦 **Bestand:** **{self.existing_car.get('quantity', 1)}x** im Besitz" if self.existing_car.get("quantity", 1) > 1 else "\n> 📦 **Bestand:** 1x im Besitz"
        series_info = f"\n> 🏷️ **Serie:** *{self.existing_car.get('series')}*" if self.existing_car.get("series") else ""
        owner_label = f"{self.target_user_name}s" if self.is_scout else "Dein"
        embed = discord.Embed(
            title=f"📸 Vorhandenes Exemplar: {self.existing_car.get('brand')} {self.existing_car.get('model_name')}",
            color=discord.Color.blurple(),
            description=(
                f"**`#{self.existing_car.get('id')}`** **{self.existing_car.get('brand')} {self.existing_car.get('model_name')}**\n"
                f"────────────────────────────────────────\n"
                f"> 🎨 **Farbe:** {self.existing_car.get('color', 'Unbekannt')}"
                f"{series_info}{num_info}{qty_info}\n"
                f"> 📅 **Hinzugefügt:** {str(self.existing_car.get('added_at'))[:19]}"
            )
        )
        if self.existing_car.get("image_url"):
            embed.set_image(url=self.existing_car["image_url"])
            embed.set_footer(text=f"So sieht das in {owner_label} Sammlung gespeicherte Foto aus.")

        await interaction.response.send_message(
            content=f"🔍 Hier ist das Exemplar zum direkten Vergleich:",
            embed=embed,
            ephemeral=False
        )

    async def add_to_collection(self, interaction: discord.Interaction):
        user_id = str(interaction.user.id)
        user_name = interaction.user.display_name

        hunt = self.car_data.get("hunt_status", "none")
        badge = ""
        if hunt == "super_treasure_hunt":
            badge = " 💎 ($TH)"
        elif hunt == "treasure_hunt":
            badge = " 🔥 (TH)"
        elif hunt == "super_chase":
            badge = " ⭐ (Super Chase)"

        car_id, is_new, qty = db.add_car(
            user_id=user_id,
            user_name=user_name,
            brand=self.car_data.get("brand", "Hot Wheels"),
            model_name=self.car_data.get("model_name", "Unbekannt"),
            color=self.car_data.get("color", ""),
            series=self.car_data.get("series", ""),
            image_url=self.image_url,
            hunt_status=hunt,
            car_number=self.car_data.get("car_number", ""),
            quantity=1,
            source_channel_id=self.source_channel_id,
            source_message_id=self.source_message_id
        )

        if hasattr(self.bot, "dashboard"):
            log_txt = f"Gespeichert: #{car_id} {self.car_data.get('model_name')}" if is_new else f"Menge erhöht: #{car_id} {self.car_data.get('model_name')} ({qty}x)"
            self.bot.dashboard.trigger_update(log_txt, category="BUY")

        for child in self.children:
            child.disabled = True

        await interaction.response.edit_message(view=self)
        if is_new:
            msg = f"🎉 **{user_name}** hat den **{self.car_data.get('brand')} {self.car_data.get('model_name')}**{badge} ({self.car_data.get('color')}) zur Sammlung hinzugefügt! (ID: `#{car_id}`)"
        else:
            msg = f"📦 **{user_name}** besitzt das Modell **{self.car_data.get('brand')} {self.car_data.get('model_name')}**{badge} ({self.car_data.get('color')}) nun **{qty}x**! (Vorhandene ID: `#{car_id}`)"
        await interaction.followup.send(msg)

    async def buy_for_target(self, interaction: discord.Interaction):
        scout_id = str(interaction.user.id)
        scout_name = interaction.user.display_name
        target_id = self.target_user_id
        if not target_id:
            target_id = db.get_scout_target(scout_id)
            if not target_id:
                target_id = os.getenv("USER_ID_RICHY", "")
        if not target_id:
            target_id = scout_id

        target_name = self.target_user_name
        if not target_name or target_name == "Sammler":
            t_user = self.bot.get_user(int(target_id)) if (target_id and target_id.isdigit()) else None
            target_name = t_user.display_name if t_user else "Sammler"

        loot_id = db.add_shopping_loot(
            scout_id=scout_id,
            scout_name=scout_name,
            target_user_id=target_id,
            target_user_name=target_name,
            brand=self.car_data.get("brand", "Hot Wheels"),
            model_name=self.car_data.get("model_name", "Unbekannt"),
            color=self.car_data.get("color", ""),
            series=self.car_data.get("series", ""),
            car_number=self.car_data.get("car_number", ""),
            hunt_status=self.car_data.get("hunt_status", "none"),
            image_url=self.image_url
        )

        for child in self.children:
            child.disabled = True
        await interaction.response.edit_message(view=self)

        target_member = interaction.guild.get_member(int(target_id)) if (interaction.guild and target_id.isdigit()) else None
        target_mention = target_member.mention if target_member else f"<@{target_id}>"

        hunt = self.car_data.get("hunt_status", "none")
        badge = ""
        if hunt == "super_treasure_hunt":
            badge = " 💎 ($TH)"
        elif hunt == "treasure_hunt":
            badge = " 🔥 (TH)"
        elif hunt == "super_chase":
            badge = " ⭐ (Super Chase)"

        embed = discord.Embed(
            title=f"🛍️ Shopping-Beute gesichert! {self.car_data.get('brand')} {self.car_data.get('model_name')}{badge}",
            color=discord.Color.gold(),
            description=(
                f"🛒 **{scout_name}** hat im Laden ein Auto für dich eingepackt!\n\n"
                f"> 🏷️ **Modell:** **{self.car_data.get('brand')} {self.car_data.get('model_name')}**{badge}\n"
                f"> 🎨 **Farbe:** {self.car_data.get('color', 'Unbekannt')}\n"
                f"> 📦 **Serie:** {self.car_data.get('series', '–')}\n"
                f"> 🔢 **Nummer:** {self.car_data.get('car_number', '–')}\n\n"
                f"👉 **{target_name}**, klicke unten auf **„Zur Sammlung hinzufügen“**, um das Auto direkt in deine Garage aufzunehmen!"
            )
        )
        if self.image_url:
            embed.set_thumbnail(url=self.image_url)

        claim_view = LootClaimView(
            bot=self.bot,
            loot_id=loot_id,
            target_user_id=target_id,
            car_data=self.car_data,
            image_url=self.image_url
        )
        await interaction.followup.send(
            content=f"🔔 {target_mention}! **{scout_name}** hat Beute für dich mitgebracht! 🎉",
            embed=embed,
            view=claim_view
        )

    async def cancel(self, interaction: discord.Interaction):
        for child in self.children:
            child.disabled = True
        await interaction.response.edit_message(view=self)
        await interaction.followup.send("Alles klar, nicht zur Sammlung hinzugefügt.", ephemeral=True)


class LootClaimView(discord.ui.View):
    """View mit Button für den Sammler, um ein mitgebrachtes Auto in seine Sammlung aufzunehmen."""
    def __init__(self, bot: commands.Bot, loot_id: int, target_user_id: str, car_data: dict, image_url: str = ""):
        super().__init__(timeout=86400) # 24 Stunden aktiv
        self.bot = bot
        self.loot_id = loot_id
        self.target_user_id = target_user_id
        self.car_data = car_data
        self.image_url = image_url

    @discord.ui.button(label="Zur Sammlung hinzufügen", style=discord.ButtonStyle.success, emoji="📥")
    async def claim_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        uid = str(interaction.user.id)
        owner_id = os.getenv("USER_ID_RICHY", "")
        if uid != str(self.target_user_id) and uid != str(owner_id):
            await interaction.response.send_message("❌ Dieses Auto wurde für einen anderen Sammler gekauft.", ephemeral=True)
            return

        modal = ManualCarModal(
            bot=self.bot,
            brand=self.car_data.get("brand", "Hot Wheels"),
            author_id=interaction.user.id,
            parent_view=self,
            initial_series=self.car_data.get("series", ""),
            initial_model=self.car_data.get("model_name", ""),
            initial_number=self.car_data.get("car_number", ""),
            initial_color=self.car_data.get("color", ""),
            initial_hunt=self.car_data.get("hunt_status", "none"),
            image_url=self.image_url,
            loot_id=self.loot_id
        )
        await interaction.response.send_modal(modal)

    @discord.ui.button(label="Nicht behalten / Verwerfen", style=discord.ButtonStyle.secondary, emoji="🗑️")
    async def dismiss_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        uid = str(interaction.user.id)
        owner_id = os.getenv("USER_ID_RICHY", "")
        if uid != str(self.target_user_id) and uid != str(owner_id):
            await interaction.response.send_message("❌ Nur der Sammler kann dieses Mitbringsel verwerfen.", ephemeral=True)
            return

        db.update_loot_status(self.loot_id, "dismissed")
        for child in self.children:
            child.disabled = True
        await interaction.response.edit_message(view=self)
        await interaction.followup.send("🗑️ Auto wurde aus der Beuteliste verworfen.", ephemeral=True)


class NextLootView(discord.ui.View):
    """View zum schrittweisen Importieren mehrerer gekaufter Autos aus dem Einkaufskorb."""
    def __init__(self, bot: commands.Bot, target_user_id: str, next_loot: dict, remaining_count: int):
        super().__init__(timeout=300)
        self.bot = bot
        self.target_user_id = target_user_id
        self.next_loot = next_loot
        self.remaining_count = remaining_count

    @discord.ui.button(label="Nächstes Auto importieren", style=discord.ButtonStyle.primary, emoji="📥")
    async def import_next(self, interaction: discord.Interaction, button: discord.ui.Button):
        uid = str(interaction.user.id)
        owner_id = os.getenv("USER_ID_RICHY", "")
        if uid != str(self.target_user_id) and uid != str(owner_id):
            await interaction.response.send_message("❌ Nur der Sammler kann dieses Auto importieren.", ephemeral=True)
            return

        modal = ManualCarModal(
            bot=self.bot,
            brand=self.next_loot.get("brand", "Hot Wheels"),
            author_id=interaction.user.id,
            parent_view=self,
            initial_series=self.next_loot.get("series", ""),
            initial_model=self.next_loot.get("model_name", ""),
            initial_number=self.next_loot.get("car_number", ""),
            initial_color=self.next_loot.get("color", ""),
            initial_hunt=self.next_loot.get("hunt_status", "none"),
            image_url=self.next_loot.get("image_url", ""),
            loot_id=self.next_loot["id"]
        )
        await interaction.response.send_modal(modal)

    @discord.ui.button(label="Erstmal fertig / Später", style=discord.ButtonStyle.secondary, emoji="✅")
    async def finish(self, interaction: discord.Interaction, button: discord.ui.Button):
        for child in self.children:
            child.disabled = True
        await interaction.response.edit_message(view=self)
        await interaction.followup.send("Alles klar! Du kannst verbleibende Autos jederzeit mit `/beute` einsehen und importieren.", ephemeral=True)


class RoleSelectView(discord.ui.View):
    """Onboarding-Menü zur Wahl zwischen Collector und Scout."""
    def __init__(self, bot: commands.Bot, user_id: int):
        super().__init__(timeout=180)
        self.bot = bot
        self.user_id = user_id

    @discord.ui.button(label="Ich bin Sammler (Collector)", style=discord.ButtonStyle.primary, emoji="🏎️", row=0)
    async def choose_collector(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.user.id != self.user_id:
            await interaction.response.send_message("❌ Dies ist nicht dein Menü.", ephemeral=True)
            return

        db.update_user_settings(str(self.user_id), role="collector")
        for child in self.children:
            child.disabled = True
        await interaction.response.edit_message(view=self)

        embed = discord.Embed(
            title="🏎️ Rolle festgelegt: Sammler (Collector)!",
            color=discord.Color.green(),
            description=(
                f"Perfekt, {interaction.user.mention}! Du bist nun als **Sammler** eingetragen.\n\n"
                f"**Deine Befehle & Möglichkeiten:**\n"
                f"• `/add` – Autos manuell oder per Klick-Formular eintragen\n"
                f"• 📸 Schicke ein Foto in den Radar-Kanal – der Bot erkennt Modell, TH/STH & Duplikate\n"
                f"• `/sammlung` – Durchsuche deine persönliche Garage mit Filtern\n"
                f"• `/stats` – Sieh Statistiken deiner Sammlung & Top-Marken\n"
                f"• `/wishlist` – Pflege deine Wunschliste für seltene Modelle\n"
                f"• `/bearbeiten` & `/loeschen` – Verwalte deinen Fuhrpark"
            )
        )
        await interaction.followup.send(embed=embed)

    @discord.ui.button(label="Ich bin Scout (Mitbringer)", style=discord.ButtonStyle.success, emoji="🔍", row=0)
    async def choose_scout(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.user.id != self.user_id:
            await interaction.response.send_message("❌ Dies ist nicht dein Menü.", ephemeral=True)
            return

        for child in self.children:
            child.disabled = True
        await interaction.response.edit_message(view=self)

        collectors = db.get_all_collectors()
        richy_id = os.getenv("USER_ID_RICHY", "")
        if not collectors and richy_id:
            collectors = [{"user_id": richy_id, "user_name": "Richy"}]

        view = ScoutTargetSelectView(self.bot, self.user_id, collectors)
        embed = discord.Embed(
            title="🔍 Scout-Setup: Für wen hältst du Ausschau?",
            color=discord.Color.blue(),
            description=(
                f"Als **Scout** hilfst du einem Sammler beim Einkaufen im Laden! 🛒\n\n"
                f"👉 **Wähle unten den Sammler aus, dessen Sammlung du prüfen möchtest:**"
            )
        )
        await interaction.followup.send(embed=embed, view=view)

    @discord.ui.button(label="Aktueller Status", style=discord.ButtonStyle.secondary, emoji="ℹ️", row=0)
    async def check_status(self, interaction: discord.Interaction, button: discord.ui.Button):
        settings = db.get_user_settings(str(self.user_id))
        role = settings.get("role", "collector")
        t_id = settings.get("scout_target_id", "")
        t_user = self.bot.get_user(int(t_id)) if (t_id and t_id.isdigit()) else None
        t_name = t_user.display_name if t_user else (f"`ID: {t_id}`" if t_id else "Noch nicht gewählt (Fallback: Owner)")

        if role == "scout":
            txt = f"🔍 Du bist als **Scout** registriert.\n🎯 Du hältst Ausschau für: **{t_name}**"
        else:
            txt = "🏎️ Du bist als **Sammler (Collector)** registriert mit eigener Garage."

        await interaction.response.send_message(txt, ephemeral=True)


class ScoutTargetSelect(discord.ui.Select):
    def __init__(self, bot: commands.Bot, scout_id: int, collectors: list[dict]):
        self.bot = bot
        self.scout_id = scout_id
        options = []
        for c in collectors[:25]:
            uid = str(c["user_id"])
            uname = c.get("user_name") or f"Sammler {uid}"
            options.append(
                discord.SelectOption(
                    label=uname[:100],
                    value=uid,
                    description=f"Sammlung von {uname} prüfen",
                    emoji="🏎️"
                )
            )
        if not options:
            options.append(discord.SelectOption(label="Richy (Owner)", value=os.getenv("USER_ID_RICHY", "0"), emoji="👑"))

        super().__init__(
            placeholder="Wähle deinen Sammler aus...",
            min_values=1,
            max_values=1,
            options=options
        )

    async def callback(self, interaction: discord.Interaction):
        if interaction.user.id != self.scout_id:
            await interaction.response.send_message("❌ Dies ist nicht dein Menü.", ephemeral=True)
            return

        target_id = self.values[0]
        db.update_user_settings(str(self.scout_id), role="scout", scout_target_id=target_id)

        target_user = self.bot.get_user(int(target_id)) if target_id.isdigit() else None
        target_name = target_user.display_name if target_user else "deinem Sammler"

        for item in self.view.children:
            item.disabled = True
        await interaction.response.edit_message(view=self.view)

        embed = discord.Embed(
            title="🎯 Scout erfolgreich verknüpft!",
            color=discord.Color.green(),
            description=(
                f"Klasse, {interaction.user.mention}! Du bist nun als **Scout** für **{target_name}** aktiv. 🏎️💨\n\n"
                f"**Wie du im Laden nach Autos schaust:**\n"
                f"• 📸 **Foto im Kanal schicken:** Der Bot analysiert das Auto und sagt dir sofort, ob **{target_name}** es schon hat!\n"
                f"• 🛍️ **Gekauft-Button:** Klicke einfach auf `🛍️ Gekauft!`, wenn du das Auto mitnimmst – {target_name} wird automatisch gepingt.\n"
                f"• 🔎 `/suche <Name>` – Prüft blitzschnell, ob {target_name} ein bestimmtes Modell besitzt.\n"
                f"• 🎯 `/wishlist` – Zeigt dir die Wunschliste von {target_name}."
            )
        )
        await interaction.followup.send(embed=embed)


class ScoutTargetSelectView(discord.ui.View):
    def __init__(self, bot: commands.Bot, scout_id: int, collectors: list[dict]):
        super().__init__(timeout=180)
        self.add_item(ScoutTargetSelect(bot, scout_id, collectors))


class SeriesSelect(discord.ui.Select):
    """Dropdown zur schnellen Auswahl einer bereits vorhandenen Serie."""
    def __init__(self, user_series: list[str], selected_series: str = "", placeholder: str = "🏷️ Serie auswählen (optional)...", row: int = 0):
        self.user_series = user_series
        options = [
            discord.SelectOption(
                label="Keine / Neue Serie im Formular tippen",
                value="__none__",
                description="Serie frei im Formular-Fenster eingeben",
                emoji="✏️",
                default=(selected_series == "" or selected_series == "__none__")
            )
        ]
        for s in user_series[:24]:
            options.append(
                discord.SelectOption(
                    label=s[:100],
                    value=s[:100],
                    description="Bereits in deiner Sammlung vorhanden",
                    emoji="🏷️",
                    default=(s == selected_series)
                )
            )
        super().__init__(
            placeholder=placeholder[:100],
            min_values=1,
            max_values=1,
            options=options,
            row=row
        )

    async def callback(self, interaction: discord.Interaction):
        view = self.view
        author_id = getattr(view, "author_id", None) or getattr(view, "user_id", None)
        if author_id and interaction.user.id != author_id:
            await interaction.response.send_message("❌ Bitte starte deine eigene Sitzung mit `!add`.", ephemeral=True)
            return

        chosen = self.values[0]
        if chosen == "__none__":
            view.selected_series = ""
            msg = "✏️ Keine Serie vorausgewählt. Du kannst sie gleich im Formular frei eingeben."
        else:
            view.selected_series = chosen
            msg = f"✅ Serie vorausgewählt: **{chosen}**!\nKlicke jetzt auf den Auto-Typ (z.B. Hot Wheels), um das Formular mit dieser Serie zu öffnen."

        for opt in self.options:
            opt.default = (opt.value == chosen)

        await interaction.response.edit_message(view=view)
        await interaction.followup.send(msg, ephemeral=True)


class ManualCarModal(discord.ui.Modal):
    def __init__(self, bot: commands.Bot, brand: str = "Hot Wheels", author_id: int = 0, session_count: int = 1, parent_view: discord.ui.View | None = None, initial_series: str = "", initial_model: str = "", initial_number: str = "", initial_color: str = "", initial_hunt: str = "none", image_url: str = "", loot_id: int | None = None):
        clean_brand = brand if brand in ("Hot Wheels", "Matchbox", "Diecast") else "Hot Wheels"
        super().__init__(title=f"{clean_brand} eintragen", timeout=300)
        self.bot = bot
        self.brand = clean_brand
        self.author_id = author_id
        self.session_count = session_count
        self.parent_view = parent_view
        self.initial_series = initial_series
        self.image_url = image_url
        self.loot_id = loot_id

        self.model_name = discord.ui.TextInput(
            label="Modellname",
            default=initial_model,
            placeholder="z.B. Porsche GT3 RS, Mad Manga, Nissan GT-R...",
            required=True,
            max_length=100
        )
        self.add_item(self.model_name)

        user_series = db.get_user_series(str(author_id)) if author_id else []
        if len(user_series) >= 2:
            placeholder_hint = f"z.B. {user_series[0]}, {user_series[1]}... (optional)"
        elif user_series:
            placeholder_hint = f"z.B. {user_series[0]}... (optional)"
        else:
            placeholder_hint = "z.B. HW Exotics, Moving Parts, MBX City... (optional)"

        self.series = discord.ui.TextInput(
            label="Reihe / Serie",
            default=initial_series,
            placeholder=placeholder_hint[:100],
            required=False,
            max_length=100
        )
        self.add_item(self.series)

        self.car_number = discord.ui.TextInput(
            label="Sammlernummer",
            default=initial_number,
            placeholder="z.B. 14/250 oder 3/10 (optional)",
            required=False,
            max_length=30
        )
        self.add_item(self.car_number)

        self.color = discord.ui.TextInput(
            label="Farbe & Design",
            default=initial_color,
            placeholder="z.B. Weiß, Schwarz matt... (optional)",
            required=False,
            max_length=100
        )
        self.add_item(self.color)

        hunt_hint = ""
        if initial_hunt == "super_treasure_hunt":
            hunt_hint = " sth"
        elif initial_hunt == "treasure_hunt":
            hunt_hint = " th"
        elif initial_hunt == "super_chase":
            hunt_hint = " chase"

        self.quantity_and_hunt = discord.ui.TextInput(
            label="Stückzahl & Hunt (z.B. 2 oder th)",
            placeholder="Standard: 1 (optional: Zahl wie 2 oder STH, TH, MB, HW)",
            default=f"1{hunt_hint}".strip(),
            required=False,
            max_length=30
        )
        self.add_item(self.quantity_and_hunt)

    async def on_submit(self, interaction: discord.Interaction):
        # Vorherige Buttons der Sitzung deaktivieren, falls vorhanden
        if self.parent_view and hasattr(self.parent_view, "message") and self.parent_view.message:
            try:
                for item in self.parent_view.children:
                    item.disabled = True
                await self.parent_view.message.edit(view=self.parent_view)
            except Exception:
                pass

        user_id = str(interaction.user.id)
        user_name = interaction.user.display_name
        model = self.model_name.value.strip()
        series_val = self.series.value.strip()
        num_val = self.car_number.value.strip()
        color_val = self.color.value.strip() or "Unbekannt"

        raw_qh = self.quantity_and_hunt.value.strip().lower()

        # Stückzahl extrahieren
        qty_match = re.search(r"\b(\d+)\b", raw_qh)
        qty_to_add = int(qty_match.group(1)) if (qty_match and int(qty_match.group(1)) > 0) else 1

        # Hunt-Status extrahieren
        hunt = "none"
        if any(x in raw_qh for x in ("super", "sth", "$th")):
            hunt = "super_treasure_hunt"
        elif any(x in raw_qh for x in ("th", "hunt")):
            hunt = "treasure_hunt"
        elif "chase" in raw_qh:
            hunt = "super_chase"

        # Typ-Erkennung / Override falls im Textfeld angegeben
        final_brand = self.brand
        if any(x in raw_qh for x in ("matchbox", "mb")):
            final_brand = "Matchbox"
        elif any(x in raw_qh for x in ("diecast", "sonstige", "sonstiges")):
            final_brand = "Diecast"
        elif any(x in raw_qh for x in ("hot wheels", "hotwheels", "hw")):
            final_brand = "Hot Wheels"

        car_id, is_new, qty = db.add_car(
            user_id=user_id,
            user_name=user_name,
            brand=final_brand,
            model_name=model,
            color=color_val,
            series=series_val,
            image_url=self.image_url or "",
            hunt_status=hunt,
            car_number=num_val,
            quantity=qty_to_add
        )

        if self.loot_id:
            db.update_loot_status(self.loot_id, "claimed")

        if hasattr(self.bot, "dashboard"):
            log_txt = f"Gespeichert: #{car_id} {final_brand} {model} ({qty_to_add}x)" if is_new else f"Menge erhöht: #{car_id} {final_brand} {model} (+{qty_to_add} -> {qty}x)"
            self.bot.dashboard.trigger_update(log_txt, category="BUY")

        badge = ""
        if hunt == "super_treasure_hunt":
            badge = " 💎 ($TH)"
        elif hunt == "treasure_hunt":
            badge = " 🔥 (TH)"
        elif hunt == "super_chase":
            badge = " ⭐ (Super Chase)"

        brand_icons = {"Hot Wheels": "🔥", "Matchbox": "📦", "Diecast": "🚗"}
        b_icon = brand_icons.get(final_brand, "🚗")

        if is_new:
            qty_info = f" ({qty} Stück)" if qty > 1 else ""
            embed = discord.Embed(
                title=f"✅ Auto erfolgreich gespeichert! (ID: `#{car_id}`)",
                color=discord.Color.green(),
                description=(
                    f"**{b_icon} {final_brand} {model}**{badge}{qty_info} wurde zu deiner Sammlung hinzugefügt.\n\n"
                    f"👉 **Bist du fertig oder möchtest du weitere Autos hinzufügen?**"
                )
            )
        else:
            embed = discord.Embed(
                title=f"📦 Doppeltes Modell! Jetzt {qty}x vorhanden (ID: `#{car_id}`)",
                color=discord.Color.green(),
                description=(
                    f"**{b_icon} {final_brand} {model}**{badge} war bereits in deiner Sammlung vorhanden. "
                    f"Es wurden **+{qty_to_add} Stück** hinzugefügt (Gesamt: **{qty}x**, keine neue ID vergeben).\n\n"
                    f"👉 **Bist du fertig oder möchtest du weitere Autos hinzufügen?**"
                )
            )

        embed.add_field(name="🏷️ Typ / Marke", value=f"{b_icon} {final_brand}", inline=True)
        if series_val:
            embed.add_field(name="📦 Serie / Reihe", value=series_val, inline=True)
        if num_val:
            embed.add_field(name="🔢 Nummer", value=num_val, inline=True)
        if color_val:
            embed.add_field(name="🎨 Farbe", value=color_val, inline=True)
        embed.add_field(name="🔢 Gesamtbestand", value=f"**{qty} Stück**", inline=True)

        if self.image_url:
            embed.set_thumbnail(url=self.image_url)

        if self.loot_id:
            # Prüfen, ob noch weitere Mitbringsel im Korb liegen
            pending_loot = db.get_pending_loot(target_user_id=user_id)
            if pending_loot:
                next_car = pending_loot[0]
                embed.add_field(
                    name="📦 Weitere Mitbringsel im Korb!",
                    value=f"Du hast noch **{len(pending_loot)}** weitere Autos in deiner Beuteliste.\n👉 Nächstes: **{next_car['brand']} {next_car['model_name']}**",
                    inline=False
                )
                followup_view = NextLootView(
                    bot=self.bot,
                    target_user_id=user_id,
                    next_loot=next_car,
                    remaining_count=len(pending_loot)
                )
            else:
                embed.add_field(
                    name="🎉 Alle Mitbringsel importiert!",
                    value="Alle eingekauften Autos befinden sich nun in deiner Sammlung.",
                    inline=False
                )
                followup_view = AddCarFollowupView(
                    bot=self.bot,
                    author_id=interaction.user.id,
                    current_brand=final_brand,
                    session_count=self.session_count,
                    last_series=series_val
                )
        else:
            if series_val:
                embed.set_footer(text=f"💡 Serie '{series_val}' ist für weitere Autos dieser Runde vorausgewählt!")
            followup_view = AddCarFollowupView(
                bot=self.bot,
                author_id=interaction.user.id,
                current_brand=final_brand,
                session_count=self.session_count,
                last_series=series_val
            )

        await interaction.response.send_message(embed=embed, view=followup_view)
        try:
            followup_view.message = await interaction.original_response()
        except Exception:
            pass


class AddCarFollowupView(discord.ui.View):
    """Interaktive Nachfrage nach dem Hinzufügen: Weiteres Auto oder Fertig?"""
    def __init__(self, bot: commands.Bot, author_id: int, current_brand: str = "Hot Wheels", session_count: int = 1, last_series: str = ""):
        super().__init__(timeout=300)
        self.bot = bot
        self.author_id = author_id
        self.current_brand = current_brand
        self.session_count = session_count
        self.last_series = last_series
        self.selected_series = last_series
        self.message = None

        brand_icons = {"Hot Wheels": "🔥", "Matchbox": "📦", "Diecast": "🚗"}

        # Serien-Vorschläge als Dropdown in Row 0
        user_series = db.get_user_series(str(author_id))
        if user_series:
            ph = f"🏷️ Serie ändern (aktuell: {last_series})" if last_series else "🏷️ Serie auswählen (optional)..."
            self.add_item(SeriesSelect(user_series, selected_series=self.selected_series, placeholder=ph[:100], row=0))

        # Button 1: Weiteres Auto desselben Typs (Serie wird automatisch übernommen!)
        btn_same = discord.ui.Button(
            label=f"Weiteres {current_brand}",
            style=discord.ButtonStyle.success,
            emoji="➕",
            row=1
        )
        btn_same.callback = self.add_same_brand
        self.add_item(btn_same)

        # Button 2: Fertig
        btn_done = discord.ui.Button(
            label="Fertig",
            style=discord.ButtonStyle.primary,
            emoji="✅",
            row=1
        )
        btn_done.callback = self.finish_session
        self.add_item(btn_done)

        # Buttons für alternative Typen in Row 2
        other_brands = [b for b in ["Hot Wheels", "Matchbox", "Diecast"] if b != current_brand]
        for b in other_brands:
            b_icon = brand_icons.get(b, "🚗")
            btn_other = discord.ui.Button(
                label=f"Neues {b}",
                style=discord.ButtonStyle.secondary,
                emoji=b_icon,
                row=2
            )
            btn_other.callback = self._make_brand_callback(b)
            self.add_item(btn_other)

    def _make_brand_callback(self, brand: str):
        async def callback(interaction: discord.Interaction):
            if interaction.user.id != self.author_id:
                await interaction.response.send_message("Bitte starte deine eigene Sitzung mit `!add`.", ephemeral=True)
                return
            modal = ManualCarModal(
                self.bot,
                brand=brand,
                author_id=self.author_id,
                session_count=self.session_count + 1,
                parent_view=self,
                initial_series=self.selected_series
            )
            await interaction.response.send_modal(modal)
        return callback

    async def add_same_brand(self, interaction: discord.Interaction):
        if interaction.user.id != self.author_id:
            await interaction.response.send_message("Bitte starte deine eigene Sitzung mit `!add`.", ephemeral=True)
            return
        modal = ManualCarModal(
            self.bot,
            brand=self.current_brand,
            author_id=self.author_id,
            session_count=self.session_count + 1,
            parent_view=self,
            initial_series=self.selected_series
        )
        await interaction.response.send_modal(modal)

    async def finish_session(self, interaction: discord.Interaction):
        if interaction.user.id != self.author_id:
            await interaction.response.send_message("Bitte starte deine eigene Sitzung mit `!add`.", ephemeral=True)
            return
        for item in self.children:
            item.disabled = True

        embed = interaction.message.embeds[0] if (interaction.message and interaction.message.embeds) else None
        if embed:
            embed.set_footer(text=f"🏁 Eintragen abgeschlossen • Insgesamt {self.session_count} Auto(s) in dieser Runde hinzugefügt.")
            await interaction.response.edit_message(embed=embed, view=self)
        else:
            await interaction.response.edit_message(view=self)

        await interaction.followup.send(
            f"🎉 **Eintragen abgeschlossen!** Du hast in dieser Runde **{self.session_count}** Modell(e) hinzugefügt.\n"
            f"💡 *Tipp:* Mit `!sammlung` kannst du deine Autos ansehen oder mit `!stats` dein Marken-Ranking prüfen!",
            ephemeral=True
        )

    async def on_timeout(self):
        for item in self.children:
            item.disabled = True
        if self.message:
            try:
                await self.message.edit(view=self)
            except Exception:
                pass


class ManualAddView(discord.ui.View):
    def __init__(self, bot: commands.Bot, user_id: int):
        super().__init__(timeout=180)
        self.bot = bot
        self.author_id = user_id
        self.user_id = user_id
        self.message = None
        self.selected_series = ""

        # Serien-Vorschläge als Dropdown in Row 0
        user_series = db.get_user_series(str(user_id))
        if user_series:
            self.add_item(SeriesSelect(user_series, selected_series="", placeholder="🏷️ Serie aus deiner Sammlung wählen (optional)...", row=0))

        # Brand Buttons in Row 1
        btn_hw = discord.ui.Button(label="Hot Wheels", style=discord.ButtonStyle.primary, emoji="🔥", row=1)
        btn_hw.callback = self.add_hw
        self.add_item(btn_hw)

        btn_mb = discord.ui.Button(label="Matchbox", style=discord.ButtonStyle.success, emoji="📦", row=1)
        btn_mb.callback = self.add_mb
        self.add_item(btn_mb)

        btn_diecast = discord.ui.Button(label="Diecast (Sonstige)", style=discord.ButtonStyle.secondary, emoji="🚗", row=1)
        btn_diecast.callback = self.add_diecast
        self.add_item(btn_diecast)

    async def add_hw(self, interaction: discord.Interaction):
        if interaction.user.id != self.user_id:
            await interaction.response.send_message("Bitte starte deinen eigenen Befehl mit `!add`.", ephemeral=True)
            return
        modal = ManualCarModal(self.bot, brand="Hot Wheels", author_id=self.user_id, session_count=1, parent_view=self, initial_series=self.selected_series)
        await interaction.response.send_modal(modal)

    async def add_mb(self, interaction: discord.Interaction):
        if interaction.user.id != self.user_id:
            await interaction.response.send_message("Bitte starte deinen eigenen Befehl mit `!add`.", ephemeral=True)
            return
        modal = ManualCarModal(self.bot, brand="Matchbox", author_id=self.user_id, session_count=1, parent_view=self, initial_series=self.selected_series)
        await interaction.response.send_modal(modal)

    async def add_diecast(self, interaction: discord.Interaction):
        if interaction.user.id != self.user_id:
            await interaction.response.send_message("Bitte starte deinen eigenen Befehl mit `!add`.", ephemeral=True)
            return
        modal = ManualCarModal(self.bot, brand="Diecast", author_id=self.user_id, session_count=1, parent_view=self, initial_series=self.selected_series)
        await interaction.response.send_modal(modal)

    async def on_timeout(self):
        for item in self.children:
            item.disabled = True
        if self.message:
            try:
                await self.message.edit(view=self)
            except Exception:
                pass


class DeleteConfirmView(discord.ui.View):
    def __init__(self, bot: commands.Bot, car: dict, author_id: int):
        super().__init__(timeout=60)
        self.bot = bot
        self.car = car
        self.author_id = author_id
        qty = car.get("quantity") or 1

        if qty > 1:
            btn_reduce = discord.ui.Button(
                label=f"1 Exemplar entfernen ({qty - 1}x verbleiben)",
                style=discord.ButtonStyle.primary,
                emoji="➖",
                row=0
            )
            btn_reduce.callback = self.reduce_one
            self.add_item(btn_reduce)

            btn_delete_all = discord.ui.Button(
                label=f"Alle {qty}x komplett löschen",
                style=discord.ButtonStyle.danger,
                emoji="🗑️",
                row=0
            )
            btn_delete_all.callback = self.delete_all
            self.add_item(btn_delete_all)
        else:
            btn_delete = discord.ui.Button(
                label="Ja, endgültig löschen",
                style=discord.ButtonStyle.danger,
                emoji="🗑️",
                row=0
            )
            btn_delete.callback = self.delete_all
            self.add_item(btn_delete)

        btn_cancel = discord.ui.Button(
            label="Abbrechen",
            style=discord.ButtonStyle.secondary,
            emoji="❌",
            row=1
        )
        btn_cancel.callback = self.cancel_delete
        self.add_item(btn_cancel)

    async def reduce_one(self, interaction: discord.Interaction):
        if interaction.user.id != self.author_id:
            await interaction.response.send_message("Nur die Person, die den Befehl aufgerufen hat, kann das bestätigen.", ephemeral=True)
            return

        user_id = str(interaction.user.id)
        success, car_info, action = db.remove_car(self.car["id"], user_id, remove_all=False)

        for child in self.children:
            child.disabled = True

        if success and action == "reduced":
            if hasattr(self.bot, "dashboard"):
                self.bot.dashboard.trigger_update(f"Stückzahl verringert: #{self.car['id']} {self.car['model_name']} (jetzt {car_info['quantity']}x)", category="INFO")

            embed = discord.Embed(
                title="📦 1 Exemplar entfernt",
                color=discord.Color.blue(),
                description=(
                    f"Ein Exemplar von **{self.car['brand']} {self.car['model_name']}** wurde entfernt.\n\n"
                    f"🔢 Du besitzt dieses Auto jetzt noch **{car_info['quantity']}x**.\n"
                    f"*(Die ID `#{self.car['id']}` bleibt unverändert erhalten)*"
                )
            )
            await interaction.response.edit_message(embed=embed, view=self)
        else:
            await interaction.response.edit_message(content="❌ Fehler beim Aktualisieren der Stückzahl.", embed=None, view=self)

    async def delete_all(self, interaction: discord.Interaction):
        if interaction.user.id != self.author_id:
            await interaction.response.send_message("Nur die Person, die den Befehl aufgerufen hat, kann das bestätigen.", ephemeral=True)
            return

        user_id = str(interaction.user.id)
        success, car_info, action = db.remove_car(self.car["id"], user_id, remove_all=True)

        for child in self.children:
            child.disabled = True

        if success:
            if hasattr(self.bot, "dashboard"):
                self.bot.dashboard.trigger_update(f"Gelöscht: #{self.car['id']} {self.car['model_name']}", category="INFO")

            embed = discord.Embed(
                title="🗑️ Auto erfolgreich gelöscht",
                color=discord.Color.red(),
                description=(
                    f"**{self.car['brand']} {self.car['model_name']}** (bisherige ID `#{self.car['id']}`) "
                    f"wurde dauerhaft aus deiner Sammlung entfernt.\n\n"
                    f"🔢 *Alle nachfolgenden Autos wurden in ihrer Nummer um 1 vorgezogen.*"
                )
            )
            await interaction.response.edit_message(embed=embed, view=self)
        else:
            await interaction.response.edit_message(content="❌ Das Auto konnte nicht gelöscht werden (evtl. bereits entfernt).", embed=None, view=self)

    async def cancel_delete(self, interaction: discord.Interaction):
        if interaction.user.id != self.author_id:
            await interaction.response.send_message("Nur die Person, die den Befehl aufgerufen hat, kann das abbrechen.", ephemeral=True)
            return

        for child in self.children:
            child.disabled = True

        embed = discord.Embed(
            title="🛡️ Löschvorgang abgebrochen",
            color=discord.Color.light_grey(),
            description=f"**{self.car['brand']} {self.car['model_name']}** (`#{self.car['id']}`) bleibt sicher in deiner Sammlung."
        )
        await interaction.response.edit_message(embed=embed, view=self)

    async def on_timeout(self):
        for child in self.children:
            child.disabled = True


def build_single_car_embed(car: dict) -> discord.Embed:
    """Erzeugt ein detailliertes, optisch ansprechendes Einbettungsfenster für ein einzelnes Auto."""
    brand = car.get("brand") or "Hot Wheels"
    b_icon = "🔥" if brand == "Hot Wheels" else ("📦" if brand == "Matchbox" else "🚗")
    h = car.get("hunt_status")
    if h == "super_treasure_hunt":
        hunt_badge = " 💎 **[SUPER TREASURE HUNT!]**"
    elif h == "treasure_hunt":
        hunt_badge = " 🔥 **[TREASURE HUNT!]**"
    elif h == "super_chase":
        hunt_badge = " ⭐ **[SUPER CHASE!]**"
    else:
        hunt_badge = ""

    qty = car.get("quantity") or 1
    qty_str = f"**{qty} Stück**" if qty > 1 else "1 Stück"

    embed = discord.Embed(
        title=f"{b_icon} #{car['id']} {brand} {car['model_name']}{hunt_badge}",
        color=discord.Color.from_rgb(255, 69, 0),
        description=(
            f"Hier sind die gespeicherten Details für dieses Modell:\n"
            f"────────────────────────────────────────\n"
            f"> 🏷️ **Typ / Marke:** {brand}\n"
            f"> 🏎️ **Reale Automarke:** {car.get('make') or 'Unbekannt'}\n"
            f"> 📦 **Reihe / Serie:** {car.get('series') or 'Keine Angabe'}\n"
            f"> 🔢 **Sammlernummer:** {car.get('car_number') or 'Keine Angabe'}\n"
            f"> 🎨 **Farbe & Design:** {car.get('color') or 'Unbekannt'}\n"
            f"> 📦 **Stückzahl im Besitz:** {qty_str}\n"
            f"> 📅 **Hinzugefügt am:** {str(car.get('added_at'))[:19]}"
        )
    )
    if car.get("image_url"):
        embed.set_image(url=car["image_url"])
    embed.set_footer(text=f"HotWheels Radar • Datenbank-ID #{car['id']}")
    return embed


class SingleCarView(discord.ui.View):
    """Detail-Ansicht für ein einzelnes Auto mit Bearbeiten- und Löschen-Buttons."""
    def __init__(self, bot: commands.Bot, car: dict, author_id: int):
        super().__init__(timeout=180)
        self.bot = bot
        self.car = car
        self.author_id = author_id

    @discord.ui.button(label="Auto bearbeiten", style=discord.ButtonStyle.primary, emoji="✏️", row=0)
    async def edit_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.user.id != self.author_id:
            await interaction.response.send_message("Nur die Person, die das Auto aufgerufen hat, kann es bearbeiten.", ephemeral=True)
            return
        modal = EditCarModal(self.bot, self.car)
        await interaction.response.send_modal(modal)

    @discord.ui.button(label="Löschen", style=discord.ButtonStyle.danger, emoji="🗑️", row=0)
    async def delete_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.user.id != self.author_id:
            await interaction.response.send_message("Nur die Person, die das Auto aufgerufen hat, kann es löschen.", ephemeral=True)
            return
        view = DeleteConfirmView(self.bot, self.car, self.author_id)
        embed = discord.Embed(
            title=f"⚠️ Auto `#{self.car['id']}` wirklich löschen?",
            color=discord.Color.dark_orange(),
            description=f"Möchtest du **{self.car['brand']} {self.car['model_name']}** wirklich aus deiner Sammlung entfernen?"
        )
        await interaction.response.send_message(embed=embed, view=view, ephemeral=True)


class EditCarModal(discord.ui.Modal):
    """Discord-Modal zum Bearbeiten oder Ergänzen von Informationen eines vorhandenen Autos."""
    def __init__(self, bot: commands.Bot, car: dict, parent_view: discord.ui.View | None = None):
        super().__init__(title=f"Auto #{car['id']} bearbeiten", timeout=300)
        self.bot = bot
        self.car = car
        self.parent_view = parent_view

        self.model_name = discord.ui.TextInput(
            label="Modellname",
            default=car.get("model_name") or "",
            placeholder="z.B. Porsche 911 GT3 RS, Nissan Skyline...",
            required=True,
            max_length=100
        )
        self.add_item(self.model_name)

        self.brand = discord.ui.TextInput(
            label="Typ / Marke",
            default=car.get("brand") or "Hot Wheels",
            placeholder="Hot Wheels, Matchbox oder Diecast",
            required=True,
            max_length=50
        )
        self.add_item(self.brand)

        user_series = db.get_user_series(str(car.get("user_id", "")))
        s_placeholder = f"z.B. {user_series[0]}..." if user_series else "z.B. HW Exotics, Moving Parts, Mainline..."

        self.series = discord.ui.TextInput(
            label="Reihe / Serie",
            default=car.get("series") or "",
            placeholder=s_placeholder[:100],
            required=False,
            max_length=100
        )
        self.add_item(self.series)

        self.car_number = discord.ui.TextInput(
            label="Sammlernummer",
            default=car.get("car_number") or "",
            placeholder="z.B. 14/250 oder 3/10",
            required=False,
            max_length=30
        )
        self.add_item(self.car_number)

        # Farb-, Mengen- & Hunt-Info zusammengefasst
        raw_extras = []
        if car.get("color") and car["color"] != "Unbekannt":
            raw_extras.append(car["color"])
        qty = car.get("quantity") or 1
        if qty > 1:
            raw_extras.append(f"{qty}x")
        h = car.get("hunt_status")
        if h == "super_treasure_hunt":
            raw_extras.append("STH")
        elif h == "treasure_hunt":
            raw_extras.append("TH")
        elif h == "super_chase":
            raw_extras.append("Chase")
        default_extra = " | ".join(raw_extras)

        self.extra_info = discord.ui.TextInput(
            label="Farbe, Menge & Hunt (z.B. Blau | 2x | STH)",
            default=default_extra,
            placeholder="Farbe | Menge wie 2x | STH, TH, Chase...",
            required=False,
            max_length=100
        )
        self.add_item(self.extra_info)

    async def on_submit(self, interaction: discord.Interaction):
        user_id = str(interaction.user.id)
        car_id = self.car["id"]

        new_model = self.model_name.value.strip()
        new_brand_raw = self.brand.value.strip().lower()
        if new_brand_raw in ("matchbox", "mb"):
            new_brand = "Matchbox"
        elif new_brand_raw in ("diecast", "sonstige", "sonstiges"):
            new_brand = "Diecast"
        else:
            new_brand = "Hot Wheels"

        new_series = self.series.value.strip()
        new_num = self.car_number.value.strip()

        raw_extra = self.extra_info.value.strip()
        new_color = self.car.get("color") or "Unbekannt"
        new_qty = self.car.get("quantity") or 1
        new_hunt = self.car.get("hunt_status") or "none"

        if raw_extra:
            parts = [p.strip() for p in raw_extra.split("|") if p.strip()]
            color_parts = []
            for p in parts:
                p_lower = p.lower()
                qty_match = re.search(r"\b(\d+)\s*x?\b", p_lower)
                if any(x in p_lower for x in ("super", "sth", "$th")):
                    new_hunt = "super_treasure_hunt"
                elif any(x in p_lower for x in ("th", "hunt")):
                    new_hunt = "treasure_hunt"
                elif "chase" in p_lower:
                    new_hunt = "super_chase"
                elif qty_match and (p_lower.endswith("x") or p_lower.startswith("x") or p.isdigit()):
                    new_qty = max(1, int(qty_match.group(1)))
                else:
                    color_parts.append(p)
            if color_parts:
                new_color = " ".join(color_parts)

        success, updated_car = db.update_car(
            car_id=car_id,
            user_id=user_id,
            brand=new_brand,
            model_name=new_model,
            color=new_color,
            series=new_series,
            car_number=new_num,
            quantity=new_qty,
            hunt_status=new_hunt
        )

        if not success:
            await interaction.response.send_message("❌ Das Auto konnte nicht aktualisiert werden (Berechtigung fehlt oder ID ungültig).", ephemeral=True)
            return

        if hasattr(self.bot, "dashboard"):
            self.bot.dashboard.trigger_update(f"Auto aktualisiert: #{car_id} {new_brand} {new_model}", category="BUY")

        hunt_badge = ""
        if new_hunt == "super_treasure_hunt":
            hunt_badge = " 💎 **[$TH]**"
        elif new_hunt == "treasure_hunt":
            hunt_badge = " 🔥 **[TH]**"
        elif new_hunt == "super_chase":
            hunt_badge = " ⭐ **[Super Chase]**"

        b_icon = "🔥" if new_brand == "Hot Wheels" else ("📦" if new_brand == "Matchbox" else "🚗")
        embed = discord.Embed(
            title=f"✨ Auto `#{car_id}` erfolgreich aktualisiert!",
            color=discord.Color.green(),
            description=(
                f"{b_icon} **{new_brand} {new_model}**{hunt_badge}\n"
                f"────────────────────────────────────────\n"
                f"> 🏷️ **Typ / Marke:** {new_brand}\n"
                f"> 📦 **Reihe / Serie:** {new_series or 'Keine Angabe'}\n"
                f"> 🔢 **Sammlernummer:** {new_num or 'Keine Angabe'}\n"
                f"> 🎨 **Farbe:** {new_color}\n"
                f"> 📦 **Bestand:** **{new_qty}x** im Besitz"
            )
        )
        if updated_car.get("image_url"):
            embed.set_thumbnail(url=updated_car["image_url"])
        embed.set_footer(text=f"HotWheels Radar • ID #{car_id} gespeichert")

        # Wenn aus CollectionView aufgerufen, die Collection-Liste live aktualisieren
        if self.parent_view and hasattr(self.parent_view, "refresh_car"):
            self.parent_view.refresh_car(updated_car)
            if hasattr(self.parent_view, "message") and self.parent_view.message:
                try:
                    await self.parent_view.message.edit(embed=self.parent_view.build_embed(), view=self.parent_view)
                except Exception:
                    pass

        await interaction.response.send_message(embed=embed, ephemeral=True)


class EditPromptView(discord.ui.View):
    """Zeigt eine Vorschau des gewählten Autos mit Button zum Öffnen des Bearbeitungs-Formulars."""
    def __init__(self, bot: commands.Bot, car: dict, parent_view: discord.ui.View | None = None):
        super().__init__(timeout=120)
        self.bot = bot
        self.car = car
        self.parent_view = parent_view

    @discord.ui.button(label="Formular öffnen & bearbeiten", style=discord.ButtonStyle.primary, emoji="✏️")
    async def open_modal(self, interaction: discord.Interaction, button: discord.ui.Button):
        modal = EditCarModal(self.bot, self.car, parent_view=self.parent_view)
        await interaction.response.send_modal(modal)


class EditCarIdModal(discord.ui.Modal):
    """Fragt nach der ID des Autos, das bearbeitet werden soll."""
    def __init__(self, bot: commands.Bot, parent_view: discord.ui.View | None = None):
        super().__init__(title="Auto zum Bearbeiten wählen", timeout=120)
        self.bot = bot
        self.parent_view = parent_view
        self.car_id_input = discord.ui.TextInput(
            label="ID des Autos (aus deiner Sammlung)",
            placeholder="z.B. 1, 14, 42...",
            required=True,
            max_length=10
        )
        self.add_item(self.car_id_input)

    async def on_submit(self, interaction: discord.Interaction):
        raw = self.car_id_input.value.strip().lstrip("#")
        if not raw.isdigit():
            await interaction.response.send_message("❌ Bitte gib eine gültige Zahl als Auto-ID ein.", ephemeral=True)
            return

        car_id = int(raw)
        user_id = str(interaction.user.id)
        car = db.get_car_by_id(car_id, user_id)
        if not car:
            await interaction.response.send_message(f"❌ Kein Auto mit der ID `#{car_id}` in deiner Sammlung gefunden.", ephemeral=True)
            return

        view = EditPromptView(self.bot, car, parent_view=self.parent_view)
        b_icon = "🔥" if car.get("brand") == "Hot Wheels" else ("📦" if car.get("brand") == "Matchbox" else "🚗")
        embed = discord.Embed(
            title=f"✏️ Auto #{car['id']} bearbeiten",
            color=discord.Color.blue(),
            description=(
                f"Ausgewählt: {b_icon} **{car['brand']} {car['model_name']}**\n"
                f"> 🎨 **Farbe:** {car.get('color', 'N/A')} • 🏷️ **Serie:** {car.get('series', 'N/A')} • 🔢 **Nr:** {car.get('car_number', 'N/A')}\n\n"
                f"👉 **Klicke auf den Button unten, um das Bearbeitungs-Formular zu öffnen:**"
            )
        )
        await interaction.response.send_message(embed=embed, view=view, ephemeral=True)


class ViewCarIdModal(discord.ui.Modal):
    """Fragt nach der ID des Autos, um es im Detail anzuzeigen."""
    def __init__(self, bot: commands.Bot):
        super().__init__(title="Auto im Detail ansehen", timeout=120)
        self.bot = bot
        self.car_id_input = discord.ui.TextInput(
            label="ID des Autos",
            placeholder="z.B. 1, 14, 42...",
            required=True,
            max_length=10
        )
        self.add_item(self.car_id_input)

    async def on_submit(self, interaction: discord.Interaction):
        raw = self.car_id_input.value.strip().lstrip("#")
        if not raw.isdigit():
            await interaction.response.send_message("❌ Bitte gib eine gültige Zahl als Auto-ID ein.", ephemeral=True)
            return

        car_id = int(raw)
        user_id = str(interaction.user.id)
        car = db.get_car_by_id(car_id, user_id)
        if not car:
            car_any = db.get_car_by_id(car_id)
            if car_any and not db.can_view_collection(str(car_any["user_id"]), user_id):
                await interaction.response.send_message("🔒 Dieses Auto gehört zu einer privaten Sammlung.", ephemeral=True)
                return
            car = car_any

        if not car:
            await interaction.response.send_message(f"❌ Kein Auto mit der ID `#{car_id}` gefunden.", ephemeral=True)
            return

        await _refresh_car_image_if_expired(self.bot, car)
        view = SingleCarView(self.bot, car, interaction.user.id) if str(car.get("user_id")) == user_id else None
        embed = build_single_car_embed(car)
        await interaction.response.send_message(embed=embed, view=view, ephemeral=True)


class EditCarSelect(discord.ui.Select):
    """Dropdown-Auswahlmenü zum sofortigen Bearbeiten eines Autos der aktuellen Seite."""
    def __init__(self, cars: list[dict], bot: commands.Bot, parent_view: discord.ui.View):
        self.bot = bot
        self.parent_view = parent_view
        options = []
        for c in cars[:25]:
            brand = c.get("brand") or "Hot Wheels"
            b_icon = "🔥" if brand == "Hot Wheels" else ("📦" if brand == "Matchbox" else "🚗")
            h = c.get("hunt_status")
            h_suffix = " [$TH]" if h == "super_treasure_hunt" else (" [TH]" if h == "treasure_hunt" else "")
            qty_str = f" • {c.get('quantity', 1)}x" if c.get('quantity', 1) > 1 else ""
            color_str = f" • {c.get('color')}" if (c.get('color') and c['color'] != 'Unbekannt') else ""
            desc = f"{brand}{h_suffix}{qty_str}{color_str}"[:100]

            options.append(discord.SelectOption(
                label=f"#{c['id']} {c.get('model_name', 'Auto')[:40]}",
                description=desc,
                value=str(c["id"]),
                emoji=b_icon
            ))

        super().__init__(
            placeholder="✏️ Schnellauswahl: Auto dieser Seite bearbeiten...",
            options=options,
            row=2,
            min_values=1,
            max_values=1
        )

    async def callback(self, interaction: discord.Interaction):
        if self.parent_view and hasattr(self.parent_view, "owner_id") and interaction.user.id != self.parent_view.owner_id:
            await interaction.response.send_message("❌ Du kannst nur Autos aus deiner eigenen Sammlung bearbeiten.", ephemeral=True)
            return

        car_id = int(self.values[0])
        user_id = str(interaction.user.id)
        car = db.get_car_by_id(car_id, user_id)
        if not car:
            await interaction.response.send_message(f"❌ Auto `#{car_id}` nicht gefunden.", ephemeral=True)
            return

        modal = EditCarModal(self.bot, car, parent_view=self.parent_view)
        await interaction.response.send_modal(modal)


class CollectionView(discord.ui.View):
    """Interaktive Blätter- und Verwaltungsansicht für die Autosammlung."""
    def __init__(self, bot: commands.Bot, cars: list[dict], viewer_id: int, owner_id: int = 0, owner_name: str = "", filter_query: str = "", page: int = 1, per_page: int = 8):
        super().__init__(timeout=240)
        self.bot = bot
        self.cars = cars
        self.viewer_id = viewer_id
        self.owner_id = owner_id or viewer_id
        self.owner_name = owner_name
        self.filter_query = filter_query
        self.page = page
        self.per_page = per_page
        self.total_pages = max(1, (len(cars) + per_page - 1) // per_page)
        self.message = None
        self._update_components()

    def refresh_car(self, updated_car: dict):
        """Aktualisiert die Daten eines Autos in der lokalen Sammlungs-Liste."""
        for i, c in enumerate(self.cars):
            if c["id"] == updated_car["id"]:
                self.cars[i] = updated_car
                break
        self._update_components()

    def _update_components(self):
        self.total_pages = max(1, (len(self.cars) + self.per_page - 1) // self.per_page)
        self.page = max(1, min(self.page, self.total_pages))

        self.btn_first.disabled = (self.page <= 1)
        self.btn_prev.disabled = (self.page <= 1)
        self.btn_next.disabled = (self.page >= self.total_pages)
        self.btn_last.disabled = (self.page >= self.total_pages)

        # Select Dropdown dynamisch für die Autos der aktuellen Seite generieren
        start_idx = (self.page - 1) * self.per_page
        current_cars = self.cars[start_idx:start_idx + self.per_page]

        # Altes Dropdown entfernen falls vorhanden
        to_remove = [item for item in self.children if isinstance(item, EditCarSelect)]
        for item in to_remove:
            self.remove_item(item)

        # Nur hinzufügen wenn der Betrachter der Besitzer ist und Autos auf der Seite sind
        if self.viewer_id == self.owner_id and current_cars:
            select = EditCarSelect(current_cars, self.bot, self)
            self.add_item(select)

    def build_embed(self) -> discord.Embed:
        start_idx = (self.page - 1) * self.per_page
        current_page_cars = self.cars[start_idx:start_idx + self.per_page]

        total_pieces = sum(c.get("quantity", 1) for c in self.cars)
        th_total = sum(c.get("quantity", 1) for c in self.cars if c.get("hunt_status") in ("treasure_hunt", "super_treasure_hunt", "super_chase"))
        top_brand = self.cars[0].get("make", "Hot Wheels") if self.cars else "Hot Wheels"

        embed = discord.Embed(
            title=f"🏎️ Autosammlung von {self.owner_name}",
            color=discord.Color.from_rgb(238, 77, 45) # Hot Wheels Flame Red-Orange
        )

        header_items = [f"📦 **{total_pieces}** Autos ({len(self.cars)} Modelle)"]
        if top_brand:
            header_items.append(f"🏆 Top: **{top_brand}**")
        if th_total > 0:
            header_items.append(f"💎 **{th_total}** Hunts")
        if self.filter_query:
            header_items.append(f"🔍 Filter: `{self.filter_query}`")

        header_str = "  •  ".join(header_items)

        cards = []
        for car in current_page_cars:
            c_id = f"#{car['id']}"
            brand = car.get("brand") or "Hot Wheels"
            b_icon = "🔥" if brand == "Hot Wheels" else ("📦" if brand == "Matchbox" else "🚗")

            h = car.get("hunt_status")
            if h == "super_treasure_hunt":
                hunt_badge = "  💎 **[$TH]**"
            elif h == "treasure_hunt":
                hunt_badge = "  🔥 **[TH]**"
            elif h == "super_chase":
                hunt_badge = "  ⭐ **[Chase]**"
            else:
                hunt_badge = ""

            qty = car.get("quantity") or 1
            qty_str = f" `[{qty}x]`" if qty > 1 else ""

            meta_parts = [brand]
            if car.get("series"):
                meta_parts.append(f"*{car['series']}*")
            if car.get("car_number"):
                meta_parts.append(f"`[{car['car_number']}]`")
            if qty > 1:
                meta_parts.append(f"📦 **{qty}x**")

            meta_line = " • ".join(meta_parts)
            card_lines = [
                f"**`{c_id:>4}`** {b_icon} **{car['model_name']}**{qty_str}{hunt_badge}",
                f"> 🏷️ {meta_line}"
            ]
            c_color = car.get("color")
            if c_color and c_color.strip().lower() not in ("unbekannt", "unknown", "-", ""):
                card_lines.append(f"> 🎨 **Design:** {c_color.strip()}")

            card = "\n".join(card_lines)
            cards.append(card)

        cars_content = "\n\n".join(cards) if cards else "*Keine Autos auf dieser Seite gefunden.*"
        embed.description = f"{header_str}\n────────────────────────────────────────\n\n{cars_content}"
        embed.set_footer(text=f"Seite {self.page} von {self.total_pages} • {len(self.cars)} Modelle • Klicke auf '✏️ Auto bearbeiten' oder wähle unten im Menü")
        return embed

    @discord.ui.button(label="⏮️", style=discord.ButtonStyle.secondary, row=0)
    async def btn_first(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.user.id != self.viewer_id:
            await interaction.response.send_message("Bitte nutze deinen eigenen `!sammlung`-Befehl.", ephemeral=True)
            return
        self.page = 1
        self._update_components()
        await interaction.response.edit_message(embed=self.build_embed(), view=self)

    @discord.ui.button(label="◀️ Vorherige", style=discord.ButtonStyle.primary, row=0)
    async def btn_prev(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.user.id != self.viewer_id:
            await interaction.response.send_message("Bitte nutze deinen eigenen `!sammlung`-Befehl.", ephemeral=True)
            return
        if self.page > 1:
            self.page -= 1
        self._update_components()
        await interaction.response.edit_message(embed=self.build_embed(), view=self)

    @discord.ui.button(label="Nächste ▶️", style=discord.ButtonStyle.primary, row=0)
    async def btn_next(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.user.id != self.viewer_id:
            await interaction.response.send_message("Bitte nutze deinen eigenen `!sammlung`-Befehl.", ephemeral=True)
            return
        if self.page < self.total_pages:
            self.page += 1
        self._update_components()
        await interaction.response.edit_message(embed=self.build_embed(), view=self)

    @discord.ui.button(label="⏭️", style=discord.ButtonStyle.secondary, row=0)
    async def btn_last(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.user.id != self.viewer_id:
            await interaction.response.send_message("Bitte nutze deinen eigenen `!sammlung`-Befehl.", ephemeral=True)
            return
        self.page = self.total_pages
        self._update_components()
        await interaction.response.edit_message(embed=self.build_embed(), view=self)

    @discord.ui.button(label="Auto bearbeiten", style=discord.ButtonStyle.success, emoji="✏️", row=1)
    async def btn_edit(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.user.id != self.owner_id:
            await interaction.response.send_message("❌ Du kannst nur Autos aus deiner eigenen Sammlung bearbeiten.", ephemeral=True)
            return
        modal = EditCarIdModal(self.bot, parent_view=self)
        await interaction.response.send_modal(modal)

    @discord.ui.button(label="Details ansehen", style=discord.ButtonStyle.secondary, emoji="🔍", row=1)
    async def btn_view_car(self, interaction: discord.Interaction, button: discord.ui.Button):
        modal = ViewCarIdModal(self.bot)
        await interaction.response.send_modal(modal)

    async def on_timeout(self):
        for item in self.children:
            item.disabled = True
        if self.message:
            try:
                await self.message.edit(view=self)
            except Exception:
                pass


class SearchView(discord.ui.View):
    """Interaktive Blätter- und Verwaltungsansicht für Suchergebnisse."""
    def __init__(self, bot: commands.Bot, results: list[dict], query: str, viewer_id: int, owner_id: int | None = None, per_page: int = 6):
        super().__init__(timeout=240)
        self.bot = bot
        self.results = results
        self.query = query
        self.viewer_id = viewer_id
        self.owner_id = owner_id if owner_id is not None else viewer_id
        self.page = 1
        self.per_page = per_page
        self.total_pages = max(1, (len(results) + per_page - 1) // per_page)
        self.message = None
        self._update_components()

    def refresh_car(self, updated_car: dict):
        """Aktualisiert die Daten eines Autos in den lokalen Suchergebnissen."""
        for i, c in enumerate(self.results):
            if c["id"] == updated_car["id"]:
                self.results[i] = updated_car
                break
        self._update_components()

    def _update_components(self):
        self.total_pages = max(1, (len(self.results) + self.per_page - 1) // self.per_page)
        self.page = max(1, min(self.page, self.total_pages))

        self.btn_first.disabled = (self.page <= 1)
        self.btn_prev.disabled = (self.page <= 1)
        self.btn_next.disabled = (self.page >= self.total_pages)
        self.btn_last.disabled = (self.page >= self.total_pages)

        # Select Dropdown für Autos der aktuellen Seite
        start_idx = (self.page - 1) * self.per_page
        current_cars = self.results[start_idx:start_idx + self.per_page]

        to_remove = [item for item in self.children if isinstance(item, EditCarSelect)]
        for item in to_remove:
            self.remove_item(item)

        if self.viewer_id == self.owner_id and current_cars:
            select = EditCarSelect(current_cars, self.bot, self)
            self.add_item(select)

    def build_embed(self) -> discord.Embed:
        start_idx = (self.page - 1) * self.per_page
        page_cars = self.results[start_idx:start_idx + self.per_page]

        embed = discord.Embed(
            title=f"🔍 Suchergebnisse für '{self.query}'",
            color=discord.Color.from_rgb(0, 180, 216)
        )

        cards = []
        for car in page_cars:
            c_id = f"#{car['id']}"
            brand = car.get("brand") or "Hot Wheels"
            b_icon = "🔥" if brand == "Hot Wheels" else ("📦" if brand == "Matchbox" else "🚗")

            h = car.get("hunt_status")
            if h == "super_treasure_hunt":
                hunt_badge = "  💎 **[$TH]**"
            elif h == "treasure_hunt":
                hunt_badge = "  🔥 **[TH]**"
            elif h == "super_chase":
                hunt_badge = "  ⭐ **[Chase]**"
            else:
                hunt_badge = ""

            qty = car.get("quantity") or 1
            qty_str = f" `[{qty}x]`" if qty > 1 else ""

            meta_parts = [brand]
            if car.get("series"):
                meta_parts.append(f"*{car['series']}*")
            if car.get("car_number"):
                meta_parts.append(f"`[{car['car_number']}]`")
            if qty > 1:
                meta_parts.append(f"📦 **{qty}x**")

            meta_line = " • ".join(meta_parts)
            card_lines = [
                f"**`{c_id:>4}`** {b_icon} **{car['model_name']}**{qty_str}{hunt_badge}",
                f"> 🏷️ {meta_line}"
            ]
            c_color = car.get("color")
            if c_color and c_color.strip().lower() not in ("unbekannt", "unknown", "-", ""):
                card_lines.append(f"> 🎨 **Design:** {c_color.strip()}")

            card = "\n".join(card_lines)
            cards.append(card)

        cars_content = "\n\n".join(cards) if cards else "*Keine Treffer auf dieser Seite.*"
        embed.description = f"Treffer: **{len(self.results)} Modell(e)** für `{self.query}`\n────────────────────────────────────────\n\n{cars_content}"
        embed.set_footer(text=f"Seite {self.page} von {self.total_pages} • {len(self.results)} Treffer • Klicke auf '✏️ Auto bearbeiten' oder wähle unten im Menü")
        return embed

    @discord.ui.button(label="⏮️", style=discord.ButtonStyle.secondary, row=0)
    async def btn_first(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.user.id != self.viewer_id:
            await interaction.response.send_message("Bitte nutze deinen eigenen Such-Befehl.", ephemeral=True)
            return
        self.page = 1
        self._update_components()
        await interaction.response.edit_message(embed=self.build_embed(), view=self)

    @discord.ui.button(label="◀️ Vorherige", style=discord.ButtonStyle.primary, row=0)
    async def btn_prev(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.user.id != self.viewer_id:
            await interaction.response.send_message("Bitte nutze deinen eigenen Such-Befehl.", ephemeral=True)
            return
        if self.page > 1:
            self.page -= 1
        self._update_components()
        await interaction.response.edit_message(embed=self.build_embed(), view=self)

    @discord.ui.button(label="Nächste ▶️", style=discord.ButtonStyle.primary, row=0)
    async def btn_next(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.user.id != self.viewer_id:
            await interaction.response.send_message("Bitte nutze deinen eigenen Such-Befehl.", ephemeral=True)
            return
        if self.page < self.total_pages:
            self.page += 1
        self._update_components()
        await interaction.response.edit_message(embed=self.build_embed(), view=self)

    @discord.ui.button(label="⏭️", style=discord.ButtonStyle.secondary, row=0)
    async def btn_last(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.user.id != self.viewer_id:
            await interaction.response.send_message("Bitte nutze deinen eigenen Such-Befehl.", ephemeral=True)
            return
        self.page = self.total_pages
        self._update_components()
        await interaction.response.edit_message(embed=self.build_embed(), view=self)

    @discord.ui.button(label="Auto bearbeiten", style=discord.ButtonStyle.success, emoji="✏️", row=1)
    async def btn_edit(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.user.id != self.owner_id:
            await interaction.response.send_message("❌ Du kannst nur Autos aus deiner eigenen Sammlung bearbeiten.", ephemeral=True)
            return
        modal = EditCarIdModal(self.bot, parent_view=self)
        await interaction.response.send_modal(modal)

    @discord.ui.button(label="Details ansehen", style=discord.ButtonStyle.secondary, emoji="🔍", row=1)
    async def btn_view_car(self, interaction: discord.Interaction, button: discord.ui.Button):
        modal = ViewCarIdModal(self.bot)
        await interaction.response.send_modal(modal)

    async def on_timeout(self):
        for item in self.children:
            item.disabled = True
        if self.message:
            try:
                await self.message.edit(view=self)
            except Exception:
                pass


class SettingsView(discord.ui.View):
    """Interaktives Einstellungsmenü für Privatsphäre, Hunting-Buddies und Benachrichtigungen."""
    def __init__(self, bot: commands.Bot, user_id: int):
        super().__init__(timeout=180)
        self.bot = bot
        self.user_id = user_id
        self.message = None

    def build_embed(self) -> discord.Embed:
        settings = db.get_user_settings(str(self.user_id))
        vis = settings.get("visibility", "public")
        partner_id = settings.get("partner_id", "")
        alerts = settings.get("wishlist_alerts", 1)

        vis_labels = {
            "public": "👥 **Öffentlich** (Jeder auf dem Server darf deine Sammlung ansehen)",
            "partner": "🤝 **Nur Buddies** (Nur dein verknüpfter Hunting-Buddy darf deine Sammlung ansehen)",
            "private": "🔒 **Privat** (Nur du selbst darfst deine Sammlung ansehen)"
        }

        partner_text = "❌ *Kein Buddy verknüpft* (Nutze `!buddy @User` zum Verknüpfen)"
        if partner_id and str(partner_id).isdigit():
            p_user = self.bot.get_user(int(partner_id))
            p_name = p_user.mention if p_user else f"`ID: {partner_id}`"
            partner_text = f"🤝 {p_name}"

        alert_text = "🔔 **Aktiv** (Benachrichtigt sofort bei Wunschlisten-Treffern)" if alerts else "🔕 **Deaktiviert**"

        user_obj = self.bot.get_user(self.user_id)
        display_name = user_obj.display_name if user_obj else "Nutzer"

        embed = discord.Embed(
            title=f"⚙️ Sammler-Einstellungen von {display_name}",
            color=discord.Color.blue(),
            description="Passe hier deine Privatsphäre, Hunting-Buddies und Benachrichtigungen an:\n"
        )
        embed.add_field(name="👁️ Sammlungs-Sichtbarkeit", value=vis_labels.get(vis, vis), inline=False)
        embed.add_field(name="🤝 Verknüpfter Hunting-Buddy", value=partner_text, inline=False)
        embed.add_field(name="🎯 Wunschlisten-Alarm", value=alert_text, inline=False)
        embed.set_footer(text="Klicke unten auf die Buttons, um Einstellungen direkt zu ändern.")
        return embed

    @discord.ui.button(label="Sichtbarkeit wechseln", style=discord.ButtonStyle.primary, emoji="👁️", row=0)
    async def toggle_visibility(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.user.id != self.user_id:
            await interaction.response.send_message("Das sind nicht deine Einstellungen.", ephemeral=True)
            return
        settings = db.get_user_settings(str(self.user_id))
        curr = settings.get("visibility", "public")
        next_vis = "partner" if curr == "public" else ("private" if curr == "partner" else "public")
        db.update_user_settings(str(self.user_id), visibility=next_vis)
        await interaction.response.edit_message(embed=self.build_embed(), view=self)

    @discord.ui.button(label="Wunschlisten-Alarm", style=discord.ButtonStyle.secondary, emoji="🔔", row=0)
    async def toggle_alerts(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.user.id != self.user_id:
            await interaction.response.send_message("Das sind nicht deine Einstellungen.", ephemeral=True)
            return
        settings = db.get_user_settings(str(self.user_id))
        curr_alerts = settings.get("wishlist_alerts", 1)
        new_alerts = 0 if curr_alerts else 1
        db.update_user_settings(str(self.user_id), wishlist_alerts=new_alerts)
        await interaction.response.edit_message(embed=self.build_embed(), view=self)

    @discord.ui.button(label="Buddy trennen", style=discord.ButtonStyle.secondary, emoji="👋", row=0)
    async def unlink_partner(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.user.id != self.user_id:
            await interaction.response.send_message("Das sind nicht deine Einstellungen.", ephemeral=True)
            return
        db.update_user_settings(str(self.user_id), partner_id="")
        await interaction.response.edit_message(embed=self.build_embed(), view=self)

    async def on_timeout(self):
        for item in self.children:
            item.disabled = True
        if self.message:
            try:
                await self.message.edit(view=self)
            except Exception:
                pass


class RadarCog(commands.Cog, name="HotWheelsRadar"):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        raw_ch = os.getenv("HOTWHEELS_CHANNEL_ID", "").strip()
        self.channel_id = int(raw_ch) if raw_ch.isdigit() else 0
        self.user_richy = os.getenv("USER_ID_RICHY", "").strip()
        self.user_freundin = os.getenv("USER_ID_FREUNDIN", "").strip()

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        if message.author.bot:
            return

        # Multi-Server-fähige Kanalprüfung
        server_ch = db.get_server_channel(str(message.guild.id)) if message.guild else ""
        ch_name = getattr(message.channel, "name", "").lower()
        is_allowed = False
        if server_ch and str(message.channel.id) == server_ch:
            is_allowed = True
        elif self.channel_id and message.channel.id == self.channel_id:
            is_allowed = True
        elif not self.channel_id and not server_ch:
            is_allowed = True
        elif any(kw in ch_name for kw in ["hotwheel", "hot-wheel", "hw-", "radar", "matchbox", "diecast", "modellauto", "auto", "cars"]):
            is_allowed = True

        if not is_allowed:
            return

        valid_extensions = (".png", ".jpg", ".jpeg", ".webp")
        image_attachments = [
            att for att in message.attachments 
            if any(att.filename.lower().endswith(ext) for ext in valid_extensions)
        ]

        if not image_attachments:
            return

        target_att = image_attachments[0]
        try:
            status_msg = await message.reply("🔍 **Analysiere Modellauto & prüfe auf Duplikate...**")
        except discord.HTTPException:
            return

        try:
            image_bytes = await target_att.read()
            mime_type = target_att.content_type or "image/jpeg"
            
            data = await asyncio.wait_for(
                analyze_car_image_async(image_bytes, mime_type),
                timeout=35.0
            )

            if not data.get("is_model_car"):
                await status_msg.edit(content="🤔 Das sieht nicht nach einem Modellauto (Hot Wheels / Matchbox) aus. Bitte versuche ein näheres Foto!")
                return

            hunt = data.get("hunt_status", "none")
            hunt_reason = data.get("hunt_reason", "")

            # Dashboard aktualisieren
            if hasattr(self.bot, "dashboard"):
                self.bot.dashboard.update_last_scan(
                    data["model_name"],
                    hunt,
                    brand=data.get("brand", "Hot Wheels"),
                    color=data.get("color", ""),
                    series=data.get("series", "")
                )
                self.bot.dashboard.log(f"Erkannt: {data['brand']} {data['model_name']}", category="SCAN")
                if hunt in ("treasure_hunt", "super_treasure_hunt", "super_chase"):
                    self.bot.dashboard.log(f"ALARM: {hunt.upper()} gefunden ({data['model_name']})!", category="HUNT")

            author_id = str(message.author.id)
            author_name = message.author.display_name
            author_role = db.get_user_role(author_id)
            is_scout = (author_role == "scout")

            target_collector_id = ""
            target_collector_name = "Sammler"

            if is_scout:
                target_collector_id = db.get_scout_target(author_id) or self.user_richy or author_id
                t_user = message.guild.get_member(int(target_collector_id)) if (message.guild and target_collector_id.isdigit()) else None
                if not t_user and target_collector_id.isdigit():
                    t_user = self.bot.get_user(int(target_collector_id))
                target_collector_name = t_user.display_name if t_user else "Sammler"

                check_user_id = target_collector_id
                check_user_name = target_collector_name
            else:
                check_user_id = author_id
                check_user_name = author_name

            # Partner ermitteln (aus DB oder Fallback)
            fallback_freundin = self.user_freundin if (check_user_id == str(self.user_richy)) else ""
            partner_id = db.get_user_partner(check_user_id, fallback_env=fallback_freundin) if not is_scout else ""

            # Duplikat-Check für Ziel-Sammler (oder Uploader, falls Collector)
            uploader_dup, uploader_match, uploader_status = db.check_duplicate(
                check_user_id,
                data["model_name"],
                color=data.get("color", ""),
                brand=data.get("brand", "Hot Wheels"),
                series=data.get("series", ""),
                car_number=data.get("car_number", "")
            )
            
            # Duplikat-Check für Buddy (falls vorhanden)
            partner_dup, partner_match, partner_status = False, None, "none"
            partner_name = "Buddy"
            if partner_id and str(partner_id).isdigit():
                partner_dup, partner_match, partner_status = db.check_duplicate(
                    partner_id,
                    data["model_name"],
                    color=data.get("color", ""),
                    brand=data.get("brand", "Hot Wheels"),
                    series=data.get("series", ""),
                    car_number=data.get("car_number", "")
                )
                p_member = message.guild.get_member(int(partner_id)) if message.guild else None
                if not p_member:
                    p_user = self.bot.get_user(int(partner_id))
                    partner_name = p_user.display_name if p_user else "Buddy"
                else:
                    partner_name = p_member.display_name

            # Wunschlisten-Prüfung
            w_author = db.check_wishlist_match(check_user_id, data["model_name"])
            w_partner = db.check_wishlist_match(partner_id, data["model_name"]) if partner_id else None

            if uploader_status in ("exact_match", "variant_match") and hasattr(self.bot, "dashboard"):
                self.bot.dashboard.log(f"Duplikat/Variante für {check_user_name}: {data['model_name']}", category="DUP")

            if (w_author or w_partner) and hasattr(self.bot, "dashboard"):
                w_owner = check_user_name if w_author else partner_name
                self.bot.dashboard.log(f"WUNSCHLISTE: {data['model_name']} ({w_owner})", category="HUNT")

            # Embed-Farbe & Titel je nach Status
            if hunt == "super_treasure_hunt":
                embed_color = discord.Color.gold()
                title_prefix = "💎 [SUPER TREASURE HUNT!]"
            elif hunt == "treasure_hunt":
                embed_color = discord.Color.orange()
                title_prefix = "🔥 [TREASURE HUNT!]"
            elif hunt == "super_chase":
                embed_color = discord.Color.dark_magenta()
                title_prefix = "⭐ [SUPER CHASE!]"
            elif w_author or w_partner:
                embed_color = discord.Color.fuchsia()
                title_prefix = "🎯 [WUNSCHLISTEN-ALARM!]"
            elif uploader_status == "exact_match":
                embed_color = discord.Color.red()
                title_prefix = "🚗"
            elif uploader_status == "variant_match":
                embed_color = discord.Color.yellow()
                title_prefix = "🚗"
            else:
                embed_color = discord.Color.green()
                title_prefix = "🚗"

            desc_parts = []
            if hunt == "super_treasure_hunt":
                desc_parts.append("🚨💎 **SUPER TREASURE HUNT ($TH) ENTDECKT!** 💎🚨\n**SOFORT KAUFEN!** Extrem seltenes Sammlerstück mit Real Riders Gummireifen & Spectraflame-Lack!")
                if hunt_reason:
                    desc_parts.append(f"*(Hinweis: {hunt_reason})*\n")
            elif hunt == "treasure_hunt":
                desc_parts.append("🔥 **REGULAR TREASURE HUNT (TH) ENTDECKT!** 🔥\nSeltenes Modell mit Circle-Flame-Logo!")
                if hunt_reason:
                    desc_parts.append(f"*(Hinweis: {hunt_reason})*\n")
            elif hunt == "super_chase":
                desc_parts.append("⭐ **MATCHBOX SUPER CHASE ENTDECKT!** ⭐\nExtrem seltenes Matchbox-Sondermodell mit Gummireifen!\n")

            if data.get("details"):
                desc_parts.append(f"**Details:** {data['details']}")

            embed = discord.Embed(
                title=f"{title_prefix} {data['brand']} • {data['model_name']}",
                color=embed_color,
                description="\n".join(desc_parts) if desc_parts else "Keine weiteren Angaben"
            )
            embed.set_image(url=target_att.url)

            # Wunschlisten-Banner
            if w_author or w_partner:
                wish_target_name = check_user_name if w_author else partner_name
                matched_w = w_author or w_partner
                w_note = f"\n*(Notiz: {matched_w['notes']})*" if matched_w.get("notes") else ""
                embed.add_field(
                    name="🎯🚨 WUNSCHLISTEN-TREFFER! 🚨🎯",
                    value=f"Dieses Modell steht auf der Wunschliste von **{wish_target_name}**!{w_note}\n👉 **Unbedingt mitnehmen!**",
                    inline=False
                )

            embed.add_field(name="🎨 Farbe & Design", value=data.get("color", "Unbekannt"), inline=True)
            if data.get("series"):
                embed.add_field(name="📦 Serie / Reihe", value=data["series"], inline=True)
            if data.get("car_number"):
                embed.add_field(name="🔢 Nummer", value=data["car_number"], inline=True)

            # Status-Text für Sammler / Scout
            if is_scout:
                if uploader_status == "exact_match":
                    current_qty = uploader_match.get("quantity", 1)
                    qty_hint = f" *(hat bereits {current_qty}x)*" if current_qty > 1 else ""
                    added_date = str(uploader_match.get("added_at") or "")[:10]
                    scout_text = f"⚠️ **Bereits in {target_collector_name}s Sammlung!**{qty_hint}\n*(Gespeichert: {added_date}, ID `#{uploader_match.get('id')}`)*"
                elif uploader_status == "variant_match":
                    scout_text = f"ℹ️ **Modell vorhanden, aber andere Edition/Farbe!**\n*(Wird als separate Variante gezählt)*"
                else:
                    scout_text = f"✨ **Neu! Fehlt noch in {target_collector_name}s Sammlung.**"
                embed.add_field(name=f"🔍 Geprüft für {target_collector_name} (Scout-Radar)", value=scout_text, inline=False)
            else:
                if uploader_status == "exact_match":
                    current_qty = uploader_match.get("quantity", 1)
                    qty_hint = f" *(Du hast bereits {current_qty}x)*" if current_qty > 1 else ""
                    added_date = str(uploader_match.get("added_at") or "")[:10]
                    uploader_text = f"⚠️ **Bereits in deiner Sammlung!**{qty_hint}\n*(Gespeichert: {added_date}, ID `#{uploader_match.get('id')}`)*"
                elif uploader_status == "variant_match":
                    diffs = []
                    ex_s = (uploader_match.get("series") or "").strip()
                    new_s = (data.get("series") or "").strip()
                    if ex_s and new_s and ex_s.lower() != new_s.lower():
                        diffs.append(f"Serie: *{ex_s}*")
                    ex_c = (uploader_match.get("color") or "").strip()
                    new_c = (data.get("color") or "").strip()
                    if ex_c and new_c and ex_c.lower() != new_c.lower():
                        diffs.append(f"Farbe: *{ex_c}*")
                    diff_hint = f" ({', '.join(diffs)})" if diffs else ""
                    uploader_text = f"ℹ️ **Modell vorhanden, aber andere Edition/Variante!**{diff_hint}\n*(In Sammlung als ID `#{uploader_match.get('id')}` – wird als separates Auto gespeichert)*"
                else:
                    uploader_text = "✨ **Neu! Fehlt noch in deiner Sammlung.**"
                embed.add_field(name=f"👤 {author_name}", value=uploader_text, inline=False)

            # Status-Text für Partner (nur im Sammler-Modus)
            if partner_id and not is_scout:
                if partner_status == "exact_match":
                    p_qty = partner_match.get("quantity", 1)
                    p_qty_hint = f" *(hat bereits {p_qty}x)*" if p_qty > 1 else ""
                    p_added_date = str(partner_match.get("added_at") or "")[:10]
                    partner_text = f"⚠️ **Bereits in der Sammlung!**{p_qty_hint}\n*(Gespeichert: {p_added_date})*"
                elif partner_status == "variant_match":
                    partner_text = f"ℹ️ **Modell vorhanden (andere Edition/Farbe)**"
                else:
                    partner_text = "✨ **Neu! Fehlt noch in der Sammlung.**"
                embed.add_field(name=f"🤝 {partner_name}", value=partner_text, inline=False)

            existing_to_compare = None
            if uploader_match:
                existing_to_compare = uploader_match
            elif partner_match:
                existing_to_compare = partner_match

            if is_scout:
                if existing_to_compare:
                    embed.set_footer(text=f"HotWheels Radar • Scout für {target_collector_name} • Klicke auf 'Auto ansehen' zum Vergleichen oder 'Gekauft' zum Sichern!")
                else:
                    embed.set_footer(text=f"HotWheels Radar • Scout für {target_collector_name} • Klicke auf 'Gekauft für {target_collector_name}', um es mitzunehmen!")
            else:
                if existing_to_compare:
                    embed.set_footer(text="💡 Klicke unten auf 'Mein vorhandenes Auto ansehen', um dein Exemplar zu vergleichen!")
                else:
                    embed.set_footer(text="HotWheels Radar • Klicke auf 'In meine Sammlung', um es zu speichern.")

            view = CarActionView(
                bot=self.bot,
                car_data=data,
                image_url=target_att.url,
                existing_car=existing_to_compare,
                is_scout=is_scout,
                target_user_id=target_collector_id,
                target_user_name=target_collector_name,
                source_channel_id=str(message.channel.id),
                source_message_id=str(message.id)
            )
            await status_msg.edit(content=None, embed=embed, view=view)

        except asyncio.TimeoutError:
            print("[Radar] Timeout bei Bildanalyse.")
            await status_msg.edit(content="⏱️ Die Bildanalyse hat leider zu lange gedauert. Bitte schicke das Foto noch einmal!")
        except Exception as e:
            err_str = str(e)
            print(f"[Radar Error] {err_str}")
            if "QUOTA_LIMIT" in err_str or "429" in err_str or "resource_exhausted" in err_str.lower() or "quota" in err_str.lower():
                quota_embed = discord.Embed(
                    title="⚠️ Google KI-Limit erreicht",
                    color=discord.Color.red(),
                    description=(
                        "Das kostenlose Kontingent deines Google AI Studio API-Keys ist vorübergehend erschöpft (Tages- oder Minutenlimit).\n\n"
                        "💡 **Auto trotzdem sofort eintragen:**\n"
                        "Nutze einfach den Textbefehl:\n"
                        "`!add <Modell> | <Reihe> | <Nummer> | <Farbe> | [Stückzahl]`\n"
                        "*(z.B. `!add Porsche GT3 RS | HW Exotics | 14/250 | Weiß | 2`)*\n"
                        "oder schreibe einfach nur `!add` für ein Klick-Formular!"
                    )
                )
                quota_embed.set_footer(text="Tipp: In Google AI Studio kannst du jederzeit einen neuen Key erstellen oder kurz abwarten.")
                await status_msg.edit(content=None, embed=quota_embed)
            else:
                await status_msg.edit(content=f"❌ Konnte das Auto nicht analysieren: `{e}`. Bitte versuche es kurz erneut!")

    # ==========================================
    # ONBOARDING, ROLLEN & SHOPPING-BEUTE
    # ==========================================

    @commands.hybrid_command(
        name="rolle",
        aliases=["role", "onboarding"],
        description="Wähle deine Rolle: Collector (Sammler) oder Scout (Mitbringer)."
    )
    async def role_cmd(self, ctx: commands.Context):
        """Öffnet das Rollen-Auswahl-Menü (Collector vs. Scout)."""
        settings = db.get_user_settings(str(ctx.author.id))
        current_role = settings.get("role", "collector")
        t_id = settings.get("scout_target_id", "")
        t_user = self.bot.get_user(int(t_id)) if (t_id and t_id.isdigit()) else None
        t_name = t_user.display_name if t_user else (f"`ID: {t_id}`" if t_id else "Noch nicht gewählt (Fallback: Owner)")

        role_info = "🏎️ **Sammler (Collector)**" if current_role == "collector" else f"🔍 **Scout für {t_name}**"

        embed = discord.Embed(
            title="🏎️ Wähle deine Rolle im HotWheels Radar",
            color=discord.Color.blue(),
            description=(
                f"Aktuelle Rolle für {ctx.author.mention}: **{role_info}**\n\n"
                f"**Welche Rolle passt zu dir?**\n\n"
                f"🏎️ **Collector (Sammler):**\n"
                f"• Du sammelst selbst Hot Wheels & Matchbox.\n"
                f"• Du verwaltest deine eigene Garage (`/add`, `/bearbeiten`, `/loeschen`, `/stats`).\n"
                f"• Fotos prüfen deine persönliche Sammlung.\n\n"
                f"🔍 **Scout (Mitbringer / Spectator):**\n"
                f"• Du hältst im Laden Ausschau für einen Sammler (z.B. Richy).\n"
                f"• Fotos prüfen automatisch die Sammlung deines Sammlers.\n"
                f"• Mit **`🛍️ Gekauft!`** kaufst du Modelle für den Sammler, der daraufhin gepingt wird!\n"
                f"• Schlanke Befehle ohne Verwaltungs-Ballast.\n\n"
                f"👉 **Klicke unten, um deine Rolle festzulegen:**"
            )
        )
        view = RoleSelectView(self.bot, ctx.author.id)
        await ctx.send(embed=embed, view=view)

    @commands.hybrid_command(
        name="start",
        description="Wähle deine Rolle: Collector (Sammler) oder Scout (Mitbringer)."
    )
    async def start_cmd(self, ctx: commands.Context):
        """Öffnet das Rollen-Auswahl-Menü (Collector vs. Scout)."""
        await self.role_cmd(ctx)

    @commands.hybrid_command(
        name="beute",
        aliases=["loot", "shopping", "korb", "cart"],
        description="Zeigt gekaufte Autos an, die noch in die Sammlung übernommen werden müssen."
    )
    async def loot_cmd(self, ctx: commands.Context):
        """Zeigt alle noch nicht in die Sammlung importierten Beute-Autos an."""
        uid = str(ctx.author.id)
        role = db.get_user_role(uid)

        if role == "scout":
            pending = db.get_pending_loot(scout_id=uid)
            if not pending:
                await ctx.send("🛒 Du hast aktuell keine offenen Mitbringsel in der Beuteliste.")
                return
            desc_lines = []
            for item in pending:
                dt = str(item.get("created_at", ""))[:16]
                desc_lines.append(f"• **{item['brand']} {item['model_name']}** ({item.get('color', 'Farbe unbekannt')}) – für **{item.get('target_user_name', 'Sammler')}** *({dt})*")
            embed = discord.Embed(
                title=f"🛍️ Deine eingekaufte Beute ({len(pending)} Autos)",
                color=discord.Color.gold(),
                description="Diese Autos hast du im Laden eingepackt. Der Sammler kann sie mit `/beute` in seine Garage übernehmen:\n\n" + "\n".join(desc_lines)
            )
            await ctx.send(embed=embed)
        else:
            pending = db.get_pending_loot(target_user_id=uid)
            if not pending:
                await ctx.send("📭 Keine offenen Mitbringsel im Korb! Sobald Scouts im Laden auf **`🛍️ Gekauft!`** klicken, erscheinen sie hier.")
                return
            first_car = pending[0]
            embed = discord.Embed(
                title=f"🛍️ Deine Beute aus dem Laden ({len(pending)} Autos)",
                color=discord.Color.gold(),
                description=(
                    f"Deine Scouts haben fleißig für dich eingekauft! 🎉\n\n"
                    f"**Nächstes Auto zum Import:**\n"
                    f"> 🏎️ **{first_car['brand']} {first_car['model_name']}**\n"
                    f"> 🎨 **Farbe:** {first_car.get('color', '–')} | 📦 **Serie:** {first_car.get('series', '–')}\n"
                    f"> 👤 **Mitgebracht von:** {first_car.get('scout_name', 'Scout')}\n\n"
                    f"👉 Klicke unten auf **„Nächstes Auto importieren“**, um es in deine Sammlung einzupflegen!"
                )
            )
            if first_car.get("image_url"):
                embed.set_thumbnail(url=first_car["image_url"])

            view = NextLootView(self.bot, uid, first_car, len(pending))
            await ctx.send(embed=embed, view=view)

    @commands.hybrid_command(
        name="radar_channel",
        aliases=["kanal", "channel", "set_channel"],
        description="Legt den aktuellen Kanal als Radar-Kanal für diesen Server fest."
    )
    async def set_channel_cmd(self, ctx: commands.Context):
        """Legt den aktuellen Kanal als HotWheels-Radar-Kanal fest."""
        if not ctx.guild:
            await ctx.send("❌ Dieser Befehl kann nur auf einem Server genutzt werden.")
            return
        db.set_server_channel(str(ctx.guild.id), str(ctx.channel.id))
        await ctx.send(f"✅ **#{ctx.channel.name}** wurde als Radar-Kanal für diesen Server gespeichert! Fotos von Hot Wheels & Matchbox werden hier automatisch analysiert.")

    @commands.hybrid_command(
        name="add",
        aliases=["hinzufuegen", "neu"],
        description="Fügt ein Auto zur Sammlung hinzu (Formular oder Schnelleingabe)."
    )
    @app_commands.describe(
        text="Schnelleingabe (z.B. '2x Porsche GT3 RS | HW Exotics | 14/250 | Weiß') oder leer lassen für Formular"
    )
    async def add_car_cmd(self, ctx: commands.Context, *, text: str = ""):
        """
        Fügt ein Auto manuell per Text zur Sammlung hinzu (inkl. Typ & Stückzahl).
        Beispiele:
          /add oder !add (Öffnet Button-Formular für Hot Wheels, Matchbox oder Diecast)
          /add text: 2x Porsche GT3 RS | HW Exotics | 14/250 | Weiß
          !add Matchbox | Porsche 911 | MBX City | 5/100 | Blau
          !add Diecast | Nissan GT-R | 3
        """
        user_id = str(ctx.author.id)
        user_name = ctx.author.display_name
        user_role = db.get_user_role(user_id)
        is_owner = (user_id == str(self.user_richy))

        if user_role == "scout" and not is_owner:
            t_id = db.get_scout_target(user_id) or self.user_richy
            t_user = self.bot.get_user(int(t_id)) if (t_id and t_id.isdigit()) else None
            t_name = t_user.display_name if t_user else "deinen Sammler"
            await ctx.send(
                f"🔒 **Du bist als Scout für {t_name} eingetragen.**\n"
                f"Scouts verwalten keine eigene Sammlung, sondern kaufen Autos im Laden per Foto & Klick auf **`🛍️ Gekauft!`**.\n"
                f"*(Möchtest du eine eigene Sammlung anlegen? Wechsle deine Rolle mit `/rolle` zu Collector!)*",
                ephemeral=True
            )
            return

        args = text.strip()

        # Fall 1: Keine Argumente -> Biete Formular-Buttons für Typ & Schnelltipp
        if not args:
            view = ManualAddView(self.bot, ctx.author.id)
            embed = discord.Embed(
                title="🏎️ Auto manuell zur Sammlung hinzufügen",
                color=discord.Color.blue(),
                description=(
                    "Wähle den **Typ** des Modells aus, um das Formular zu öffnen:\n\n"
                    "🔥 **Hot Wheels** • Standard Hot Wheels Modell\n"
                    "📦 **Matchbox** • Matchbox Modell\n"
                    "🚗 **Diecast (Sonstige)** • Majorette, Maisto, Greenlight etc.\n\n"
                    "**Oder nutze die Text-Schnelleingabe:**\n"
                    "`!add [Typ |] Modell | Reihe | Nummer | Farbe | Stückzahl`\n\n"
                    "**Beispiele:**\n"
                    "• `!add 2x Porsche GT3 RS | HW Exotics | 14/250 | Weiß`\n"
                    "• `!add Matchbox | Porsche 911 | MBX City | 5/100 | Blau`\n"
                    "• `!add Diecast | Nissan GT-R | 3`"
                )
            )
            msg = await ctx.send(embed=embed, view=view)
            view.message = msg
            return

        # Schnelle Quantitäts-Erkennung am Anfang oder Ende (z.B. "2x Porsche" oder "x3")
        qty_to_add = 1
        qty_match = re.search(r"\b(\d+)\s*x\b", args, re.IGNORECASE)
        if qty_match:
            qty_to_add = max(1, int(qty_match.group(1)))
            args = re.sub(r"\b" + qty_match.group(1) + r"\s*x\b", "", args, flags=re.IGNORECASE).strip()

        # Typ-Erkennung aus Prefix (z.B. "Matchbox: Porsche..." oder "mb Porsche...")
        brand = "Hot Wheels"
        brand_map = {
            "hot wheels": "Hot Wheels",
            "hotwheels": "Hot Wheels",
            "hw": "Hot Wheels",
            "matchbox": "Matchbox",
            "mb": "Matchbox",
            "diecast": "Diecast",
            "sonstige": "Diecast",
            "sonstiges": "Diecast"
        }

        prefix_match = re.match(r"^(matchbox|mb|hot\s*wheels|hotwheels|hw|diecast|sonstige)\s*[:\-]\s*", args, re.IGNORECASE)
        if prefix_match:
            prefix_val = prefix_match.group(1).lower().replace(" ", "")
            for k, v in brand_map.items():
                if k.replace(" ", "") == prefix_val:
                    brand = v
                    break
            args = args[prefix_match.end():].strip()

        # Fall 2: Argumente übergeben -> Trennung per | oder ,
        if "|" in args:
            parts = [p.strip() for p in args.split("|") if p.strip()]
        elif "," in args:
            parts = [p.strip() for p in args.split(",") if p.strip()]
        else:
            parts = [args]

        # Wenn der erste oder letzte Teil ein bekannter Typ ist
        if parts and parts[0].lower() in brand_map:
            brand = brand_map[parts[0].lower()]
            parts.pop(0)
        elif len(parts) >= 2 and parts[-1].lower() in brand_map:
            brand = brand_map[parts[-1].lower()]
            parts.pop()

        # Wenn der letzte Teil eine reine Zahl ist (und es mehrere Teile gibt), ist es die Stückzahl!
        if len(parts) >= 2 and parts[-1].isdigit() and int(parts[-1]) > 0 and len(parts[-1]) <= 4:
            qty_to_add = int(parts.pop())

        model = parts[0] if parts else "Unbekannt"
        series = parts[1] if len(parts) > 1 else ""
        car_number = parts[2] if len(parts) > 2 else ""
        color = parts[3] if len(parts) > 3 else "Unbekannt"

        # Falls nur 2 Teile und 2. Teil wie Nummer aussieht (z.B. "14/250"):
        if len(parts) == 2 and ("/" in parts[1] or parts[1].isdigit()):
            car_number = parts[1]
            series = ""

        # Wenn nur der Modellname übergeben wurde, fragen wir im Chat nach Typ, Serie, Nummer, Farbe und Stückzahl!
        if len(parts) == 1:
            def check(m):
                return m.author == ctx.author and m.channel == ctx.channel

            try:
                await ctx.send(
                    f"🏎️ **Modell erkannt:** `{model}`\n"
                    f"🏷️ Welcher **Typ** ist das Modell? (`1`: 🔥 Hot Wheels, `2`: 📦 Matchbox, `3`: 🚗 Sonstiger Diecast - Standard: `1`):"
                )
                msg_b = await self.bot.wait_for("message", timeout=30.0, check=check)
                b_ans = msg_b.content.strip().lower()
                if b_ans in ("2", "matchbox", "mb"):
                    brand = "Matchbox"
                elif b_ans in ("3", "diecast", "sonstige", "sonstiges"):
                    brand = "Diecast"
                elif b_ans in ("1", "hot wheels", "hotwheels", "hw"):
                    brand = "Hot Wheels"

                user_series = db.get_user_series(user_id)
                s_suggest = ""
                if user_series:
                    s_suggest = "\n💡 **Serien aus deiner Sammlung:** " + " • ".join([f"`{s}`" for s in user_series[:4]])
                await ctx.send(
                    f"Aus welcher **Reihe / Serie** ist der Wagen? (z.B. `HW Exotics` oder schreibe `skip`):{s_suggest}"
                )
                msg_series = await self.bot.wait_for("message", timeout=45.0, check=check)
                if msg_series.content.strip().lower() not in ("skip", "-", "nein", "keine", "none"):
                    series = msg_series.content.strip()

                await ctx.send(f"🔢 Welche **Nummer** hat das Modell? (z.B. `14/250` oder `skip`):")
                msg_num = await self.bot.wait_for("message", timeout=45.0, check=check)
                if msg_num.content.strip().lower() not in ("skip", "-", "nein", "keine", "none"):
                    car_number = msg_num.content.strip()

                await ctx.send(f"🎨 Welche **Farbe** hat das Modell? (z.B. `Weiß` oder `skip`):")
                msg_color = await self.bot.wait_for("message", timeout=45.0, check=check)
                if msg_color.content.strip().lower() not in ("skip", "-", "nein", "keine", "none"):
                    color = msg_color.content.strip()

                await ctx.send(f"🔢 Wie viele **Stück** möchtest du eintragen? (Standard: `1` oder Zahl wie `2`, `3`):")
                msg_qty = await self.bot.wait_for("message", timeout=30.0, check=check)
                q_txt = msg_qty.content.strip()
                if q_txt.isdigit() and int(q_txt) > 0:
                    qty_to_add = int(q_txt)

            except asyncio.TimeoutError:
                await ctx.send("⏱️ Zeitüberschreitung. Speichere das Auto mit den bisherigen Daten...")

        car_id, is_new, qty = db.add_car(
            user_id=user_id,
            user_name=user_name,
            brand=brand,
            model_name=model,
            color=color,
            series=series,
            image_url="",
            hunt_status="none",
            car_number=car_number,
            quantity=qty_to_add
        )

        if hasattr(self.bot, "dashboard"):
            log_txt = f"Manuell hinzugefügt: #{car_id} {brand} {model} ({qty_to_add}x)" if is_new else f"Menge erhöht: #{car_id} {brand} {model} (+{qty_to_add} -> {qty}x)"
            self.bot.dashboard.trigger_update(log_txt, category="BUY")

        brand_icons = {"Hot Wheels": "🔥", "Matchbox": "📦", "Diecast": "🚗"}
        b_icon = brand_icons.get(brand, "🚗")

        if is_new:
            qty_info = f" ({qty} Stück)" if qty > 1 else ""
            embed = discord.Embed(
                title=f"✅ Auto erfolgreich gespeichert! (ID: `#{car_id}`)",
                color=discord.Color.green(),
                description=(
                    f"**{b_icon} {brand} {model}**{qty_info} wurde zu deiner Sammlung hinzugefügt.\n\n"
                    f"👉 **Bist du fertig oder möchtest du weitere Autos hinzufügen?**"
                )
            )
        else:
            embed = discord.Embed(
                title=f"📦 Doppeltes Modell! Jetzt {qty}x vorhanden (ID: `#{car_id}`)",
                color=discord.Color.green(),
                description=(
                    f"**{b_icon} {brand} {model}** war bereits vorhanden. Es wurden **+{qty_to_add} Stück** hinzugefügt (neuer Gesamtbestand: **{qty}x**, keine neue ID vergeben).\n\n"
                    f"👉 **Bist du fertig oder möchtest du weitere Autos hinzufügen?**"
                )
            )

        embed.add_field(name="🏷️ Typ / Marke", value=f"{b_icon} {brand}", inline=True)
        if series:
            embed.add_field(name="📦 Serie / Reihe", value=series, inline=True)
        if car_number:
            embed.add_field(name="🔢 Sammlernummer", value=car_number, inline=True)
        if color and color != "Unbekannt":
            embed.add_field(name="🎨 Farbe", value=color, inline=True)
        embed.add_field(name="🔢 Gesamtbestand", value=f"**{qty} Stück**", inline=True)

        followup_view = AddCarFollowupView(
            bot=self.bot,
            author_id=ctx.author.id,
            current_brand=brand,
            session_count=1
        )
        conf_msg = await ctx.send(embed=embed, view=followup_view)
        followup_view.message = conf_msg

    # ==========================================
    # SAMMLUNG, SUCHE & STATS
    # ==========================================

    @commands.hybrid_command(
        name="sammlung",
        aliases=["collection"],
        description="Zeigt deine Autosammlung mit interaktiven Blätter-Buttons an."
    )
    @app_commands.describe(
        filter="Optional: Filter nach Automarke, Typ oder Hunt (z.B. Porsche, Matchbox, TH)",
        seite="Optional: Direkt zu einer bestimmten Seite springen",
        user="Optional: Sieh dir die Sammlung deines Hunting-Buddies an"
    )
    async def show_collection(self, ctx: commands.Context, filter: str = "", seite: int = 1, user: discord.Member = None):
        """
        Zeigt eine Autosammlung mit interaktiven Blätter-Buttons an.
        Beispiele:
          /sammlung (Eigene Sammlung)
          /sammlung filter:porsche (Filter nach Porsche)
          /sammlung user:@Buddy (Sammlung deines Buddies ansehen)
          !sammlung 2 (Direkt zu Seite 2)
        """
        target_user = user or ctx.author
        if ctx.message and ctx.message.mentions and not user:
            target_user = ctx.message.mentions[0]

        # Wenn der Nutzer ein Scout ist und kein Ziel angegeben hat: Automatisch den Sammler zeigen!
        if not user and not (ctx.message and ctx.message.mentions):
            u_role = db.get_user_role(str(ctx.author.id))
            if u_role == "scout":
                scout_target = db.get_scout_target(str(ctx.author.id)) or self.user_richy
                if scout_target and scout_target.isdigit():
                    t_member = ctx.guild.get_member(int(scout_target)) if ctx.guild else None
                    if not t_member:
                        t_member = self.bot.get_user(int(scout_target))
                    if t_member:
                        target_user = t_member

        # Wenn filter eine Zahl ist (z.B. "!sammlung 2")
        if filter.isdigit() and int(filter) > 0 and seite == 1:
            seite = int(filter)
            filter = ""
        elif filter.startswith("<@") and filter.endswith(">"):
            filter = ""

        # Berechtigungsprüfung (Privatsphäre)
        if not db.can_view_collection(str(target_user.id), str(ctx.author.id)):
            await ctx.send(
                f"🔒 **Sammlung ist privat!**\n"
                f"{target_user.mention} hat die Sammlung auf privat oder nur für verknüpfte Buddies gestellt.\n"
                f"*(Tipp: Mit `/buddy @User` könnt ihr euch als Hunting-Buddies verbinden)*"
            )
            return

        cars = db.get_filtered_cars(str(target_user.id), filter_query=filter)

        if not cars:
            if filter:
                await ctx.send(f"🔍 Keine Autos in der Sammlung von {target_user.display_name} gefunden, die zu `{filter}` passen.")
            else:
                msg_target = "Deine Sammlung ist" if target_user.id == ctx.author.id else f"Die Sammlung von {target_user.display_name} ist"
                await ctx.send(f"📭 {msg_target} aktuell noch leer! Füge Autos mit `/add` oder per Foto hinzu.")
            return

        view = CollectionView(
            bot=self.bot,
            cars=cars,
            viewer_id=ctx.author.id,
            owner_id=target_user.id,
            owner_name=target_user.display_name,
            filter_query=filter,
            page=seite,
            per_page=8
        )
        embed = view.build_embed()
        msg = await ctx.send(embed=embed, view=view)
        view.message = msg

    @commands.hybrid_command(
        name="bearbeiten",
        aliases=["edit", "aendern", "ändern"],
        description="Bearbeitet ein Auto in deiner Sammlung (Modell, Typ, Serie, Nummer, Farbe)."
    )
    @app_commands.describe(car_id="Die Sammlungs-ID des Autos (siehst du mit /sammlung)")
    async def edit_car_cmd(self, ctx: commands.Context, car_id: int):
        """Bearbeitet ein Auto in deiner Sammlung (/bearbeiten car_id:5 oder !bearbeiten 5)."""
        user_id = str(ctx.author.id)
        user_role = db.get_user_role(user_id)
        is_owner = (user_id == str(self.user_richy))
        if user_role == "scout" and not is_owner:
            await ctx.send("🔒 Als Scout verwaltest du keine Sammlung. Das Bearbeiten von Autos ist Sammlern vorbehalten!", ephemeral=True)
            return

        car = db.get_car_by_id(car_id, user_id)
        if not car:
            await ctx.send(f"❌ Kein Auto mit der ID `#{car_id}` in deiner Sammlung gefunden.")
            return

        if ctx.interaction:
            modal = EditCarModal(self.bot, car)
            await ctx.interaction.response.send_modal(modal)
        else:
            view = EditPromptView(self.bot, car)
            b_icon = "🔥" if car.get("brand") == "Hot Wheels" else ("📦" if car.get("brand") == "Matchbox" else "🚗")
            embed = discord.Embed(
                title=f"✏️ Auto #{car['id']} bearbeiten",
                color=discord.Color.blue(),
                description=(
                    f"Ausgewählt: {b_icon} **{car['brand']} {car['model_name']}**\n"
                    f"> 🎨 **Farbe:** {car.get('color', 'N/A')} • 🏷️ **Serie:** {car.get('series', 'N/A')} • 🔢 **Nr:** {car.get('car_number', 'N/A')}\n\n"
                    f"👉 **Klicke auf den Button unten, um das Bearbeitungs-Formular zu öffnen:**"
                )
            )
            await ctx.send(embed=embed, view=view)

    @commands.hybrid_command(
        name="serie_umbenennen",
        aliases=["serie_bearbeiten", "serie_aendern", "rename_series"],
        description="Benennt eine Reihe / Serie für alle deine Autos auf einmal um."
    )
    @app_commands.describe(
        alte_serie="Name der bestehenden Serie, die geändert werden soll",
        neue_serie="Neuer Name für diese Serie"
    )
    async def rename_series_cmd(self, ctx: commands.Context, alte_serie: str, neue_serie: str):
        """Benennt eine bestehende Serie für alle Autos des Nutzers um (/serie_umbenennen alte_serie:... neue_serie:...)."""
        user_id = str(ctx.author.id)
        user_role = db.get_user_role(user_id)
        is_owner = (user_id == str(self.user_richy))
        if user_role == "scout" and not is_owner:
            await ctx.send("🔒 Als Scout verwaltest du keine Sammlung. Das Umbenennen von Serien ist Sammlern vorbehalten!", ephemeral=True)
            return
        count, affected = db.rename_user_series(user_id, alte_serie, neue_serie)
        if count == 0:
            user_series = db.get_user_series(user_id)
            hint = f"\n💡 Deine aktuellen Serien: {', '.join(f'`{s}`' for s in user_series[:8])}" if user_series else ""
            await ctx.send(f"❌ Keine Autos mit der Serie `'{alte_serie}'` gefunden.{hint}")
            return

        if hasattr(self.bot, "dashboard"):
            self.bot.dashboard.trigger_update(f"Serie geändert: '{alte_serie}' -> '{neue_serie}' ({count} Autos)", category="INFO")

        embed = discord.Embed(
            title="🏷️ Serie erfolgreich umbenannt!",
            color=discord.Color.green(),
            description=(
                f"Die Serie **`{alte_serie}`** wurde für **{count} Auto(s)** zu **`{neue_serie}`** aktualisiert!\n\n"
                f"**Betroffene Modelle:**\n"
            )
        )
        sample = affected[:8]
        for car in sample:
            num_str = f" `[{car.get('car_number')}]`" if car.get("car_number") else ""
            embed.description += f"• **`#{car['id']}`** {car.get('brand', 'Hot Wheels')} **{car['model_name']}**{num_str}\n"
        if len(affected) > 8:
            embed.description += f"*... und {len(affected) - 8} weitere Autos.*\n"

        embed.set_footer(text="Tipp: In !sammlung siehst du deine aktualisierten Autos.")
        await ctx.send(embed=embed)

    @rename_series_cmd.autocomplete("alte_serie")
    async def alte_serie_autocomplete(self, interaction: discord.Interaction, current: str) -> list[app_commands.Choice[str]]:
        user_id = str(interaction.user.id)
        series_list = db.get_user_series(user_id)
        cur = current.strip().lower()
        matches = [s for s in series_list if cur in s.lower()] if cur else series_list
        return [app_commands.Choice(name=s[:100], value=s[:100]) for s in matches[:25]]

    @commands.hybrid_command(
        name="auto",
        aliases=["car", "detail", "details"],
        description="Zeigt ein bestimmtes Auto im Detail mit Foto & Aktionen an."
    )
    @app_commands.describe(car_id="Die Sammlungs-ID des Autos (z.B. 1 oder 42)")
    async def show_car_detail(self, ctx: commands.Context, car_id: int):
        """Zeigt ein bestimmtes Auto im Detail an (/auto car_id:5 oder !auto 5)."""
        user_id = str(ctx.author.id)
        car = db.get_car_by_id(car_id, user_id)
        if not car:
            car_any = db.get_car_by_id(car_id)
            if car_any and not db.can_view_collection(str(car_any["user_id"]), user_id):
                await ctx.send("🔒 Dieses Auto gehört zu einer privaten Sammlung.")
                return
            car = car_any

        if not car:
            await ctx.send(f"❌ Kein Auto mit der ID `#{car_id}` gefunden.")
            return

        await _refresh_car_image_if_expired(self.bot, car)
        embed = build_single_car_embed(car)
        view = SingleCarView(self.bot, car, ctx.author.id) if str(car.get("user_id")) == user_id else None
        await ctx.send(embed=embed, view=view)

    @commands.hybrid_command(
        name="suche",
        aliases=["find", "search"],
        description="Durchsucht deine Sammlung nach Begriffen (Modell, Farbe, Reihe, Nummer)."
    )
    @app_commands.describe(query="Suchbegriff (z.B. Porsche, Weiß, HW Exotics, 14/250)")
    async def search_collection(self, ctx: commands.Context, *, query: str):
        """Durchsucht deine Sammlung nach Begriffen (z.B. /suche query:Porsche oder !suche 14/250)."""
        user_id = str(ctx.author.id)
        user_role = db.get_user_role(user_id)
        search_target_id = user_id
        target_name = "deiner"

        if user_role == "scout":
            scout_target = db.get_scout_target(user_id) or self.user_richy
            if scout_target:
                search_target_id = scout_target
                t_user = ctx.guild.get_member(int(search_target_id)) if (ctx.guild and search_target_id.isdigit()) else None
                if not t_user and search_target_id.isdigit():
                    t_user = self.bot.get_user(int(search_target_id))
                target_name = f"{t_user.display_name}s" if t_user else "Sammler-"

        results = db.search_cars(search_target_id, query)

        if not results:
            if user_role == "scout":
                await ctx.send(f"🔍 Kein Auto in {target_name} Sammlung gefunden, das zu `{query}` passt.\n✨ **Sieht gut aus! Das Modell fehlt {target_name} anscheinend noch.**")
            else:
                await ctx.send(f"🔍 Keine Autos gefunden, die zu `{query}` passen.")
            return

        owner_id_int = int(search_target_id) if str(search_target_id).isdigit() else ctx.author.id
        view = SearchView(self.bot, results, query, viewer_id=ctx.author.id, owner_id=owner_id_int, per_page=6)
        embed = view.build_embed()
        if user_role == "scout":
            embed.title = f"🔍 Suchergebnisse in {target_name} Sammlung"
        msg = await ctx.send(embed=embed, view=view)
        view.message = msg

    @commands.hybrid_command(
        name="stats",
        aliases=["statistik", "statistiken"],
        description="Zeigt Statistiken und dein Marken-Ranking (Porsche, Mazda, Ferrari...)."
    )
    @app_commands.describe(user="Optional: Statistiken deines Hunting-Buddies ansehen")
    async def show_stats(self, ctx: commands.Context, user: discord.Member = None):
        """Zeigt Statistiken zur Sammlung an, sortiert nach den beliebtesten Automarken."""
        target_user = user or ctx.author
        if ctx.message and ctx.message.mentions and not user:
            target_user = ctx.message.mentions[0]

        if not db.can_view_collection(str(target_user.id), str(ctx.author.id)):
            await ctx.send(f"🔒 Die Statistiken von {target_user.mention} sind privat.")
            return

        user_id = str(target_user.id)
        stats = db.get_stats(user_id)
        
        if stats["total"] == 0:
            msg_target = "Deine Sammlung ist" if target_user.id == ctx.author.id else f"Die Sammlung von {target_user.display_name} ist"
            await ctx.send(f"📭 {msg_target} aktuell noch leer!")
            return

        embed = discord.Embed(
            title=f"📊 Sammler-Statistiken von {target_user.display_name}",
            color=discord.Color.from_rgb(155, 89, 182)
        )
        total_cars = stats['total']
        distinct_cars = stats.get('distinct', total_cars)
        total_txt = f"🚗 **{total_cars}** Autos im Besitz"
        if distinct_cars != total_cars:
            total_txt += f" • **{distinct_cars}** verschiedene Modelle"
        embed.add_field(name="📦 Gesamtübersicht", value=total_txt, inline=False)

        if stats.get("diecast_types"):
            type_emojis = {"Hot Wheels": "🔥", "Matchbox": "📦", "Diecast": "🚗"}
            type_strs = [f"{type_emojis.get(t, '🚗')} **{t}:** {cnt}x" for t, cnt in stats["diecast_types"].items()]
            embed.add_field(name="🏷️ Hersteller-Verteilung", value="  │  ".join(type_strs), inline=False)

        if stats.get("th_total"):
            embed.add_field(name="💎 Seltene Jagd-Trophäen", value=f"💎🔥 **{stats['th_total']}** Treasure Hunts & Super Chases in der Sammlung!", inline=False)

        if stats["brands"]:
            medals = ["🥇", "🥈", "🥉"]
            brand_lines = []
            for idx, (brand, count) in enumerate(stats["brands"].items()):
                icon = medals[idx] if idx < 3 else "•"
                pct = round((count / total_cars) * 100) if total_cars else 0
                brand_lines.append(f"{icon} **{brand}**: {count} Autos `({pct}%)`")
            embed.add_field(name="🏆 Top-Marken Ranking", value="\n".join(brand_lines[:12]), inline=False)

        embed.set_footer(text="HotWheels Radar • Statistiken aktualisieren sich automatisch bei jedem Kauf")
        await ctx.send(embed=embed)

    @commands.hybrid_command(
        name="loeschen",
        aliases=["löschen", "delete", "del", "remove"],
        description="Löscht ein Auto anhand der ID aus deiner Sammlung."
    )
    @app_commands.describe(car_id="Die Sammlungs-ID des Autos (siehst du mit /sammlung)")
    async def delete_car(self, ctx: commands.Context, car_id: int):
        """Löscht ein Auto anhand der ID aus deiner Sammlung mit Sicherheitsabfrage (z.B. /loeschen car_id:5 oder !löschen 5)."""
        user_id = str(ctx.author.id)
        user_role = db.get_user_role(user_id)
        is_owner = (user_id == str(self.user_richy))
        if user_role == "scout" and not is_owner:
            await ctx.send("🔒 Als Scout verwaltest du keine Sammlung. Das Löschen von Autos ist Sammlern vorbehalten!", ephemeral=True)
            return

        car = db.get_car_by_id(car_id, user_id)

        if not car:
            await ctx.send(f"❌ Kein Auto mit der ID `#{car_id}` in deiner Sammlung gefunden.")
            return

        badge = ""
        h = car.get("hunt_status")
        if h == "super_treasure_hunt":
            badge = " 💎 ($TH)"
        elif h == "treasure_hunt":
            badge = " 🔥 (TH)"
        elif h == "super_chase":
            badge = " ⭐ (Super Chase)"

        qty = car.get("quantity") or 1
        qty_info = f"\n📦 **Vorhandene Stückzahl:** {qty}x" if qty > 1 else ""
        if qty > 1:
            hint = f"ℹ️ *Du besitzt dieses Modell {qty}x. Du kannst wählen, ob du nur 1 Exemplar abziehen möchtest (ID bleibt erhalten) oder alle komplett löschst.*"
        else:
            hint = "⚠️ *Hinweis: Nach dem Löschen rücken alle nachfolgenden Autos automatisch um eine Nummer nach vorne!*"

        embed = discord.Embed(
            title=f"⚠️ Auto wirklich löschen? (ID `#{car['id']}`)",
            color=discord.Color.dark_orange(),
            description=(
                f"Möchtest du das folgende Auto wirklich aus deiner Sammlung entfernen?\n\n"
                f"🏎️ **Modell:** {car['brand']} {car['model_name']}{badge}\n"
                f"📦 **Serie:** {car.get('series') or 'Keine Angabe'}\n"
                f"🔢 **Nummer:** {car.get('car_number') or 'Keine Angabe'}\n"
                f"🎨 **Farbe:** {car.get('color') or 'Keine Angabe'}{qty_info}\n"
                f"📅 **Hinzugefügt:** {car.get('added_at')}\n\n"
                f"{hint}"
            )
        )
        if car.get("image_url"):
            embed.set_thumbnail(url=car["image_url"])

        embed.set_footer(text="Wähle eine Aktion unten (Timeout nach 60 Sekunden).")

        view = DeleteConfirmView(self.bot, car, ctx.author.id)
        await ctx.send(embed=embed, view=view)

    # ==========================================
    # BUDDY, EINSTELLUNGEN & PRIVATSPHÄRE
    # ==========================================

    @commands.hybrid_command(
        name="buddy",
        aliases=["partner", "user", "freund", "freundin", "crew", "team"],
        description="Verknüpft oder verwaltet deinen Hunting- & Shopping-Buddy."
    )
    @app_commands.describe(
        action="Aktion auswählen: status (prüfen), add (verknüpfen) oder remove (trennen)",
        user="Der Nutzer, den du als Hunting-Buddy verknüpfen möchtest"
    )
    @app_commands.choices(action=[
        app_commands.Choice(name="ℹ️ Status prüfen", value="status"),
        app_commands.Choice(name="🤝 Buddy verknüpfen", value="add"),
        app_commands.Choice(name="👋 Verknüpfung aufheben", value="remove")
    ])
    async def buddy_cmd(self, ctx: commands.Context, action: str = "status", user: discord.Member = None):
        """
        Verknüpft oder verwaltet deinen Hunting- & Shopping-Buddy.
        Beispiele:
          /buddy action:add user:@User
          /buddy action:status
          /buddy action:remove
          !buddy @User
        """
        user_id = str(ctx.author.id)
        target = user
        if ctx.message and ctx.message.mentions and not target:
            target = ctx.message.mentions[0]
            action = "add"

        action = action.lower()
        if action in ("add", "set", "link") and target:
            if target.id == ctx.author.id:
                await ctx.send("❌ Du kannst dich nicht selbst als Buddy eintragen!")
                return
            db.update_user_settings(user_id, partner_id=str(target.id))
            db.update_user_settings(str(target.id), partner_id=user_id)
            embed = discord.Embed(
                title="🤝 Hunting-Buddy erfolgreich verknüpft!",
                color=discord.Color.green(),
                description=(
                    f"Du ({ctx.author.mention}) und {target.mention} seid nun als **Hunting-Buddies** verbunden! 🏎️💨\n\n"
                    f"**Was bedeutet das?**\n"
                    f"• 📸 Der Foto-Radar prüft im Laden automatisch **beide** Sammlungen auf Duplikate!\n"
                    f"• 🎯 Findet jemand ein Auto von der **Wunschliste** des anderen, schlägt der Bot Alarm!\n"
                    f"• 👁️ Ihr könnt gegenseitig eure Sammlung einsehen (`/sammlung user:@Buddy`), selbst wenn die Sichtbarkeit auf *Nur Buddies* steht."
                )
            )
            await ctx.send(embed=embed)

        elif action in ("remove", "delete", "unlink", "trennen", "loeschen", "löschen"):
            db.update_user_settings(user_id, partner_id="")
            await ctx.send("👋 Buddy-Verknüpfung wurde erfolgreich aufgehoben.")

        else:
            settings = db.get_user_settings(user_id)
            p_id = settings.get("partner_id", "")
            if p_id and str(p_id).isdigit():
                p_user = self.bot.get_user(int(p_id))
                p_text = p_user.mention if p_user else f"`ID: {p_id}`"
                await ctx.send(f"🤝 Dein aktuell verknüpfter Hunting-Buddy ist {p_text}.\n*(Trennen mit `/buddy action:remove` oder `!buddy remove`)*")
            else:
                await ctx.send(
                    "ℹ️ Du hast aktuell keinen Hunting-Buddy verknüpft.\n"
                    "👉 Verknüpfe jemanden mit: `/buddy action:add user:@User` oder `!buddy @User`"
                )

    @commands.hybrid_command(
        name="settings",
        aliases=["einstellungen", "config"],
        description="Öffnet das interaktive Einstellungsmenü (Privatsphäre, Hunting-Buddy, Alarme)."
    )
    async def settings_cmd(self, ctx: commands.Context):
        """Öffnet das interaktive Einstellungsmenü (Privatsphäre, Sichtbarkeit, Hunting-Buddy, Alarme)."""
        view = SettingsView(self.bot, ctx.author.id)
        embed = view.build_embed()
        msg = await ctx.send(embed=embed, view=view)
        view.message = msg

    # ==========================================
    # WUNSCHLISTE & JAGDLISTE
    # ==========================================

    @commands.hybrid_command(
        name="wishlist",
        aliases=["wunschliste", "wuensche", "wünsche", "huntlist"],
        description="Verwaltet deine Jagd- und Wunschliste."
    )
    @app_commands.describe(
        action="Aktion auswählen: ansehen (list), hinzufügen (add) oder entfernen (remove)",
        modell="Das Modell, das du suchst oder entfernen möchtest",
        notiz="Optionale Notiz (z.B. Gesuchte Farbe oder Serie)"
    )
    @app_commands.choices(action=[
        app_commands.Choice(name="📋 Wunschliste anzeigen", value="list"),
        app_commands.Choice(name="➕ Modell hinzufügen", value="add"),
        app_commands.Choice(name="🗑️ Modell entfernen", value="remove")
    ])
    async def wishlist_cmd(self, ctx: commands.Context, action: str = "list", modell: str = "", notiz: str = ""):
        """
        Verwaltet deine Wunschliste / Jagdliste.
        Beispiele:
          /wishlist
          /wishlist action:add modell:Porsche 911 GT3 RS notiz:Blau
          /wishlist action:remove modell:1
          !wishlist add Porsche 911 GT3 RS | Blau
        """
        user_id = str(ctx.author.id)
        user_role = db.get_user_role(user_id)
        is_owner = (user_id == str(self.user_richy))
        action_clean = action.lower().strip()

        # Fall: User tippt im Text '!wishlist Porsche 911' ohne 'add'
        if action_clean not in ("list", "show", "add", "neu", "remove", "del", "delete", "löschen", "loeschen", "clear"):
            modell = f"{action} {modell}".strip()
            action_clean = "add"

        if user_role == "scout" and not is_owner and action_clean in ("add", "neu", "remove", "del", "delete", "löschen", "loeschen", "clear"):
            await ctx.send("🔒 Als Scout kannst du die Wunschliste deines Sammlers nur ansehen (`/wishlist`). Das Hinzufügen übernimmt der Sammler!", ephemeral=True)
            return

        if action_clean in ("add", "neu"):
            if not modell:
                await ctx.send("❌ Bitte gib das Modell an, das du suchen möchtest! (z.B. `/wishlist action:add modell:Porsche 911 notiz:Blau`)")
                return
            notes = notiz
            model_name = modell
            if "|" in modell and not notiz:
                parts = [p.strip() for p in modell.split("|") if p.strip()]
                model_name = parts[0]
                notes = parts[1] if len(parts) > 1 else ""

            item_id = db.add_to_wishlist(user_id, model_name=model_name, notes=notes)
            if hasattr(self.bot, "dashboard"):
                self.bot.dashboard.trigger_update(f"Wunschliste: {model_name} hinzugefügt", category="HUNT")
            note_str = f" *(Notiz: {notes})*" if notes else ""
            embed = discord.Embed(
                title="🎯 Zur Wunschliste hinzugefügt!",
                color=discord.Color.green(),
                description=(
                    f"**{model_name}**{note_str} steht nun auf deiner Jagdliste!\n\n"
                    f"📸 **Radar-Alarm:** Sobald du oder deine Scouts im Laden ein Foto von diesem Modell hochladen, "
                    f"schlägt der Bot sofort Alarm, damit es nicht verpasst wird!"
                )
            )
            embed.set_footer(text=f"Eintrag #{item_id} • Alle Wünsche anzeigen mit /wishlist")
            await ctx.send(embed=embed)

        elif action_clean in ("remove", "del", "delete", "löschen", "loeschen"):
            if not modell:
                await ctx.send("❌ Bitte gib die Nummer oder den Namen des Eintrags an! (z.B. `/wishlist action:remove modell:2`)")
                return
            success, name = db.remove_from_wishlist(user_id, modell)
            if success:
                if hasattr(self.bot, "dashboard"):
                    self.bot.dashboard.trigger_update(f"Wunschliste: {name} entfernt", category="INFO")
                await ctx.send(f"✅ **{name}** wurde von deiner Wunschliste entfernt.")
            else:
                await ctx.send(f"❌ Kein passender Eintrag für `{modell}` auf deiner Wunschliste gefunden.")

        else:  # "list"
            wish_target_id = user_id
            wish_target_name = ctx.author.display_name
            if user_role == "scout":
                scout_target = db.get_scout_target(user_id) or self.user_richy
                if scout_target:
                    wish_target_id = scout_target
                    t_user = ctx.guild.get_member(int(scout_target)) if (ctx.guild and scout_target.isdigit()) else None
                    if not t_user and scout_target.isdigit():
                        t_user = self.bot.get_user(int(scout_target))
                    wish_target_name = t_user.display_name if t_user else "Sammler"

            items = db.get_wishlist(wish_target_id)
            if not items:
                msg = f"🎯 Die Wunschliste von **{wish_target_name}** ist aktuell noch leer!" if user_role == "scout" else "🎯 **Deine Wunschliste ist aktuell noch leer!**\nFüge Modelle hinzu mit: `/wishlist action:add modell:[Modell]` oder `!wishlist add [Modell]`"
                await ctx.send(msg)
                return

            embed = discord.Embed(
                title=f"🎯 Jagd- & Wunschliste von {wish_target_name} ({len(items)} Wünsche)",
                color=discord.Color.from_rgb(255, 193, 7),
                description=f"Diese Modelle werden aktuell in Läden gesucht:\n────────────────────────────────────────\n\n"
            )
            cards = []
            for it in items:
                brand = it.get("brand") or "Hot Wheels"
                b_icon = "🔥" if brand == "Hot Wheels" else ("📦" if brand == "Matchbox" else "🚗")
                note_str = f"\n> 📝 Notiz: *{it['notes']}*" if it.get("notes") else "\n> 📝 *Keine Notiz hinterlegt*"
                date_str = f" • 📅 {str(it.get('added_at'))[:10]}" if it.get("added_at") else ""
                cards.append(f"**`#{it['id']}`** {b_icon} **{it['model_name']}** ({brand}){date_str}{note_str}")

            embed.description += "\n\n".join(cards)
            embed.set_footer(text="HotWheels Radar • Scout-Ansicht" if user_role == "scout" else "Hinzufügen mit /wishlist add • Entfernen mit /wishlist remove")
            await ctx.send(embed=embed)

    # ==========================================
    # EXPORT & BACKUP
    # ==========================================

    @commands.hybrid_command(
        name="export",
        aliases=["backup", "csv"],
        description="Exportiert deine gesamte Autosammlung als Excel-kompatible CSV-Datei."
    )
    async def export_cmd(self, ctx: commands.Context):
        """Exportiert deine gesamte Autosammlung als Excel-kompatible CSV-Datei (/export oder !export)."""
        user_id = str(ctx.author.id)
        user_role = db.get_user_role(user_id)
        is_owner = (user_id == str(self.user_richy))
        if user_role == "scout" and not is_owner:
            await ctx.send("🔒 Als Scout verwaltest du keine eigene Sammlung zum Exportieren.", ephemeral=True)
            return

        cars = db.get_user_cars(user_id)

        if not cars:
            await ctx.send("📭 Deine Sammlung ist leer, es gibt nichts zu exportieren!")
            return

        csv_str = db.export_collection_csv(user_id)
        csv_bytes = csv_str.encode("utf-8-sig")
        file_buffer = io.BytesIO(csv_bytes)
        file_buffer.seek(0)

        filename = f"sammlung_{ctx.author.name.lower().replace(' ', '_')}.csv"
        file = discord.File(fp=file_buffer, filename=filename)

        embed = discord.Embed(
            title="💾 Autosammlung erfolgreich exportiert!",
            color=discord.Color.green(),
            description=(
                f"Deine Sammlung mit **{len(cars)} Modellen** wurde exportiert.\n"
                f"Du kannst die Datei direkt in **Microsoft Excel**, **Google Sheets** oder einem Editor öffnen!"
            )
        )
        embed.set_footer(text="HotWheels Radar • Dein Sammler-Backup")
        await ctx.send(embed=embed, file=file)

    # ==========================================
    # HILFE, BEFEHLE & SYNC
    # ==========================================

    @commands.hybrid_command(
        name="hilfe",
        aliases=["help", "befehle", "commands"],
        description="Zeigt eine elegante Übersicht über alle Befehle und Funktionen des Bots."
    )
    async def help_cmd(self, ctx: commands.Context):
        """Zeigt eine elegante Übersicht über alle Befehle und Funktionen des Bots (/hilfe oder !hilfe)."""
        user_role = db.get_user_role(str(ctx.author.id))
        if user_role == "scout":
            scout_target = db.get_scout_target(str(ctx.author.id)) or self.user_richy
            t_name = "deinen Sammler"
            if scout_target and scout_target.isdigit():
                t_user = ctx.guild.get_member(int(scout_target)) if ctx.guild else None
                if not t_user:
                    t_user = self.bot.get_user(int(scout_target))
                if t_user:
                    t_name = t_user.display_name

            embed = discord.Embed(
                title="🔍 HotWheels Radar – Scout-Befehle (Einkaufshelfer)",
                color=discord.Color.green(),
                description=(
                    f"Du bist als **Scout für {t_name}** eingetragen! 🛒🏎️\n"
                    f"Hier siehst du, wie du im Supermarkt blitzschnell prüfen und mitbringen kannst:\n"
                )
            )
            embed.add_field(
                name="📸 Foto-Radar im Laden",
                value=(
                    f"• **Einfach Foto im Kanal posten**: Der Bot prüft in Sekunden, ob **{t_name}** das Auto schon hat.\n"
                    f"• **`🛍️ Gekauft!`**: Klicke auf den Button, wenn du es mitnimmst – {t_name} wird automatisch benachrichtigt!\n"
                    f"• Schlägt **Alarm**, wenn das Auto auf {t_name}s **Wunschliste** steht!"
                ),
                inline=False
            )
            embed.add_field(
                name="🔎 Suche & Wunschliste",
                value=(
                    f"• `/suche query:Name`: Prüft sofort, ob {t_name} ein Modell besitzt.\n"
                    f"• `/sammlung`: Blättere durch die Garage von {t_name}.\n"
                    f"• `/wishlist`: Zeigt dir die Wunschliste von {t_name} (seltene Jagd-Trophäen!).\n"
                    f"• `/beute`: Zeigt dir deine eingekauften Mitbringsel an."
                ),
                inline=False
            )
            embed.add_field(
                name="⚙️ Rollen-Einstellungen",
                value=(
                    f"• `/rolle`: Wechsle deine Rolle oder wähle einen anderen Sammler aus."
                ),
                inline=False
            )
            embed.set_footer(text="HotWheels Radar • Scout-Cockpit")
            await ctx.send(embed=embed)
            return

        embed = discord.Embed(
            title="🏎️ HotWheels & Matchbox Radar – Sammler-Cockpit",
            color=discord.Color.blue(),
            description=(
                "Dein intelligenter Assistent für Hot Wheels, Matchbox & Diecast Sammler!\n"
                "💡 **Alle Befehle funktionieren als Slash-Befehl (`/`) und Text-Befehl (`!`)!**"
            )
        )

        embed.add_field(
            name="📸 Radar & Foto-Scanner",
            value=(
                "• **Foto im Kanal posten**: Analysiert das Modell automatisch.\n"
                "• Erkennt **Treasure Hunts ($TH)**, **Regular Hunts (TH)** & **Super Chase**!\n"
                "• Prüft Duplikate für **dich** & deinen **Hunting-Buddy**.\n"
                "• Schlägt **Alarm**, wenn das Auto auf eurer **Wunschliste** steht!"
            ),
            inline=False
        )

        embed.add_field(
            name="🏎️ Sammlung, Beute & Suche",
            value=(
                "• `/sammlung` *(oder `!sammlung`)*: Zeigt deine Autosammlung mit **Blätter-Buttons** (`◀️` / `▶️`).\n"
                "• `/beute`: Übernehme von deinen Scouts im Laden gekaufte Autos schrittweise in deine Sammlung!\n"
                "• `/sammlung filter:porsche`: Filter nach Marke, Reihe oder Hunt (z.B. Porsche, Matchbox, TH).\n"
                "• `/suche query:Begriff`: Findet Autos fehlertolerant nach Modell, Farbe, Reihe oder Nummer.\n"
                "• `/stats`: Zeigt dein **Marken-Ranking** (Porsche, Mazda, Ferrari...) & Typen."
            ),
            inline=False
        )

        embed.add_field(
            name="➕ Autos hinzufügen & verwalten",
            value=(
                "• `/add` *(oder `!add`)*: Öffnet das Klick-Formular mit Typauswahl (**Hot Wheels**, **Matchbox**, **Diecast**).\n"
                "• `/add text:2x Porsche GT3 RS | HW Exotics | Weiß` *(Schnelleingabe)*\n"
                "• `/bearbeiten car_id:ID`: Bearbeite Modell, Serie, Farbe oder Nummer.\n"
                "• `/loeschen car_id:ID`: Löscht ein Auto mit Sicherheitsabfrage."
            ),
            inline=False
        )

        embed.add_field(
            name="🎯 Wunschliste, Rollen & Einstellungen",
            value=(
                "• `/wishlist`: Zeigt deine Wunschliste (Modelle, die du im Laden suchst).\n"
                "• `/rolle`: Wähle oder ändere deine Rolle (Collector vs. Scout).\n"
                "• `/buddy action:add user:@User`: Verbindet dich mit deinem Hunting-Buddy.\n"
                "• `/settings`: Interaktives Menü für **Privatsphäre** & Alarme.\n"
                "• `/export`: Lädt deine gesamte Sammlung als **Excel/CSV-Datei** herunter."
            ),
            inline=False
        )

        embed.set_footer(text="HotWheels Radar • Volles Sammler-Cockpit")
        await ctx.send(embed=embed)

    @commands.command(name="sync")
    async def sync_cmd(self, ctx: commands.Context):
        """Bereinigt doppelte Guild-Befehle und synchronisiert alle Slash-Befehle global mit Discord (!sync)."""
        if str(ctx.author.id) != str(self.user_richy) and not (ctx.guild and ctx.author.guild_permissions.administrator):
            await ctx.send("❌ Nur Administratoren oder Bot-Betreiber können diesen Befehl ausführen.")
            return

        status_msg = await ctx.send("🔄 Bereinige Duplikate und synchronisiere globale Slash-Befehle (/) mit Discord...")
        try:
            if ctx.guild:
                self.bot.tree.clear_commands(guild=ctx.guild)
                await self.bot.tree.sync(guild=ctx.guild)
            synced_global = await self.bot.tree.sync()
            self.bot._commands_synced = True
            count = len(synced_global)
            await status_msg.edit(content=f"✅ **{count} globale Slash-Befehle (/)** erfolgreich synchronisiert (Server-Duplikate bereinigt)!\n💡 *Tipp: Falls Discord sie am PC noch nicht aktualisiert hat, drücke einmal **Strg + R** in Discord.*")
        except Exception as e:
            await status_msg.edit(content=f"❌ Fehler bei der Synchronisation: `{e}`")

    @commands.Cog.listener()
    async def on_command_error(self, ctx: commands.Context, error: commands.CommandError):
        """Fängt Fehler bei Befehlen ab und gibt eine verständliche Rückmeldung."""
        if isinstance(error, commands.CommandNotFound):
            return
        if isinstance(error, commands.MissingRequiredArgument):
            if ctx.command and ctx.command.name in ("löschen", "loeschen"):
                await ctx.send("ℹ️ **Verwendung:** `!löschen <ID>` *(z.B. `!löschen 3`)*. Deine IDs siehst du mit `!sammlung`.")
                return
        if hasattr(self.bot, "dashboard"):
            self.bot.dashboard.log(f"Befehlsfehler ({ctx.command}): {error}", category="ERR")
        print(f"[Radar Error] Befehl {ctx.command} fehlgeschlagen: {error}")
        await ctx.send(f"⚠️ **Fehler bei Befehl `{ctx.prefix}{ctx.invoked_with}`:** `{error}`")

async def setup(bot: commands.Bot):
    await bot.add_cog(RadarCog(bot))

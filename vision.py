import os
import json
import re
import io
import time
from PIL import Image, ImageOps
from google import genai
from google.genai import types
from google.genai.errors import ServerError, ClientError

# Prioritätsliste der Modelle: Schnelle & stabile aktuelle Flash-Modelle zuerst
MODELS_TO_TRY = [
    "gemini-2.5-flash",
    "gemini-2.5-flash-lite",
    "gemini-3-flash-preview",
    "gemini-3.6-flash",
    "gemini-2.0-flash"
]

_VISION_PROMPT = """
Du bist ein absoluter Spitzen-Experte und Sammler für Hot Wheels, Matchbox und Die-Cast Modellautos.
Analysiere das beigefügte Bild extrem gründlich.

AUFGABE 1: FAHRZEUG-IDENTIFIKATION
- Bestimme das exakte Modell (z.B. "Mad Manga", "Porsche 911 GT3 RS", "Porsche 928", "Nissan Skyline GT-R R34", "1969 Dodge Charger", "'67 Camaro", "Toyota Supra MK4").
- Bei OVP (Blisterkarte): Lies den Modellnamen unten auf der Karte ab (z.B. "MAD MANGA" oder "PORSCHE 928").
- Bestimme die Reihe/Serie (z.B. "HW Exotics", "HW Turbo", "HW Art Cars", "Factory Fresh"), falls auf der Blisterkarte erkennbar.
- Bestimme die Sammlernummer (z.B. "14/250", "3/10", "204/250") oben auf der Karte oder neben dem Logo, falls sichtbar.
- Bei ausgepackten Autos: Erkenne das reale Vorbild anhand von Scheinwerfern, Kühlergrill, Linienführung, Spoiler, Felgen und Logos.
- Exakte Lackfarbe und Streifen angeben.

AUFGABE 2: TREASURE HUNT (TH) & SUPER TREASURE HUNT ($TH) ERKENNUNG
Prüfe sehr sorgfältig auf seltene Sammlerstücke:

1. REGULAR TREASURE HUNT (TH):
   - Erkennungsmerkmal: Das offizielle "Circle Flame"-Symbol (eine stilisierte Flamme innerhalb eines Kreises).
   - Dieses Logo befindet sich oft in einem Quadrat oder direkt auf den Türen, Kotflügeln oder dem Dach (Beispiel: Mad Manga hat das Circle-Flame-Logo in einem schwarzen Quadrat auf der Fahrertür!).
   - Bei OVP: Oft ist auch ein silbernes Flammen-Logo auf der Blisterkarte hinter dem Auto aufgedruckt.
   - Falls dieses Flammen-im-Kreis-Logo vorhanden ist -> hunt_status = "treasure_hunt"!

2. SUPER TREASURE HUNT ($TH / STH):
   - Erkennungsmerkmal 1: Die Buchstaben "TH" sind auf der Karosserie aufgedruckt.
   - Erkennungsmerkmal 2: Spectraflame-Lack (tiefglänzende, metallische Candy-Lackierung).
   - Erkennungsmerkmal 3: Real Riders Räder (zweiteilige Felgen mit echten Gummireifen und Profil).
   - Bei OVP: Ein goldenes Flammen-Logo auf der Karte hinter dem Auto.
   - Falls diese Merkmale zutreffen -> hunt_status = "super_treasure_hunt"!

3. MATCHBOX SUPER CHASE:
   - "SUPER CHASE" Schriftzug auf der Karte / Karosserie, Gummireifen -> hunt_status = "super_chase".

4. NORMALES MODELL:
   - Falls keine dieser Hunt-Merkmale vorhanden sind -> hunt_status = "none".

Antworte AUSSCHLIESSLICH im folgenden JSON-Format:
{
  "is_model_car": true,
  "brand": "Hot Wheels",
  "model_name": "Porsche 911 GT3 RS",
  "color": "Weiß mit roten Akzenten",
  "series": "HW Exotics",
  "car_number": "14/250",
  "details": "Schwarze Felgen, großer Heckflügel",
  "hunt_status": "none",
  "hunt_reason": ""
}
"""

_cached_client = None
_cached_api_key = None


def _get_genai_client() -> genai.Client:
    """Gibt einen wiederverwendbaren Gemini-Client zurück (wird bei Key-Wechsel erneuert)."""
    global _cached_client, _cached_api_key
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise ValueError("GEMINI_API_KEY ist nicht in den Umgebungsvariablen gesetzt!")
    if _cached_client is None or _cached_api_key != api_key:
        _cached_client = genai.Client(
            api_key=api_key,
            http_options=types.HttpOptions(timeout=12000)
        )
        _cached_api_key = api_key
    return _cached_client


def optimize_image(image_bytes: bytes) -> bytes:
    """Verkleinert Riesen-Smartphone-Fotos auf max 1400px, damit der Upload blitzschnell ist."""
    try:
        img = Image.open(io.BytesIO(image_bytes))
        img = ImageOps.exif_transpose(img)
        img.thumbnail((1400, 1400), Image.Resampling.LANCZOS)
        out = io.BytesIO()
        img.convert("RGB").save(out, format="JPEG", quality=85)
        return out.getvalue()
    except Exception:
        return image_bytes


def _build_vision_request(image_bytes: bytes) -> tuple[list, types.GenerateContentConfig]:
    """Erstellt den optimierten Bild-Part und die JSON-erzwungene Modell-Konfiguration."""
    opt_bytes = optimize_image(image_bytes)
    part = types.Part.from_bytes(data=opt_bytes, mime_type="image/jpeg")
    config = types.GenerateContentConfig(
        temperature=0.1,
        response_mime_type="application/json"
    )
    return [_VISION_PROMPT, part], config


def _raise_for_failed_vision(last_error: Exception | None):
    """Formatiert Quota- und Auslastungsfehler einheitlich."""
    err_msg = str(last_error) if last_error else ""
    if "429" in err_msg or "resource_exhausted" in err_msg.lower() or "quota" in err_msg.lower():
        raise RuntimeError(f"QUOTA_LIMIT: Google KI-Limit erreicht ({err_msg})")
    raise RuntimeError(f"Alle KI-Modelle waren kurzzeitig ausgelastet: {last_error}")


def _parse_car_response(text: str) -> dict:
    """Parst und normalisiert die strukturierte JSON-Antwort des Vision-Modells."""
    json_match = re.search(r"```(?:json)?\s*([\s\S]*?)\s*```", text)
    raw_json = json_match.group(1).strip() if json_match else text.strip()

    try:
        data = json.loads(raw_json)
        hunt_raw = str(data.get("hunt_status", "none")).strip().lower()
        if hunt_raw not in ("super_treasure_hunt", "treasure_hunt", "super_chase", "none"):
            hunt_raw = "none"

        return {
            "is_model_car": bool(data.get("is_model_car", True)),
            "brand": str(data.get("brand", "Hot Wheels")).strip(),
            "model_name": str(data.get("model_name", "Unbekanntes Modell")).strip(),
            "color": str(data.get("color", "Unbekannte Farbe")).strip(),
            "series": str(data.get("series", "")).strip(),
            "car_number": str(data.get("car_number", "")).strip(),
            "details": str(data.get("details", "")).strip(),
            "hunt_status": hunt_raw,
            "hunt_reason": str(data.get("hunt_reason", "")).strip(),
        }
    except Exception as e:
        print(f"[Vision] JSON-Parse-Fehler: {e}. Rohtext: {text[:100]}")
        return {
            "is_model_car": True,
            "brand": "Hot Wheels",
            "model_name": "Modellauto",
            "color": "Nicht erkannt",
            "series": "",
            "car_number": "",
            "details": text[:150],
            "hunt_status": "none",
            "hunt_reason": ""
        }


def analyze_car_image(image_bytes: bytes, mime_type: str = "image/jpeg") -> dict:
    """
    Analysiert ein Foto eines Modellautos synchron per Gemini Vision.
    Erkennt Modell, Farbe, Serie und insbesondere TREASURE HUNTS (TH) & SUPER TREASURE HUNTS ($TH).
    """
    client = _get_genai_client()
    contents, config = _build_vision_request(image_bytes)
    last_error = None
    response = None

    for model_name in MODELS_TO_TRY:
        t0 = time.time()
        try:
            response = client.models.generate_content(
                model=model_name,
                contents=contents,
                config=config
            )
            if response and response.text:
                print(f"[Vision] Erfolgreich mit {model_name} in {time.time()-t0:.2f}s analysiert.")
                break
        except (ServerError, ClientError) as e:
            last_error = e
            err_str = str(e).lower()
            if "429" in err_str or "resource_exhausted" in err_str or "quota" in err_str:
                print(f"[Vision] {model_name}: 429/Limit erreicht. Wechsle zum nächsten Modell...")
            else:
                print(f"[Vision] {model_name} nach {time.time()-t0:.2f}s fehlgeschlagen ({e}). Probiere nächstes...")
        except Exception as e:
            last_error = e
            print(f"[Vision] Fehler bei {model_name} nach {time.time()-t0:.2f}s: {e}")

    if not response or not response.text:
        _raise_for_failed_vision(last_error)

    return _parse_car_response(response.text or "")


async def analyze_car_image_async(image_bytes: bytes, mime_type: str = "image/jpeg") -> dict:
    """
    Analysiert ein Foto eines Modellautos asynchron über `client.aio`.
    Bricht bei `asyncio.wait_for`-Timeouts sauber ab, ohne Hintergrund-Threads weiterlaufen zu lassen.
    """
    client = _get_genai_client()
    contents, config = _build_vision_request(image_bytes)
    last_error = None
    response = None

    for model_name in MODELS_TO_TRY:
        t0 = time.time()
        try:
            response = await client.aio.models.generate_content(
                model=model_name,
                contents=contents,
                config=config
            )
            if response and response.text:
                print(f"[Vision Async] Erfolgreich mit {model_name} in {time.time()-t0:.2f}s analysiert.")
                break
        except (ServerError, ClientError) as e:
            last_error = e
            err_str = str(e).lower()
            if "429" in err_str or "resource_exhausted" in err_str or "quota" in err_str:
                print(f"[Vision Async] {model_name}: 429/Limit erreicht. Wechsle zum nächsten Modell...")
            else:
                print(f"[Vision Async] {model_name} nach {time.time()-t0:.2f}s fehlgeschlagen ({e}). Probiere nächstes...")
        except Exception as e:
            last_error = e
            print(f"[Vision Async] Fehler bei {model_name} nach {time.time()-t0:.2f}s: {e}")

    if not response or not response.text:
        _raise_for_failed_vision(last_error)

    return _parse_car_response(response.text or "")

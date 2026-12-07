"""Zentrale Konfiguration fuer den Kanal und die Pipeline."""
import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()

ROOT = Path(__file__).parent
OUTPUT_DIR = ROOT / "output"
ASSETS_DIR = ROOT / "assets"
STOCK_CACHE_DIR = ASSETS_DIR / "stock_cache"
STATE_FILE = ROOT / "state.json"

for d in (OUTPUT_DIR, ASSETS_DIR, STOCK_CACHE_DIR):
    d.mkdir(parents=True, exist_ok=True)

# --- Nische / Kanal-Persona -------------------------------------------------
NICHE_DESCRIPTION = (
    "Ein Psychologie- und Alltags-Fakten-Kanal. Kurze, ueberraschende, "
    "wissenschaftlich fundierte Fakten ueber menschliches Verhalten, das Gehirn, "
    "Gewohnheiten und Beziehungen. Ton: neugierig, klar, leicht dramatisch am Hook, "
    "niemals reisserisch oder falsch. Keine medizinischen Ratschlaege, keine Diagnosen."
)
CHANNEL_LANGUAGE = "de"  # Sprache der Skripte ("de" oder "en")
NICHE_LABEL = "Psychologie"  # Kurzes Label fuer generierte Titel/Hashtags (z.B. "Finanz", "Psychologie")

# --- API / Modelle -----------------------------------------------------------
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY")
ANTHROPIC_MODEL = os.getenv("ANTHROPIC_MODEL", "claude-sonnet-5")

EDGE_TTS_VOICE = os.getenv("EDGE_TTS_VOICE", "de-DE-KillianNeural")  # kostenlos, kein API-Key
# "piper" = kostenlose Offline-Stimme (Cloud-Lauf), "edge" = Microsofts Edge-TTS (PC)
TTS_ENGINE = os.getenv("TTS_ENGINE", "edge")

PEXELS_API_KEY = os.getenv("PEXELS_API_KEY")

# --- Video-Einstellungen ------------------------------------------------------
SHORT_RESOLUTION = (1080, 1920)   # 9:16
LONGFORM_RESOLUTION = (1920, 1080)  # 16:9
FPS = 30

CAPTION_FONT = "Arial"
# drawtext braucht eine Datei; unter Windows Doppelpunkt fuer die ffmpeg-Filtersyntax escapen.
# Auf Linux (GitHub Actions) liefert das Paket fonts-liberation eine Arial-Entsprechung.
DRAWTEXT_FONT_FILE = (
    "C\\:/Windows/Fonts/arialbd.ttf" if os.name == "nt"
    else "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"
)
CAPTION_FONT_SIZE_SHORT = 90
CAPTION_FONT_SIZE_LONG = 54
WORDS_PER_CAPTION_CHUNK = 3

# Marken-Intro (nur Longform, nicht bei Shorts - schadet dort der Retention)
INTRO_CHANNEL_NAME = "Psychologie und Alltags Fakten"
INTRO_COLORS = ("0a0a2a", "2d1b4e")  # dunkles Navy -> tiefes Violett

# Einheitliche Thumbnails (Farbverlauf + Kernaussage)
THUMBNAIL_COLORS = ("0a0a2a", "2d1b4e")
THUMBNAIL_ACCENT_COLOR = "#b98cff"
THUMBNAIL_EMOJI = "🧠"

# Buch zum Kanal (Robin 20.10.2026), steht in jeder Beschreibung. Seit 21.10.2026 als Amazon-Partnerlink
# (PartnerNet-ID robinknapp-21) mit dem vorgeschriebenen Partner-Hinweis.
# Seit 23.11.2026 eigene Tracking-IDs je Kanal, damit im PartnerNet sichtbar ist, welcher Kanal verkauft.
AMAZON_TAG = "psychoalltagyt-21"            # YouTube Psychologie & Alltagsfakten
AMAZON_TAG_PFLEGE_YT = "pflegemitplanyt-21"  # YouTube Pflege mit Plan
AMAZON_TAG_GGCLIPS = "ggclipsyt-21"          # YouTube GG-Clips (eigene Gaming-Videos)
import datetime as _dt
_XMAS = _dt.date.today().month == 11 and _dt.date.today().day >= 15 or _dt.date.today().month == 12 and _dt.date.today().day <= 24
BOOK_LINE = (
    ("🎁 Geschenkidee zu Weihnachten – " if _XMAS else "")
    + "Das Buch zum Kanal: Alltagspsychologie – 30 Aha-Momente zum Mitmachen: "
    f"https://www.amazon.de/dp/B0HNFH6PC4?tag={AMAZON_TAG}\n"
    "(Werbung: Als Amazon-Partner verdiene ich an qualifizierten Verkäufen.)"
)

# Anzahl Shorts pro Tag. Robin 23.10.2026: zurueck auf 5 - der Test mit 10/Tag (14.-22.10.) brachte
# nicht mehr Aufrufe; lieber weniger, dafuer staerkere Shorts.
# Robin 03.11.2026: auf 3 - Median-Aufrufe je Short fielen von 70 (KW41) auf ~20, Abos stehen seit
# 4 Wochen bei 1.120. Weniger, dafuer nur die Themen, die getragen haben.
SHORTS_PER_RUN = 3

# Longform-Kompilation: bekommt EIGENE, andere Fakten als die Shorts (kein
# Wiederverwerten). Start-Anzahl an Fakten, danach werden bei Bedarf weitere
# nachgeneriert, bis LONGFORM_MIN_DURATION_SECONDS erreicht ist (wichtig fuer
# die YouTube-Monetarisierung: Mid-Roll-Werbung braucht Videos ab 8 Minuten).
LONGFORM_FACTS_START = 10
LONGFORM_MIN_DURATION_SECONDS = 600  # 10 Minuten
LONGFORM_MAX_FACTS = 30  # Sicherheitsgrenze gegen Endlos-Nachgenerieren

# YouTube-Upload
YOUTUBE_CATEGORY_ID = "27"  # Education
YOUTUBE_DEFAULT_PRIVACY = os.getenv("YOUTUBE_DEFAULT_PRIVACY", "public")  # "private" | "unlisted" | "public"
YOUTUBE_CLIENT_SECRET_FILE = ROOT / "client_secret.json"
YOUTUBE_TOKEN_FILE = ROOT / "token.json"

# Ueber den Tag verteilte Veroeffentlichungszeiten (lokale Zeit), eine pro
# Manifest-Eintrag in Reihenfolge (Short 1, Short 2, ..., zuletzt die
# Longform-Kompilation). Muss SHORTS_PER_RUN + 1 Eintraege haben.
# Liegt eine Zeit in der Vergangenheit (z.B. Taskplaner lief spaeter als
# gedacht), wird das jeweilige Video stattdessen sofort veroeffentlicht.
PUBLISH_TIMEZONE = "Europe/Berlin"
# Der Lauf startet um ~07:15 (oft verspaetet), daher erst ab 11:00.
PUBLISH_TIMES = ["12:00", "17:00", "19:30", "20:00"]

# Untertitel-Upload kostet 400 Kontingent-Einheiten pro Video. Bei Shorts sind die
# Untertitel ohnehin eingebrannt, daher dort weglassen - sonst reicht das Tageskontingent
# (10.000, geteilt mit dem Finanz-Kanal im selben Google-Projekt) nicht fuer 10 Shorts.
UPLOAD_CAPTIONS_FOR_SHORTS = False

# Entspannungs-/Einschlafvideo: kommt an diesen Tagen ZUSAETZLICH zum taeglichen langen Video
# (Robin 20.10.2026: mind. 1-2 Std, beruhigende Musik mit Melodie + sanfte Stimme)
# Robin 03.11.2026: nur noch sonntags (4-Wochen-Test bis 30.11.) - taeglich brachten sie 0-9 Aufrufe
# Robin 04.12.2026 (Kanal-Umbau): Hypnose-Videos gestoppt - der Sonntags-Test bis 30.11. brachte 3-15 Aufrufe und
# vermischt den Psychologie-Kanal mit Einschlafinhalten. [6] = wieder sonntags.
HYPNOSIS_WEEKDAYS = []
HYPNOSIS_TOTAL_SECONDS = 2 * 60 * 60   # Videolaenge; nach der Stimme laeuft die Musik weiter
# Robin 30.11.2026: nur am Anfang 15-20 Min. sprechen (inkl. Pausen), danach nur noch Musik (vorher 3600 Wörter = 35-45 Min.)
HYPNOSIS_SCRIPT_WORDS = 1250
HYPNOSIS_VOICE_MIN_SECONDS, HYPNOSIS_VOICE_MAX_SECONDS = 15 * 60, 20 * 60
HYPNOSIS_PUBLISH_TIME = "20:30"    # abends, wenn die Leute schlafen gehen

# Langes Video (Robin 23.10.2026): "regen" = 3 Std Regengeraeusche + Musik statt Themen-Langvideo
# ("themen" schaltet zurueck auf run_longform, "aus" = kein taegliches langes Video).
# Robin 03.11.2026: "aus" - Regenvideos kamen seit 23.10. auf 0-17 Aufrufe.
# Robin 06.11.2026: wieder taeglich ein ~10-Min-Themenvideo ("themen"), ausser an den Hypnose-Tagen
# (dort kommt das Stunden-Video). Bestes Langvideo bisher: Themenvideo "erster Eindruck" (~90 Aufrufe).
LONGFORM_MODE = "themen"
# Robin 25.11.2026: Themen-Langvideos nur noch Mi + Sa (taeglich brachten sie im Schnitt 10 Aufrufe, 32 Stueck in 30 Tagen).
# Sonntags bleibt das Hypnose-Video. None = jeden Tag.
# Robin 07.12.2026: Langvideos ganz pausiert - die Samstagsvideos kamen auf 15-20 Aufrufe, Shorts auf 155 (Median).
# [5] = wieder samstags. Leere Liste = kein Themen-Langvideo.
LONGFORM_WEEKDAYS = []
# Shorts-Hintergrund: animierte KI-Szenenbilder (video/ai_scenes.py) statt Pexels-Stockvideos. False = wieder Pexels.
SHORTS_AI_SCENES = True
# Optik-Test ab 01.12.2026 (Robin 30.11.: "setz alles um"): animiert und Stockvideo im Wechsel, gleiche Skriptlaenge.
# Vorher/nachher bei gleichem Alter (Median Tag 2): 77 (09.-25.11., Stock) gegen 34 (ab 26.11., animiert + kuerzer) -
# beides war gleichzeitig geaendert, darum jetzt sauber getrennt. False = alle Shorts nach SHORTS_AI_SCENES.
# Die tatsaechlich benutzte Optik steht als erster YouTube-Tag im Video (OPTIK_TAGS) und in fact_history.json.
# Robin 30.11.2026: ab 01.12. alle neuen Shorts im Look "Papierwelt" (video/looks.py); der Optik-Test entfällt dadurch.
# None = zurück zu SHORTS_OPTIK_TEST / SHORTS_AI_SCENES. Fehlen die Bilder, kommt der Short als "stock" (Ersatz).
SHORTS_LOOK = "papierwelt"
SHORTS_OPTIK_TEST = False
# Lange Themen-Videos: "papierwelt" (video/looks_quer.py, Bilder mit Flux Schnell) oder None = bisheriger Stil mit Stockvideos
LONGFORM_LOOK = "papierwelt"      # Robin 30.11.2026 „Ja, für lange Videos einbauen“, Kapiteltest bestanden
OPTIK_TAGS = {"papierwelt": "papierkunst psychologie", "figurenkino": "figurenkino psychologie", "kopfkino": "kopfkino psychologie",
              "animiert": "animierte fakten", "stock": "fakten im video"}
LONGFORM_SKIP_ON_HYPNOSIS_DAYS = True
RAIN_TOTAL_SECONDS = 3 * 60 * 60
# Einmal pro Woche eine 8-Std-Version (Robin 23.10.2026): laeuft die ganze Nacht durch und bringt
# die meisten Wiedergabestunden fuer die Monetarisierung (4.000 Std.)
RAIN_LONG_WEEKDAYS = [5]  # Samstag
RAIN_LONG_SECONDS = 8 * 60 * 60
RAIN_PUBLISH_TIME = "21:30"
RAIN_PLAYLIST_NAME = "Regen & Schlafmusik"
HYPNOSIS_VOICE = os.getenv("HYPNOSIS_VOICE", "de-DE-KatjaNeural")
HYPNOSIS_RATE = "-25%"
HYPNOSIS_PITCH = "-6Hz"
HYPNOSIS_PLAYLIST_NAME = "Hypnose & Einschlafen"

# Hinweis in jeder Beschreibung. Bis 23.10.2026 stand hier der Finanz-Kanal (pausiert, kaum Aufrufe);
# jetzt verweisen wir auf die eigenen Einschlafvideos, die die meiste Wiedergabezeit bringen.
# Robin 04.12.2026 (Kanal-Umbau): statt auf die Einschlafvideos verweisen wir auf die ausfuehrlichen Samstagsvideos.
# Robin 07.12.2026: Langvideos pausiert - Hinweis zeigt jetzt auf alle Shorts des Kanals.
SLEEP_LINK_TEXT = "Jeden Tag neue Psychologie-Fakten"
SLEEP_LINK_URL = "https://www.youtube.com/@psychologieundalltagsfakten/shorts"

# Playlist-Namen, in die neue Videos automatisch einsortiert werden
SHORTS_PLAYLIST_NAME = "Shorts"
LONGFORM_PLAYLIST_NAME = "Videos"

# Lokale Lauf-Ordner (output/<Datum>/) werden nach so vielen Tagen geloescht -
# aber nur, wenn zu diesem Zeitpunkt alle Videos darin bereits hochgeladen sind
OUTPUT_RETENTION_DAYS = 14

# --- Abo-Aufruf-Test (Robin 02.11.2026) ----------------------------------------
# Jeder zweite Short bekommt einen kurzen Abo-Satz am Ende des gesprochenen Textes.
# fact_history.json merkt sich je Titel "abo_aufruf", damit Kai beide Gruppen vergleichen kann.
SUBSCRIBE_TEST = True
SUBSCRIBE_LINES = [
    "Folg mir für mehr Körpersprache, die du ab morgen überall siehst.",
    "Abonnier für mehr solcher Signale, die dir sonst entgehen.",
    "Mehr davon jeden Tag, wenn du den Kanal abonnierst.",
]


# Kosten-Protokoll: jeder Claude-Aufruf landet in Supabase api_usage (siehe usage_log.py)
try:
    import usage_log as _usage_log
    _usage_log.install()
except Exception:  # noqa: BLE001
    pass

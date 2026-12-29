"""Kanal „GG Setup" (@GGSetupDE, seit 07.12.2026): Gaming-Setup-Kaufberatung als YouTube-Shorts.

Robin 07.12.2026: „ja bau um, GG Setup und direkt einen Link mit Affiliate-Liste“.
Je Short: 2-3 Produkte EINER Kategorie und Preisklasse aus ggsetup/produkte.json (= die Zubehör-Liste
https://rbnknpp.github.io/ggsetup/) -> Claude recherchiert echte Daten (Herstellerseiten, Testmagazine) per Websuche
-> Skript im Format von pflege/tiktok_news (Karten, Tabellen, Zahlen) -> Render mit derselben Engine in Lila
-> YouTube-Short mit Link zur Liste und Anzeige-Hinweis.

YouTube-Regel „inauthentic content“ (13.07.2026, gilt für den ganzen Kanal): jedes Video braucht eigene, belegte Daten
und ein Fazit, keine Schablonen-Massenware. Darum: echte Recherche je Video, Quellen in der Beschreibung, wenige Videos am Tag.
Produktbilder sind KI-Symbolbilder (ohne Logos) und werden im Video so benannt.

Aufruf:  python -m ggsetup.make [--count 1] [--test] [--script datei.json]
Upload nur mit token.json (Secret YOUTUBE_TOKEN_GGSETUP). GGSETUP_REVIEW=1 (Standard): als „privat“ hochladen,
Robin prüft und schaltet frei. GGSETUP_REVIEW=0 (seit 09.12.2026 im Workflow): geplant öffentlich zu den Slots.
"""
import argparse
import datetime as dt
import json
import os
import random
import re
import sys
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import config  # noqa: E402
import pflege.tiktok_news as _pt  # noqa: E402
from pflege.tiktok_news import TZ, W, H, font, wrap  # noqa: E402

# eigene, natürliche Stimme (tts/stimme.py, Profil "ggsetup"); edge-tts nur als Rückfall
_tts_alt = _pt.tts
_pt.tts = lambda text, mp3, profil="ggsetup": _tts_alt(text, mp3, profil)

HERE = Path(__file__).resolve().parent
STATE = HERE / "state.json"
PRODUKTE = HERE / "produkte.json"
OUT = ROOT / "output" / "ggsetup"
LISTE_URL = "https://rbnknpp.github.io/ggsetup/"
TAG = config.AMAZON_TAG_GGCLIPS
MODEL = os.getenv("GGSETUP_MODEL", "claude-sonnet-5-5")
SLOTS = ["17:00", "12:00", "19:30"]
OHNE = {"Gutschein- & Geschenk-Tipps"}          # Geschenk-Format endet nach Weihnachten
PREIS = {"€": "günstig", "€€": "Mittelklasse", "€€€": "High-End", "mix": "verschiedene Preisklassen (günstig bis High-End)"}

# --- Look: dieselbe Engine wie die Pflege-Shorts, aber in den GG-Setup-Farben (Lila wie Liste und Banner)
_pt.BG_TOP, _pt.BG_BOT = (34, 22, 56), (12, 9, 22)
_pt.GREEN, _pt.GREEN_T = (124, 58, 237), (221, 214, 254)
_pt.STYLE = ("professional studio product photo, generic unbranded design, sleek modern gaming hardware, "
             "isolated on plain flat dark charcoal background, soft purple rim light, sharp focus, "
             "no text, no letters, no logos, no brand names, centered composition")
_pt.RATE = os.getenv("GGSETUP_RATE", "+8%")
INK, LILA, LILA_D, HELL = (245, 243, 255), (167, 139, 250), (91, 33, 182), (190, 180, 220)


def cover_image(data, bg, img):
    """Vorschaubild (erste 0,1 s): Produktbild oben, Lila-Balken, Kategorie, Schlagzeile, Marke."""
    fr = bg.copy()
    if img is not None:
        s = min(940 / img.width, 800 / img.height)
        ii = img.resize((int(img.width * s), int(img.height * s)), Image.LANCZOS)
        fr.alpha_composite(ii, (int((W - ii.width) / 2), int(665 - ii.height / 2)))
    d = ImageDraw.Draw(fr)
    d.rectangle((0, 1090, W, 1106), fill=_pt.GREEN)
    d.text((80, 1150), (data.get("kategorie") or "SETUP-CHECK").upper(), font=font(38, "ExtraBold"), fill=LILA)
    el0 = ((data.get("szenen") or [{}])[0].get("element") or {})
    head = (el0.get("text") if el0.get("typ") == "hook" else None) or data.get("thema", "")
    head = head.replace("[[", "").replace("]]", "").strip()
    size = 116
    while True:
        f = font(size, "ExtraBold")
        lines = wrap(d, head, f, W - 160)
        if len(lines) <= 2 or size <= 86:
            break
        size -= 6
    y = 1212
    for ln in lines[:3]:
        d.text((80, y), ln, font=f, fill=INK)
        y += int(size * 1.1)
    d.text((80, 1610), "GG SETUP", font=font(34, "ExtraBold"), fill=LILA)
    return fr


_pt.cover_image = cover_image


# ---------------------------------------------------------------- Thema wählen
# Produktart aus dem Namen (wie bei den Symbolbildern der Liste). Nur gleiche Produktarten werden verglichen
# (Testlauf 07.12.: Powerline, SSD und Router in einem Video ergab keinen Sinn).
STICH = [
    (r"ryzen|core (ultra|i\d)", "desktop CPU processor chip"), (r"tomahawk|b650|b550|board|aorus", "ATX motherboard"),
    (r"ddr|vengeance|fury|trident", "pair of RGB DDR5 RAM memory sticks"), (r"990 pro|sn850|crucial p3|nv3|ssd|sn850p", "M.2 NVMe SSD"),
    (r"netzteil|power|rm850|pure power", "modular PC power supply unit"), (r"o11|north|h5|500dx|air 903|4000d", "glass PC case with RGB fans"),
    (r"peerless|dark rock|nh-d15", "tower CPU air cooler"), (r"liquid freezer|aio", "360mm AIO liquid cooler"),
    (r"p12|lüfter", "set of PC case fans"), (r"mx-6|paste", "tube of thermal paste"),
    (r"wave:3|quadcast|nt-usb|mv7|ampligame", "USB streaming microphone"), (r"stream deck", "stream deck macro keypad with LCD keys"),
    (r"facecam|c920|webcam", "webcam on top of a monitor"), (r"key light|ringlicht", "LED streaming light"),
    (r"hd60|capture", "capture card"), (r"arm|psa1", "microphone boom arm with mic"),
    (r"dualsense edge|dualsense wireless|controller|cyclone|8bitdo", "wireless game controller"), (r"ladestation", "controller charging station"),
    (r"portal", "handheld remote play device"), (r"vr2|quest", "VR headset"), (r"t300|g29|lenkrad", "racing wheel with pedals"),
    (r"titan|hero|formula|tc100|stuhl|bürostuhl", "ergonomic gaming chair"), (r"flexispot|tisch", "standing desk gaming setup"),
    (r"fußstütze", "ergonomic foot rest"), (r"g640|qck|hayate|gigantus", "large desk mouse pad"),
    (r"monitorarm|ergotron", "monitor arm on a desk"), (r"halterung", "headset stand"), (r"kabelkanal", "under-desk cable tray"),
    (r"led strip|govee", "RGB LED strip behind a desk"), (r"hue play", "light bar behind monitor"), (r"nanoleaf", "hexagon wall light panels"),
    (r"screenbar", "monitor light bar"), (r"handgelenk", "keyboard wrist rest"),
    (r"router|archer", "wifi router"), (r"repeater", "wifi repeater plug"), (r"powerline", "powerline adapters"), (r"netzwerkkabel", "ethernet cable"),
    (r"wlan adapter", "USB wifi adapter"), (r"t7|game drive", "portable external SSD"), (r"microsd", "microSD card"), (r"hub", "USB-C hub"),
    (r"guthaben|game pass", "gift card for games"), (r"tasse", "gamer coffee mug"), (r"wand", "controller wall mount"),
    (r"adventskalender", "gaming advent calendar box"), (r"lego", "toy brick set box"),
]



def art(kat, name):
    for rx, a in STICH:
        if re.search(rx, name.lower()):
            return a
    return kat
def load(p, default):
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else default


SAISON_KAT = "Setup-Upgrades"


def saison(heute=None):
    """Robin 21.12.2026: nach Weihnachten Anlass-Format wie die erfolgreichen Geschenk-Shorts (bis 1.224 Aufrufe).
    25.12.–15.01.: Weihnachtsgeld/Gutschein-Upgrades, danach feste Reihe „günstige Setup-Upgrades“. Jedes 2. Video."""
    h = heute or dt.datetime.now(TZ).date()
    if (h.month == 12 and h.day >= 25) or (h.month == 1 and h.day <= 15):
        return ("Weihnachtsgeld oder Gutschein übrig? Thema: Diese Setup-Upgrades lohnen sich jetzt. "
                "Hook mit Weihnachtsgeld/Gutschein, z. B. „Weihnachtsgeld übrig? Diese 3 Upgrades lohnen sich“.")
    if h >= dt.date(2027, 1, 16):
        return ("Reihe „Günstige Setup-Upgrades“: kleine Käufe mit spürbarem Effekt fürs Setup. "
                "Hook z. B. „3 Setup-Upgrades, die du sofort merkst“.")
    return None


def saison_waehlen(st):
    """Upgrade-Video: 3 Produkte aus VERSCHIEDENEN Kategorien in derselben Preisklasse (günstig/Mittelklasse im Wechsel)."""
    kats = [k for k in load(PRODUKTE, []) if k["kategorie"] not in OHNE]
    zuletzt = [x.get("budget") for x in st["videos"] if x.get("kategorie") == SAISON_KAT]
    b = "€€" if zuletzt and zuletzt[-1] == "€" else "€"
    benutzt = {n for x in st["videos"][-40:] for n in x.get("produkte", [])}
    random.shuffle(kats)
    ps = []
    for k in kats:
        c = sorted([p for p in k["produkte"] if p["budget"] == b], key=lambda p: (p["name"] in benutzt, random.random()))
        if c:
            ps.append(dict(c[0], kategorie=k["kategorie"]))
        if len(ps) == 4:   # 4 recherchieren, mind. 2-3 bleiben
            break
    return SAISON_KAT, b, ps


def thema_waehlen(st):
    """Nächste Kombination Kategorie + Preisklasse, die am längsten nicht dran war (mind. 2 Produkte)."""
    # Robin 29.12.2026: Upgrade-Sammlungen liefen schwach („Gutschein übrig? 4 Setup-Upgrades“: 0 Aufrufe), direkte
    # Vergleiche gut („Ultrawide vs. WQHD“: 148). Deshalb nur noch jedes 3. Video im Saison-Format.
    if saison() and all(x.get("kategorie") != SAISON_KAT for x in st["videos"][-2:]):
        return saison_waehlen(st)
    kats = [k for k in load(PRODUKTE, []) if k["kategorie"] not in OHNE]
    kombis = []
    for k in kats:
        gruppen = {}
        for p in k["produkte"]:
            gruppen.setdefault(art(k["kategorie"], p["name"]), []).append(p)
        for a, ps_art in gruppen.items():
            for b in ("€", "€€", "€€€"):
                ps = [p for p in ps_art if p["budget"] == b]
                if len(ps) >= 2:
                    kombis.append((k["kategorie"], b, ps))
            if len(ps_art) >= 2 and all(sum(p["budget"] == b for p in ps_art) < 2 for b in ("€", "€€", "€€€")):
                kombis.append((k["kategorie"], "mix", ps_art))   # gleiche Art, verschiedene Preisklassen
    zuletzt = {(x["kategorie"], x["budget"]): i for i, x in enumerate(st["videos"])}
    random.shuffle(kombis)
    kombis.sort(key=lambda x: zuletzt.get((x[0], x[1]), -1))
    kat, b, ps = kombis[0]
    benutzt = {n for x in st["videos"][-30:] for n in x.get("produkte", [])}
    ps = sorted(ps, key=lambda p: (p["name"] in benutzt, random.random()))[:3]
    return kat, b, ps


# ---------------------------------------------------------------- Skript (Claude + Websuche)
SYSTEM = """Du schreibst Skripte für YouTube-Shorts des deutschen Kanals „GG Setup" (ehrliche Kaufberatung für Gaming-Setups).
Stil: locker, schnell, direkt („du"), wie ein Kumpel, der sich auskennt. Kein Hype, kein Clickbait, klare Empfehlung am Ende.
WICHTIG: Nur echte, belegte Daten aus deiner Websuche (Herstellerseiten, seriöse Testmagazine wie PC Games Hardware, ComputerBase,
Rtings, heise/c't, GameStar, Tom's Hardware). Keine erfundenen Werte. Preise nur, wenn du sie belegen kannst, dann als
„UVP" bzw. „ab ca." mit Monat und Jahr – sonst keine Preise nennen. Nichts über Rabatte oder „nur heute".
Antworte am Ende ausschließlich mit einem JSON-Objekt (ohne Markdown)."""

FORMAT = """JSON-Format:
{
 "thema": "kurzer Videotitel, max. 60 Zeichen, konkret. Bei 2 Produkten am liebsten als direktes Duell „A vs. B: …?“ mit beiden Namen (z. B. „Ultrawide vs. WQHD: Odyssey G5 oder Gigabyte M27Q?“), sonst z. B. „3 Gaming-Mäuse unter 60 € im Vergleich“",
 "kategorie": "%s",
 "produkte": ["genaue Produktnamen wie vorgegeben"],
 "fazit": "1 Satz: wer soll was kaufen",
 "quellen": [{"name": "z. B. Rtings", "url": "https://..."}],
 "caption": "1-2 Sätze für die Beschreibung mit Hauptsuchwort, eine Frage an die Zuschauer. Ohne Hashtags.",
 "hashtags": ["#gaming", "... 4 weitere passende"],
 "tags": ["8-12 Suchbegriffe"],
 "szenen": [ {"say": "Ein gesprochener Satz (max. 14 Wörter).", "bild": "...", "element": {...}} ]
}
Regeln für "szenen" (12-16 Stück, zusammen 110-135 Wörter, höchstens 55 Sekunden – Pflicht):
- Szene 1 = Hook (konkrete, überraschende Aussage), element {"typ":"hook","text":"Schlagzeile, max. 8 Wörter"}.
- Szene 2 sagt kurz, was kommt.
- Je Produkt 2-3 Szenen mit den wichtigsten belegten Daten (Gewicht, Sensor/DPI, Akku, Hz, Anschluss, Maße …) und einer ehrlichen Schwäche.
- "bild": englische Beschreibung EINES Produkts als generisches Produktfoto OHNE Marke (z. B. "lightweight white wireless gaming mouse with honeycomb shell"), "gleich" = Bild der vorigen Szene behalten, "keins" bei Tabellen/Listen/Zahlen. Höchstens 4 verschiedene Bilder. Nie Markennamen im Bild-Text.
- Alle Produkte sind dieselbe Produktart – vergleiche sie direkt miteinander.
- "element" (Text deutsch, kurz; in der Tabelle: 1. Spalte nur Kurzname max. 9 Zeichen wie „MSI“ oder „Viper V3“, 2. Spalte max. 14 Zeichen):
  {"typ":"keins"}
  {"typ":"chip","icon":"⚖️","label":"Gewicht","wert":"60 g"}   ("wert" max. 14 Zeichen, "label" max. 22)
  {"typ":"ueberschrift","text":"Platz 1: Razer Viper V3 Pro"}
  {"typ":"glow","icon":"🏆","titel":"PREIS-TIPP","unter":"Für die meisten reicht die hier."}
  {"typ":"tabelle","icon":"📊","titel":"Im Vergleich","zeilen":[["Maus A","60 g"],["Maus B","54 g"]]}
  {"typ":"liste","tag":"laut Rtings","titel":"Darauf kommt's an:","punkte":[{"icon":"✅","text":"Gewicht"}]}
  {"typ":"zahl","oben":"Akkulaufzeit laut Hersteller:","wert":"95 Std.","balken":0.8}
  {"typ":"frage","text":"Welche würdest [[du]] nehmen?"}
- PFLICHT: mind. 8 Szenen mit Element außer "keins", davon eine "tabelle" mit allen Produkten. Jede genannte Zahl als "chip", "zahl" oder in der Tabelle.
- Vorletzte Szene: Fazit (wer soll was kaufen) mit "glow".
- Letzte Szene: „Alle Modelle und Links findest du in der Zubehör-Liste, Link in der Beschreibung." + Frage, element frage.
- Zahlen im "say" so schreiben, wie man sie spricht (z. B. „sechzig Gramm")."""


def script(kat, budget, ps, avoid):
    import anthropic
    client = anthropic.Anthropic()
    heute = dt.datetime.now(TZ).strftime("%d.%m.%Y")
    # Recherche je Produkt in einer eigenen Anfrage (Testlauf 07.12.: eine Sammelanfrage lief ins Suchlimit,
    # danach fehlten 2 von 3 Produkten). Produkte ohne belegte Daten fliegen raus, es bleiben mind. 2.
    blaetter = []
    for p in ps:
        frage = (f"Heute ist der {heute}. Produkt: {p['name']} ({p['notiz']}), Kategorie {p.get('kategorie', kat)}.\n"
                 "Recherchiere 4-6 belegte technische Daten und eine echte Schwäche aus Tests, plus (nur wenn belegbar) "
                 "UVP oder aktuellen Preisbereich mit Monat. Gib ein kurzes Faktenblatt mit Quellen-URLs aus. Noch kein Skript. "
                 "Findest du keine belegten Daten, schreib nur: KEINE DATEN.")
        msgs, parts = [{"role": "user", "content": frage}], []
        for _ in range(4):
            resp = client.messages.create(model=MODEL, max_tokens=4000, system=SYSTEM.rsplit("\n", 1)[0],
                                          tools=[{"type": "web_search_20260209", "name": "web_search", "max_uses": 4}],
                                          messages=msgs)
            if resp.stop_reason == "refusal":
                break
            parts += [b.text for b in resp.content if b.type == "text"]
            if resp.stop_reason == "pause_turn":
                msgs = msgs + [{"role": "assistant", "content": resp.content}]
                continue
            break
        txt = "".join(parts).strip()
        if len(txt) > 250 and "KEINE DATEN" not in txt[:200] and "http" in txt:
            blaetter.append(f"## {p['name']}\n{txt}")
            print(f"  recherchiert: {p['name']}")
        else:
            print(f"  keine belegten Daten: {p['name']} – fliegt raus")
    if len(blaetter) < 2:
        raise RuntimeError("weniger als 2 Produkte mit belegten Daten")
    facts = "\n\n".join(blaetter)
    fmt = FORMAT % kat
    if kat == SAISON_KAT:
        fmt = fmt.replace("- Alle Produkte sind dieselbe Produktart – vergleiche sie direkt miteinander.",
                          f"- SONDERFORMAT: {saison()} Die Produkte sind VERSCHIEDENE Upgrades ({PREIS.get(budget, budget)}), "
                          "je Produkt: was es im Setup verbessert, für wen es sich lohnt. Tabelle = Produkt + größter Vorteil. "
                          "Keine erfundenen Preise, nichts über Rabatte.")
    last = ""
    for _ in range(2):
        resp = client.messages.create(model=MODEL, max_tokens=12000, system=SYSTEM, messages=[{
            "role": "user", "content": f"Faktenblatt (nur diese Fakten verwenden):\n{facts}\n\nDiese Titel gab es schon: {avoid or 'keine'}\n\n"
                                       f"{fmt}\n\nAntworte nur mit dem JSON-Objekt."}])
        last = "".join(b.text for b in resp.content if b.type == "text")
        i, j = last.find("{"), last.rfind("}")
        try:
            data = json.loads(last[i:j + 1])
            if data.get("szenen"):
                data["budget"], data["faktenblatt"] = budget, facts
                return data
        except Exception as e:  # noqa: BLE001
            print("  JSON-Fehler, neuer Versuch:", e)
    raise RuntimeError(f"kein gültiges JSON: {last[-300:]}")


# ---------------------------------------------------------------- Upload
def beschreibung(data):
    q = "\n".join(f"- {x.get('name', '')}: {x.get('url', '')}" for x in (data.get("quellen") or [])[:6])
    return "\n".join([
        data.get("caption", data.get("thema", "")).strip(), "",
        f"Fazit: {data.get('fazit', '').strip()}", "",
        f"🎮 Alle Produkte aus dem Video + 150 weitere Empfehlungen: {LISTE_URL}",
        "(Anzeige: Die Links in der Liste sind Amazon-Affiliate-Links. Als Amazon-Partner verdiene ich an qualifizierten Verkäufen – für dich ändert sich am Preis nichts.)",
        "", "Quellen der technischen Daten:", q, "",
        f"Stand: {dt.datetime.now(TZ):%m/%Y}. Preise ändern sich – aktuellen Preis bitte bei Amazon prüfen.",
        "Produktbilder im Video sind KI-Symbolbilder, nicht das echte Produkt. Stimme mit KI-Unterstützung erstellt.", "",
        " ".join((data.get("hashtags") or ["#gaming"])[:5]) + " #GGSetup #Shorts",
    ])


def youtube_short(path, data, slot):
    if not Path(ROOT / "token.json").exists() and not Path("token.json").exists():
        print("  kein YouTube-Token (token.json) – kein Upload")
        return None
    from upload.upload_video import upload as yt_upload
    title = re.sub(r"\s+", " ", data.get("thema", "Setup-Check")).strip()[:88] + " #Shorts"
    tags = list(dict.fromkeys((data.get("tags") or [])[:12] + ["GG Setup", "Gaming Setup", "Kaufberatung"]))
    if os.getenv("GGSETUP_REVIEW", "1") == "1":
        return yt_upload(str(path), title, beschreibung(data), tags, privacy_status="private")
    h, m = map(int, slot.split(":"))
    local = dt.datetime.combine(dt.datetime.now(TZ).date(), dt.time(h, m), TZ)
    when = None if local < dt.datetime.now(TZ) + dt.timedelta(minutes=20) else local.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return yt_upload(str(path), title, beschreibung(data), tags, publish_at=when, privacy_status=None if when else "public")


IG_UPLOAD = "https://kfiiaqjzzwwacthzrcut.supabase.co/functions/v1/ggsetup-upload"


def ig_caption(data):
    """Instagram: Links in der Caption sind nicht klickbar -> Hinweis auf den Link in der Bio."""
    tags = [t if t.startswith("#") else "#" + t for t in (data.get("hashtags") or ["#gaming"])[:8]]
    return "\n".join([
        data.get("caption", data.get("thema", "")).strip(), "",
        f"Fazit: {data.get('fazit', '').strip()}", "",
        "🎮 Alle Produkte aus dem Video + Links: Link in der Bio (rbnknpp.github.io/ggsetup)",
        "Anzeige: Die Links in der Liste sind Amazon-Affiliate-Links. Als Amazon-Partner verdiene ich an qualifizierten "
        "Verkäufen – für dich ändert sich am Preis nichts.",
        "Produktbilder sind KI-Symbolbilder, nicht das echte Produkt. Stimme mit KI-Unterstützung erstellt.", "",
        " ".join(dict.fromkeys(tags + ["#GGSetup", "#gamingsetup", "#reels"])),
    ])[:2100]


def instagram_einreihen(path, data, name):
    """Robin 08.12.2026: dieselben Videos auch als Instagram-Reel (Konto ggsetup, 12:00/18:00, social-publish)."""
    import requests
    tok = os.getenv("PFLEGE_UPLOAD_TOKEN", "").strip()
    if not tok:
        print("  kein PFLEGE_UPLOAD_TOKEN – kein Instagram-Reel")
        return None
    h = {"x-gaming-token": tok, "Content-Type": "application/json"}
    name = re.sub(r"[^\w\-]", "_", name)[:70] + ".mp4"
    r = requests.post(IG_UPLOAD, json={"action": "upload_url", "name": name}, headers=h, timeout=60).json()
    if "signed_url" not in r:
        raise RuntimeError(f"Instagram: kein Speicherplatz ({r.get('error')})")
    with open(path, "rb") as f:
        requests.put(r["signed_url"], data=f, headers={"Content-Type": "video/mp4", "x-upsert": "true"}, timeout=300).raise_for_status()
    e = requests.post(IG_UPLOAD, json={"action": "register", "path": r["path"], "caption": ig_caption(data),
                                       "title": data.get("thema", "")}, headers=h, timeout=60).json()
    if "id" not in e:
        raise RuntimeError(f"Instagram: nicht eingeplant ({e.get('error')})")
    return e


def instagram_nachholen(ordner):
    """Fertige Videos (Artefakt: <ordner>/**/video.mp4 + script.json) als Reels einreihen."""
    ok = 0
    for sj in sorted(Path(ordner).rglob("script.json")):
        mp4 = sj.parent / "video.mp4"
        if not mp4.exists():
            continue
        data = json.loads(sj.read_text(encoding="utf-8"))
        name = "nach_" + "_".join(sj.parent.relative_to(ordner).parts)
        try:
            print(f"{sj.parent}: {data.get('thema')} ->", instagram_einreihen(mp4, data, name))
            ok += 1
        except Exception as e:  # noqa: BLE001
            print(f"{sj.parent}: FEHLER", str(e)[:300])
    print(f"{ok} Reels eingereiht")
    if ok == 0:
        sys.exit(1)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--count", type=int, default=1)
    ap.add_argument("--test", action="store_true", help="nur rendern, nichts hochladen, Stand nicht ändern")
    ap.add_argument("--script", default="", help="fertiges Skript-JSON rendern (ohne Recherche)")
    ap.add_argument("--instagram", default="", help="Ordner mit fertigen Videos nur als Instagram-Reels einreihen")
    a = ap.parse_args()
    if a.instagram:
        return instagram_nachholen(a.instagram)
    import projekt
    if not a.test and not a.script and not projekt.aktiv("yt-ggclips"):
        print("Kanal-Schalter: GG Setup (yt-ggclips) ruht – nichts zu tun.")
        return
    st = load(STATE, {"videos": []})
    day = dt.datetime.now(TZ).date().isoformat()
    ok = 0
    for i in range(1 if a.script else a.count):
        try:
            if a.script:
                data = json.loads(Path(a.script).read_text(encoding="utf-8"))
            else:
                kat, b, ps = thema_waehlen(st)
                print(f"[{i}] {kat} {b}: {', '.join(p['name'] for p in ps)}")
                data = script(kat, b, ps, [x["thema"] for x in st["videos"][-30:]])
            print(f"  Thema: {data['thema']}")
            wd = OUT / day / str(i)
            wd.mkdir(parents=True, exist_ok=True)
            (wd / "script.json").write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
            path, secs = _pt.render(data, wd)
            print(f"  gerendert: {path} ({secs:.0f} s)")
            if not a.test and not a.script:
                vid = youtube_short(path, data, SLOTS[ok % len(SLOTS)])
                print("  YouTube-Short:", vid)
                try:
                    print("  Instagram-Reel:", instagram_einreihen(path, data, f"{day}_{i}_{os.getenv('GITHUB_RUN_ID', 'lokal')}"))
                except Exception as e:  # noqa: BLE001
                    print("  Instagram FEHLER:", str(e)[:300])
                st["videos"].append({"datum": day, "thema": data["thema"], "kategorie": data.get("kategorie"),
                                     "budget": data.get("budget"), "produkte": data.get("produkte", []), "video": vid})
                st["videos"] = st["videos"][-300:]
                STATE.write_text(json.dumps(st, ensure_ascii=False, indent=1), encoding="utf-8")
            ok += 1
        except Exception as e:  # noqa: BLE001
            print("  FEHLER:", str(e)[:400])
    if ok == 0:
        sys.exit(1)


if __name__ == "__main__":
    main()

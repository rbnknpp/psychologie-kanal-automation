"""Psychologie-Short im Mix-Look (Robin 21.12.2026, Variante 4): Papier-Animation (motion_kit) für Zahlen, Listen und
Erklärungen, KI-Papierbilder für Menschen und Gefühle. Ziel: Kanal kostet höchstens 5 € im Monat.

Bilder: Flux Schnell (sehr günstig, im Cloudflare-Gratiskontingent) und vor allem die BILD-BIBLIOTHEK:
jedes Bild wird gespeichert (GitHub-Actions-Cache, wie bei „Was wäre wenn“) und danach abwechselnd wiederverwendet.
Pro Lauf entstehen höchstens PSY_NEU_MAX neue Bilder; danach nur noch Bibliothek (am wenigsten benutztes, passendes Bild).
"""
import base64
import hashlib
import io
import json
import math
import os
import re
import time
from pathlib import Path

import requests
from PIL import Image, ImageDraw, ImageFilter

from video import looks as L
from video import motion_kit as M

LIB = Path(os.getenv("PSY_BILDLIB", str(Path.home() / ".cache" / "psychologie" / "bilder")))
NEU_MAX = int(os.getenv("PSY_NEU_MAX", "12"))          # neue Bilder pro Lauf (Gratiskontingent reicht für weit mehr)
AEHNLICH = float(os.getenv("PSY_AEHNLICH", "0.45"))     # ab dieser Ähnlichkeit wird ein vorhandenes Bild genommen
MODELL = "@cf/black-forest-labs/flux-1-schnell"
URL = "https://kfiiaqjzzwwacthzrcut.supabase.co/functions/v1/site-bilder"
STIL = L.LOOKS["papierwelt"]["stil"].replace("vertical composition, ", "square composition, ")
KARTE = 900                                              # Kantenlänge des Bildes auf dem Bildschirm
_STOP = set("a an the and or of in on at to with from into over under by for is are his her their its very no not "
            "paper cut out layered diorama person people woman man".split())
STATS = {"neu": 0, "bibliothek": 0}


def _woerter(p):
    return {w for w in re.findall(r"[a-z]{3,}", p.lower()) if w not in _STOP}


def _index():
    try:
        return json.loads((LIB / "index.json").read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return {}


def _speichere_index(idx):
    LIB.mkdir(parents=True, exist_ok=True)
    (LIB / "index.json").write_text(json.dumps(idx, ensure_ascii=False), encoding="utf-8")


def _aus_bibliothek(prompt, zwingend, schon):
    """Passendstes Bild; bei Gleichstand das am seltensten benutzte. zwingend=True: auch ohne gute Ähnlichkeit."""
    idx, ww = _index(), _woerter(prompt)
    kand = []
    for name, info in idx.items():
        if name in schon or not (LIB / name).exists():
            continue
        o = set(info.get("w", []))
        kand.append((len(ww & o) / max(1, len(ww | o)), -info.get("n", 0), name))
    if not kand:
        return None
    kand.sort(reverse=True)
    score, _, name = kand[0]
    if score < AEHNLICH and not zwingend:
        return None
    if zwingend and score < AEHNLICH:                     # nichts Passendes: einfach abwechseln (seltenstes zuerst)
        name = max(kand, key=lambda k: (k[1], k[0]))[2]
    idx[name]["n"] = idx[name].get("n", 0) + 1
    _speichere_index(idx)
    STATS["bibliothek"] += 1
    return name


def _neu(prompt):
    tok = os.environ.get("PFLEGE_UPLOAD_TOKEN", "").strip()
    if not tok:
        return None
    for n in range(3):
        try:
            r = requests.post(URL, json={"prompt": f"{prompt}, {STIL}"[:1900], "model": MODELL, "steps": 8},
                              headers={"x-pflege-token": tok}, timeout=120).json()
            if "b64" in r:
                im = Image.open(io.BytesIO(base64.b64decode(r["b64"]))).convert("RGB")
                name = hashlib.sha1(prompt.encode()).hexdigest()[:16] + ".jpg"
                LIB.mkdir(parents=True, exist_ok=True)
                im.save(LIB / name, quality=92)
                idx = _index()
                idx[name] = {"prompt": prompt[:400], "w": sorted(_woerter(prompt)), "n": 1}
                _speichere_index(idx)
                STATS["neu"] += 1
                return name
            print("  Mix-Bild-Fehler:", str(r)[:200])
        except Exception as e:  # noqa: BLE001
            print("  Mix-Bild-Fehler:", type(e).__name__)
        time.sleep(4 * (n + 1))
    return None


def bild_fuer(prompt, schon=()):
    """Dateiname aus der Bibliothek oder neu erzeugt (solange das Laufkontingent reicht)."""
    name = _aus_bibliothek(prompt, False, schon)
    if not name and STATS["neu"] < NEU_MAX:
        name = _neu(prompt)
    return name or _aus_bibliothek(prompt, True, schon)


def _karte(im):
    """Bild als Papierkarte mit cremefarbenem Rand und weichem Schatten."""
    rand = 22
    k = Image.new("RGBA", (KARTE + 2 * rand, KARTE + 2 * rand), (*M.CREME, 255))
    k.paste(im.resize((KARTE, KARTE), Image.LANCZOS), (rand, rand))
    sch = Image.new("RGBA", (k.width + 120, k.height + 120), (0, 0, 0, 0))
    ImageDraw.Draw(sch).rectangle((60, 78, 60 + k.width, 78 + k.height), fill=(0, 0, 0, 110))
    sch = sch.filter(ImageFilter.GaussianBlur(26))
    sch.alpha_composite(k, (60, 60))
    return sch


_karten = {}


def _sz_bild(fr, t, T, p):
    """Bildszene: Karte fährt sanft ein, leichter Zoom und Neigung (Ken Burns), wie ein Blatt auf der Bühne."""
    if p["bild"] not in _karten:
        _karten[p["bild"]] = (Image.open(LIB / p["bild"]).convert("RGB"))
    im = _karten[p["bild"]]
    z = 1.0 + 0.07 * min(1.0, t / max(T, .1))
    w = int(im.width / z)
    x0 = int((im.width - w) * (0.5 + 0.25 * math.sin(p["nr"])))
    y0 = int((im.height - w) * 0.4)
    karte = _karte(im.crop((x0, y0, x0 + w, y0 + w)))
    rein = M.weich(min(1.0, t / .45)) if hasattr(M, "weich") else min(1.0, t / .45)
    dreh = (-2.2 if p["nr"] % 2 else 2.0) * (1.0 - 0.4 * rein)
    karte = karte.rotate(dreh, resample=Image.BICUBIC, expand=True)
    cx, cy = M.W // 2, M.HOCH + M.MITTE - 180 + int((1 - rein) * 140)
    fr.alpha_composite(karte, (cx - karte.width // 2, cy - karte.height // 2))


def baue_short(prompts, script_worte, dauer, audio, titel, ordner):
    """None = kein Szenenplan (Aufrufer nimmt Ersatz)."""
    from video import motion_plan
    worte = [(w["start"], w["end"], w["text"]) for w in script_worte]
    szenen = motion_plan.plane(worte, dauer)
    if not szenen:
        return None
    prompts = [p for p in (prompts or []) if p]
    schon, j = set(), 0
    for p in szenen:
        if prompts and motion_plan.mensch(p):
            name = bild_fuer(prompts[j % len(prompts)], schon)
            j += 1
            if name:
                schon.add(name)
                p["typ_orig"], p["typ"], p["bild"] = p["typ"], "bild", name
    M.SZENEN["bild"] = _sz_bild
    print(f"  Mix: {sum(1 for p in szenen if p['typ'] == 'bild')} Bildszenen, {sum(1 for p in szenen if p['typ'] != 'bild')} Animationen;"
          f" Bilder neu {STATS['neu']}, aus Bibliothek {STATS['bibliothek']}")
    ordner = Path(ordner)
    video = M.rendere(szenen, worte, dauer, audio, titel, ordner / "short.mp4")
    T = (szenen[1]["start"] if len(szenen) > 1 else dauer)
    bild = M.szenenbild(szenen[0], T * .8, T, M.TITEL_TIEFER).convert("RGB")
    L.titelbild("papierwelt", bild, titel, ordner / "cover.jpg")
    return video, L.vorschau_quer("papierwelt", bild, titel, ordner / "thumbnail.jpg")

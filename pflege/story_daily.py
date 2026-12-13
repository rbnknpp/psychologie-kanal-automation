"""Tägliche Instagram-Story für „Pflege mit Plan“ (Robin 13.12.2026).

Eine Story pro Tag um 19:00 Berlin, am Dienstag und Samstag ein Azubi-Quiz aus zwei Storys
(19:00 Frage mit A/B/C, 19:15 Antwort mit Erklärung). Inhalte: pflege/story_bank.py.

Aufruf:
  python -m pflege.story_daily                 # Story/Storys für heute rendern und einplanen
  python -m pflege.story_daily --tage 7 --test # die nächsten 7 Tage nur rendern (output/pflege_story/)
Eingeplant wird über die Supabase-Funktion pflege-story-upload (Header x-gaming-token = PFLEGE_UPLOAD_TOKEN).
Ist hq_settings.pflege_story_auto nicht 'an', landen die Storys als 'pausiert' in social_posts (nichts geht raus).
"""
import argparse
import datetime as dt
import json
import os
import sys
from pathlib import Path
from zoneinfo import ZoneInfo

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from pflege.cover_brand import font, signet, WALD, WALD_D, SALBEI, CREME, APRIKOSE, TINTE, WEISS, GRAU  # noqa: E402
from pflege import story_bank as B  # noqa: E402

TZ = ZoneInfo("Europe/Berlin")
OUT = ROOT / "output" / "pflege_story"
DIALOG_STATE = ROOT / "pflege" / "dialog_state.json"
API = "https://kfiiaqjzzwwacthzrcut.supabase.co/functions/v1/pflege-story-upload"
W, H, X = 1080, 1920, 96
AZUBI = (31, 128, 110)
LINIE = (225, 218, 205)


# ---------------------------------------------------------------- Zeichnen
def wrap(d, text, f, maxw):
    zeilen, z = [], ""
    for w in text.split():
        t = (z + " " + w).strip()
        if d.textlength(t, font=f) > maxw and z:
            zeilen.append(z)
            z = w
        else:
            z = t
    zeilen.append(z)
    return zeilen


def text(d, x, y, t, size, fill, weight="ExtraBold", maxw=W - 2 * X, lh=1.22):
    f = font(size, weight)
    for z in wrap(d, t, f, maxw):
        d.text((x, y), z, font=f, fill=fill)
        y += int(size * lh)
    return y


def titel(d, y, t, size=96, fill=TINTE):
    # Größe so wählen, dass kein Wort über den Rand ragt
    while size > 60 and max(d.textlength(w, font=font(size)) for w in t.split()) > W - 2 * X:
        size -= 4
    return text(d, X, y, t, size, fill, lh=1.12)


def basis(serie, farbe, bg=CREME, anzeige=False):
    im = Image.new("RGBA", (W, H), bg)
    d = ImageDraw.Draw(im)
    f = font(34, "Bold")
    pw = d.textlength(serie, font=f) + 56
    d.rounded_rectangle((X, 210, X + pw, 278), 34, fill=WALD_D if farbe == bg else farbe)
    d.text((X + 28, 222), serie, font=f, fill=WEISS)
    if anzeige:
        a = "ANZEIGE"
        aw = d.textlength(a, font=f) + 48
        d.rounded_rectangle((W - X - aw, 210, W - X, 278), 34, outline=TINTE if bg == CREME else WEISS, width=3)
        d.text((W - X - aw + 24, 222), a, font=f, fill=TINTE if bg == CREME else WEISS)
    ink = TINTE if bg == CREME else WEISS
    signet(im, X, 1640, 64, col=WALD, bg=WEISS)
    d.text((X + 84, 1650), "pflege mit plan", font=font(38, "Bold"), fill=ink)
    d.text((X + 84, 1700), "pflege-mit-plan.com", font=font(30, "Medium"), fill=GRAU if bg == CREME else SALBEI)
    return im, d


def liste(d, y, items, farbe, size=54, ink=TINTE):
    for it in items:
        d.rounded_rectangle((X + 8, y + 20, X + 34, y + 46), 6, fill=farbe)
        y = text(d, X + 96, y, it, size, ink, "Bold", maxw=W - 2 * X - 96) + 28
    return y


def hinweis(d, y, t, farbe=SALBEI, ink=TINTE, size=38):
    f = font(size, "Medium")
    zeilen = wrap(d, t, f, W - 2 * X - 64)
    h = len(zeilen) * int(size * 1.33) + 56
    d.rounded_rectangle((X, y, W - X, y + h), 28, fill=farbe)
    yy = y + 28
    for z in zeilen:
        d.text((X + 32, yy), z, font=f, fill=ink)
        yy += int(size * 1.33)
    return y + h + 30


# ---------------------------------------------------------------- Story-Arten
def story_geld(e):
    im, d = basis("GELD & FRISTEN", APRIKOSE)
    y = titel(d, 440, e["titel"])
    d.rounded_rectangle((X - 24, y + 40, W - X + 24, y + 330), 36, fill=WEISS)
    f = font(150)
    while d.textlength(e["zahl"], font=f) > W - 2 * X - 20:
        f = font(f.size - 10)
    d.text((X + 10, y + 70), e["zahl"], font=f, fill=APRIKOSE)
    text(d, X + 10, y + 250, e["unter"], 42, TINTE, "Bold")
    y = liste(d, y + 400, e["punkte"], APRIKOSE, 50)
    hinweis(d, max(y + 30, 1380), f"{B.STAND} · Mehr: pflege-mit-plan.com", SALBEI, size=34)
    return [im]


def story_quiz(q):
    frage, antworten, richtig, warum = q
    bilder = []
    for loesung in (False, True):
        im, d = basis("AZUBI-QUIZ", AZUBI, bg=CREME)
        y = titel(d, 400, frage, 82)
        y += 50
        for i, a in enumerate(antworten):
            ok = loesung and i == richtig
            falsch = loesung and i != richtig
            bg = AZUBI if ok else WEISS
            d.rounded_rectangle((X, y, W - X, y + 150), 34, fill=bg, outline=None if ok else LINIE, width=4)
            d.ellipse((X + 30, y + 35, X + 110, y + 115), fill=WEISS if ok else (AZUBI if not falsch else LINIE))
            buch = "ABC"[i]
            fb = font(46)
            d.text((X + 70 - d.textlength(buch, font=fb) / 2, y + 47), buch, font=fb, fill=AZUBI if ok else WEISS)
            fa = font(48, "Bold")
            zeilen = wrap(d, a, fa, W - 2 * X - 230)
            ty = y + 75 - len(zeilen) * 30
            for z in zeilen:
                d.text((X + 140, ty), z, font=fa, fill=WEISS if ok else (GRAU if falsch else TINTE))
                ty += 60
            if ok:
                d.line([(W - X - 110, y + 78), (W - X - 82, y + 104), (W - X - 40, y + 50)], fill=WEISS, width=14, joint="curve")
            y += 180
        if loesung:
            hinweis(d, y + 30, warum, SALBEI, size=38)
        else:
            hinweis(d, y + 30, "Rate mit! Die Antwort kommt in der nächsten Story 👉".replace(" 👉", " →"), (253, 228, 211), size=40)
        bilder.append(im)
    return bilder


def story_mythos(m):
    satz, wahr, erkl = m
    im, d = basis("MYTHOS ODER FAKT?", WALD)
    y = titel(d, 440, satz, 84)
    farbe = WALD if wahr else (194, 69, 61)
    wort = "STIMMT" if wahr else "STIMMT NICHT"
    f = font(78)
    w = d.textlength(wort, font=f) + 90
    d.rounded_rectangle((X, y + 60, X + w, y + 190), 40, fill=farbe)
    d.text((X + 45, y + 82), wort, font=f, fill=WEISS)
    y = text(d, X, y + 260, erkl, 50, TINTE, "Medium", lh=1.35)
    hinweis(d, max(y + 60, 1380), "Keine Rechtsberatung. Mehr: pflege-mit-plan.com", SALBEI, size=34)
    return [im]


def story_tool(t):
    im, d = basis("TIPP DER WOCHE", WALD, bg=WALD, anzeige=t["anzeige"])
    signet(im, X, 420, 130, col=WALD, bg=WEISS)
    y = titel(d, 620, t["titel"], 100, WEISS)
    y = text(d, X, y + 30, t["text"], 52, SALBEI, "Medium", lh=1.35)
    d.rounded_rectangle((X, y + 70, W - X, y + 190), 60, fill=APRIKOSE)
    f = font(42)
    while d.textlength(t["link"], font=f) > W - 2 * X - 60:
        f = font(f.size - 2)
    d.text(((W - d.textlength(t["link"], font=f)) / 2, y + 108), t["link"], font=f, fill=WEISS)
    return [im]


def story_vorlage(v):
    name, kurz = v
    im, d = basis("VORLAGE DER WOCHE", WALD)
    # Dokument-Symbol
    cx, cy = W - X - 150, 560
    d.polygon([(cx - 110, cy - 150), (cx + 50, cy - 150), (cx + 110, cy - 90), (cx + 110, cy + 150), (cx - 110, cy + 150)],
              fill=WEISS, outline=LINIE)
    d.polygon([(cx + 50, cy - 150), (cx + 50, cy - 90), (cx + 110, cy - 90)], fill=SALBEI)
    for i, w in enumerate((150, 150, 100)):
        d.rounded_rectangle((cx - 70, cy - 60 + i * 60, cx - 70 + w, cy - 40 + i * 60), 10, fill=WALD)
    y = titel(d, 760, name, 92)
    y = text(d, X, y + 30, kurz, 52, TINTE, "Medium", lh=1.35)
    y = liste(d, y + 60, ["Kostenlos als PDF und Word", "Ohne Anmeldung"], WALD, 48)
    hinweis(d, max(y + 30, 1420), "pflege-mit-plan.com/vorlagen", SALBEI, size=40)
    return [im]


def story_rueckblick(tag):
    themen = []
    if DIALOG_STATE.exists():
        st = json.loads(DIALOG_STATE.read_text(encoding="utf-8"))
        seit = (tag - dt.timedelta(days=7)).isoformat()
        for t in st.get("themen", []):
            if t.get("datum", "") > seit and t.get("reihe") in ("angehoerige", "azubi"):
                themen.append(t["thema"].split(":")[0].strip())
    themen = list(dict.fromkeys(themen))[-5:]
    im, d = basis("DIESE WOCHE", WALD, bg=WALD)
    y = titel(d, 440, "Das gab es diese Woche", 100, WEISS)
    if themen:
        y = liste(d, y + 60, themen, APRIKOSE, 50, ink=WEISS)
        hinweis(d, max(y + 40, 1330), "Alle Videos im Profil – speichern, um später nachzuschauen!", WALD_D, WEISS, size=38)
    else:
        text(d, X, y + 60, "Neue Woche, neuer Plan: Jeden Tag ein Video zu Pflegegrad, Geld und Prüfungswissen.", 54, SALBEI, "Medium")
    return [im]


def plan_fuer(tag):
    """Liste der Story-Bilder für einen Tag + Titel."""
    kw = tag.isocalendar()[1] + 53 * (tag.isocalendar()[0] - 2026)
    art = B.WOCHENPLAN[tag.weekday()]
    if art == "geld":
        e = B.GELD[kw % len(B.GELD)]
        return art, e["titel"], story_geld(e)
    if art == "quiz":
        q = B.QUIZ[(kw * 2 + (0 if tag.weekday() == 1 else 1)) % len(B.QUIZ)]
        return art, q[0], story_quiz(q)
    if art == "mythos":
        m = B.MYTHOS[kw % len(B.MYTHOS)]
        return art, m[0], story_mythos(m)
    if art == "tool":
        t = B.TOOL[kw % len(B.TOOL)]
        return art, t["titel"] + (" (Anzeige)" if t["anzeige"] else ""), story_tool(t)
    if art == "vorlage":
        v = B.VORLAGE[kw % len(B.VORLAGE)]
        return art, v[0], story_vorlage(v)
    return art, "Wochenrückblick", story_rueckblick(tag)


# ---------------------------------------------------------------- Einplanen
def einplanen(datei, titel, wann):
    import requests
    tok = os.environ.get("PFLEGE_UPLOAD_TOKEN", "").strip()
    if not tok:
        print("  kein PFLEGE_UPLOAD_TOKEN – nicht eingeplant")
        return None
    h = {"x-gaming-token": tok, "Content-Type": "application/json"}
    r = requests.post(API, json={"action": "upload_url", "name": datei.name}, headers=h, timeout=60).json()
    if "signed_url" not in r:
        raise RuntimeError(f"upload_url: {r.get('error')}")
    with open(datei, "rb") as f:
        requests.put(r["signed_url"], data=f, headers={"Content-Type": "image/jpeg", "x-upsert": "true"}, timeout=120).raise_for_status()
    e = requests.post(API, json={"action": "register", "path": r["path"], "title": titel,
                                 "scheduled_at": wann.astimezone(dt.timezone.utc).isoformat()}, headers=h, timeout=60).json()
    if "id" not in e and not e.get("skipped"):
        raise RuntimeError(f"register: {e.get('error')}")
    return e


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tage", type=int, default=1, help="so viele Tage ab --ab")
    ap.add_argument("--ab", default="", help="Startdatum JJJJ-MM-TT (Standard: heute)")
    ap.add_argument("--test", action="store_true", help="nur rendern, nicht einplanen")
    a = ap.parse_args()
    if not a.test:
        import projekt
        if not projekt.aktiv("ig-pflege"):
            print("Kanal-Schalter: Instagram Pflege mit Plan ruht – keine Story.")
            return
    start = dt.date.fromisoformat(a.ab) if a.ab else dt.datetime.now(TZ).date()
    fehler = 0
    for n in range(a.tage):
        tag = start + dt.timedelta(days=n)
        art, ttl, bilder = plan_fuer(tag)
        wd = OUT / tag.isoformat()
        wd.mkdir(parents=True, exist_ok=True)
        for i, im in enumerate(bilder):
            datei = wd / f"{tag.isoformat()}_{art}_{i + 1}.jpg"
            im.convert("RGB").save(datei, quality=92)
            wann = dt.datetime.combine(tag, dt.time(19, 0), TZ) + dt.timedelta(minutes=15 * i)
            label = f"Story {tag:%d.%m.} {art}{f' {i + 1}/{len(bilder)}' if len(bilder) > 1 else ''}: {ttl}"
            print(label, "->", datei)
            if not a.test:
                try:
                    print("  ", einplanen(datei, label[:190], wann))
                except Exception as e:  # noqa: BLE001
                    fehler += 1
                    print("  FEHLER:", str(e)[:300])
    if fehler:
        sys.exit(1)


if __name__ == "__main__":
    main()

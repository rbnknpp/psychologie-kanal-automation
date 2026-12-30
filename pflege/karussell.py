"""Tägliches Spickzettel-Karussell für Azubis auf Instagram + Facebook „Pflege mit Plan“ (Robin 29.12.2026).

Grund (Instagram-Analyse 29.12.2026, 94 Reels): Prüfungswissen wird am häufigsten gespeichert (Ø 29 Speicherungen gegen 10
bei Angehörigen), der beste Beitrag war „Behandlungspflege oder Grundpflege? Das fragen Prüfer“ (14.785 Aufrufe, 423 Speicherungen).
Karussells werden besonders oft gespeichert. Robin: „Karussells einbinden, aber so, dass nur 1 Reel am Tag durch ein Karussell
ersetzt wird.“ Darum: 1 Karussell pro Tag um 17:00 Berlin; die Supabase-Funktion pflege-story-upload (action register_karussell)
pausiert dafür auf Instagram/Facebook das 12-Uhr-Reel (Robin 30.12.2026, schwächster Slot; vorher das 3. Reel um 14:30). TikTok, YouTube und die Website bleiben unverändert.

Aufruf:
  python -m pflege.karussell           # heutiges Karussell erstellen und einplanen
  python -m pflege.karussell --test    # nur rendern (output/pflege_karussell/)
"""
import argparse
import datetime as dt
import json
import os
import random
import sys
from pathlib import Path
from zoneinfo import ZoneInfo

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from pflege.cover_brand import font, signet, WALD, WALD_D, SALBEI, CREME, APRIKOSE, TINTE, WEISS, GRAU  # noqa: E402
from pflege.topics import AZUBI  # noqa: E402

TZ = ZoneInfo("Europe/Berlin")
OUT = ROOT / "output" / "pflege_karussell"
STATE = ROOT / "pflege" / "dialog_state.json"
API = "https://kfiiaqjzzwwacthzrcut.supabase.co/functions/v1/pflege-story-upload"
MODEL = os.getenv("PFLEGE_DIALOG_MODEL", "claude-sonnet-5-5")
W, H, X = 1080, 1350, 90
UHRZEIT = dt.time(17, 0)

SYSTEM = ("Du schreibst Instagram-Karussells (Spickzettel) für Pflege-Azubis (Pflegefachfrau/-mann und Pflegeassistenz) "
          "des Kanals „Pflege mit Plan“. Anrede „du“. Nur gesichertes Lehrbuch-Grundwissen. KEINE Medikamente, Wirkstoffe, "
          "Dosierungen oder ärztlichen Entscheidungen. Normalwerte nur als allgemein anerkannte Erwachsenen-Richtwerte. "
          "Wo sich Aufgaben unterscheiden, kurz sagen, was die Assistenz übernimmt und was der Fachkraft vorbehalten ist. "
          "Keine erfundenen Studien oder Zahlen. Kurze, einfache Sätze. Antworte ausschließlich mit einem JSON-Objekt (ohne Markdown).")

FORMAT = """JSON-Format:
{
 "frage": "Titel als Entweder-oder-Frage, max. 6 Wörter, z. B. „Grundpflege oder Behandlungspflege?“",
 "unter": "Unterzeile, max. 6 Wörter, z. B. „Das fragen Prüfer gern.“",
 "seiten": [
   {"titel": "max. 4 Wörter", "punkte": ["3-4 Stichpunkte, je max. 9 Wörter"]},
   {"titel": "...", "punkte": ["..."]},
   {"titel": "...", "punkte": ["..."]}
 ],
 "merksatz": "Ein Merksatz für die Prüfung, max. 14 Wörter",
 "caption": "Instagram-Text: beginnt mit derselben Frage, 2-3 Sätze, 1 Emoji, endet mit einer Frage an die Leser. Ohne Hashtags.",
 "hashtags": ["#pflegeausbildung", "... 4 weitere passende"]
}
Seite 1 und 2 stellen A und B gegenüber (je eine Seite), Seite 3 zeigt den typischen Prüfungsfehler bzw. wie man es unterscheidet.
Das Thema muss sich als echte Gegenüberstellung eignen; wenn das Thema keine hat, wähle zwei Begriffe daraus, die Azubis oft verwechseln."""

HIGHLIGHT = APRIKOSE


def wrap(d, text, f, maxw):
    zeilen, z = [], ""
    for w in str(text).split():
        t = f"{z} {w}".strip()
        if d.textlength(t, font=f) <= maxw or not z:
            z = t
        else:
            zeilen.append(z)
            z = w
    if z:
        zeilen.append(z)
    return zeilen


def text(d, x, y, t, size, fill, weight="ExtraBold", maxw=W - 2 * X, lh=1.2):
    f = font(size, weight)
    for z in wrap(d, t, f, maxw):
        d.text((x, y), z, font=f, fill=fill)
        y += int(size * lh)
    return y


def passend(d, t, start, weight="ExtraBold", maxw=W - 2 * X, maxh=520, lh=1.1, minimum=44):
    """Größte Schrift, bei der jedes Wort in die Breite passt und der Text nicht höher als maxh wird."""
    size = start
    while size > minimum:
        f = font(size, weight)
        zeilen = wrap(d, t, f, maxw)
        if all(d.textlength(z, font=f) <= maxw for z in zeilen) and len(zeilen) * size * lh <= maxh:
            break
        size -= 4
    return size


def fuss(im, d, nr, n, dunkel):
    col = CREME if dunkel else WALD
    signet(im, X, H - 130, s=56, col=WALD if dunkel else WEISS, bg=CREME if dunkel else WALD)
    d.text((X + 74, H - 118), "Pflege mit Plan", font=font(34, "Bold"), fill=col)
    seite = f"{nr}/{n}"
    f = font(32, "Bold")
    d.text((W - X - d.textlength(seite, font=f), H - 116), seite, font=f, fill=col)


def cover(k, n):
    im = Image.new("RGBA", (W, H), WALD_D)
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((X, 150, X + 330, 214), radius=32, fill=HIGHLIGHT)
    d.text((X + 28, 160), "SPICKZETTEL", font=font(36, "ExtraBold"), fill=WEISS)
    y = text(d, X, 290, k["frage"], passend(d, k["frage"], 110, maxh=560), WEISS, lh=1.1)
    y = text(d, X, y + 30, k["unter"], 50, SALBEI, "Bold")
    d.text((X, H - 260), "Speichern & in der Prüfung wissen  →", font=font(38, "Bold"), fill=SALBEI)
    fuss(im, d, 1, n, True)
    return im


def inhalt(s, nr, n):
    im = Image.new("RGBA", (W, H), CREME)
    d = ImageDraw.Draw(im)
    d.rectangle((0, 0, W, 22), fill=WALD)
    y = text(d, X, 150, s["titel"], passend(d, s["titel"], 84, maxh=220), WALD_D, lh=1.1)
    d.rectangle((X, y + 24, X + 120, y + 32), fill=HIGHLIGHT)
    y += 90
    punkte = s["punkte"][:4]
    gr = 60 if len(punkte) <= 3 else 54
    for p in punkte:
        d.ellipse((X, y + 20, X + 30, y + 50), fill=WALD)
        y = text(d, X + 62, y, p, gr, TINTE, "SemiBold", maxw=W - 2 * X - 62, lh=1.25) + 50
    fuss(im, d, nr, n, False)
    return im


def schluss(k, nr, n):
    im = Image.new("RGBA", (W, H), WALD)
    d = ImageDraw.Draw(im)
    d.text((X, 170), "MERKSATZ FÜR DIE PRÜFUNG", font=font(38, "ExtraBold"), fill=SALBEI)
    y = text(d, X, 250, k["merksatz"], passend(d, k["merksatz"], 84, maxh=520, lh=1.15), WEISS, lh=1.15)
    box = (X, max(y + 80, 760), W - X, max(y + 80, 760) + 230)
    d.rounded_rectangle(box, radius=36, fill=CREME)
    text(d, X + 44, box[1] + 40, "Speichern für die Prüfung und folgen für täglich neues Prüfungswissen.", 44, WALD_D, "Bold",
         maxw=W - 2 * X - 88)
    fuss(im, d, nr, n, True)
    return im


def render(k):
    seiten = k["seiten"][:3]
    n = len(seiten) + 2
    return [cover(k, n)] + [inhalt(s, i + 2, n) for i, s in enumerate(seiten)] + [schluss(k, n, n)]


def erzeugen(thema):
    import anthropic
    client = anthropic.Anthropic()
    user = f"Thema: {thema}\n\n{FORMAT}\n\nAntworte nur mit dem JSON-Objekt."
    last = ""
    for _ in range(2):
        resp = client.messages.create(model=MODEL, max_tokens=4000, system=SYSTEM, messages=[{"role": "user", "content": user}])
        last = "".join(b.text for b in resp.content if b.type == "text")
        try:
            k = json.loads(last[last.find("{"): last.rfind("}") + 1])
            if len(k.get("seiten") or []) >= 3 and k.get("frage") and k.get("merksatz"):
                return k
        except Exception as e:  # noqa: BLE001
            print("  JSON-Fehler, neuer Versuch:", e)
    raise RuntimeError(f"kein gültiges Karussell: {last[-300:]}")


def thema_waehlen(st):
    used = st.setdefault("karussell_used", {})
    least = min(used.get(t[0], 0) for t in AZUBI)
    return random.choice([t for t in AZUBI if used.get(t[0], 0) == least])


def einplanen(dateien, k, wann):
    import requests
    tok = os.environ.get("PFLEGE_UPLOAD_TOKEN", "").strip()
    if not tok:
        print("  kein PFLEGE_UPLOAD_TOKEN – nicht eingeplant")
        return None
    h = {"x-gaming-token": tok, "Content-Type": "application/json"}
    paths = []
    for datei in dateien:
        r = requests.post(API, json={"action": "upload_url", "name": datei.name}, headers=h, timeout=60).json()
        if "signed_url" not in r:
            raise RuntimeError(f"upload_url: {r.get('error')}")
        with open(datei, "rb") as f:
            requests.put(r["signed_url"], data=f, headers={"Content-Type": "image/jpeg", "x-upsert": "true"}, timeout=120).raise_for_status()
        paths.append(r["path"])
    caption = k["caption"].strip() + "\n\n" + " ".join(k.get("hashtags") or [])
    e = requests.post(API, json={"action": "register_karussell", "paths": paths, "title": f"Karussell Azubi: {k['frage']}"[:190],
                                 "caption": caption, "scheduled_at": wann.astimezone(dt.timezone.utc).isoformat()},
                      headers=h, timeout=60).json()
    if "ids" not in e and not e.get("skipped"):
        raise RuntimeError(f"register_karussell: {e.get('error')}")
    return e


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", action="store_true", help="nur rendern, nicht einplanen")
    ap.add_argument("--thema", default="", help="Slug aus pflege/topics.py AZUBI")
    a = ap.parse_args()
    if not a.test:
        import projekt
        if not projekt.aktiv("ig-pflege"):
            print("Kanal-Schalter: Instagram Pflege mit Plan ruht – kein Karussell.")
            return
    st = json.loads(STATE.read_text(encoding="utf-8")) if STATE.exists() else {}
    tag = dt.datetime.now(TZ).date()
    topic = next((t for t in AZUBI if t[0] == a.thema), None) or thema_waehlen(st)
    print(f"Karussell {tag}: {topic[1]}")
    k = erzeugen(topic[1])
    wd = OUT / tag.isoformat()
    wd.mkdir(parents=True, exist_ok=True)
    (wd / "karussell.json").write_text(json.dumps(k, ensure_ascii=False, indent=1), encoding="utf-8")
    dateien = []
    for i, im in enumerate(render(k)):
        datei = wd / f"{tag.isoformat()}_karussell_{topic[0]}_{i + 1}.jpg"
        im.convert("RGB").save(datei, quality=92)
        dateien.append(datei)
    print("  gerendert:", ", ".join(d.name for d in dateien))
    if a.test:
        return
    print("  ", einplanen(dateien, k, dt.datetime.combine(tag, UHRZEIT, TZ)))
    st = json.loads(STATE.read_text(encoding="utf-8")) if STATE.exists() else {}
    used = st.setdefault("karussell_used", {})
    used[topic[0]] = used.get(topic[0], 0) + 1
    STATE.write_text(json.dumps(st, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()

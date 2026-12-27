"""Vorschaubild fuer die Langvideos. Fassung 2 (Robin 27.12.2026).

Zahlen bis 26.12. (110.000 Einblendungen, 1,7 % Klicks): grosses, helles Gesicht des Streamers in echter Szene 2,5-3,0 %,
Quiz-/Werwolf-Tafeln 0,7-1,2 %, Spielbild ohne Gesicht 0,5 %. Darum: Claude waehlt aus einem Bogen das beste Bild und
schreibt 2-4 Woerter dazu (nicht den Titel wiederholen); Gesicht gross und aufgehellt; Facecam-Clips als grosse Karte.
"""
import base64
import io
import json
import os
import subprocess
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont

from streamschnitt import look

W, H = 1280, 720
GROSS = 170          # ab dieser Gesichtshoehe (von 1080) traegt das Gesicht das ganze Bild, darunter Facecam-Karte


def _helligkeit(im, g):
    x, y, w, h = (int(max(0, v)) for v in g[:4])
    cut = np.asarray(im.convert("L"))[y:y + h, x:x + w]
    return float(cut.mean()) if cut.size else 0.0


def bilder(raw, stem, dur, n=12, behalten=3):
    """Beste Bilder eines Rohclips: [(Pfad, Gesicht, Wert)], bestes zuerst. Hell, scharf und gross gewinnt."""
    import cv2
    res = []
    for i in range(n):
        jpg = Path(f"{stem}_{i}.jpg")
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{0.5 + i * max(0.1, dur - 1) / n:.2f}", "-i", str(raw),
                        "-frames:v", "1", "-q:v", "2", "-vf", "scale=1920:1080", str(jpg)], check=True)
        res += bewerten(jpg, cv2)
    res.sort(key=lambda r: -r[2])
    weg = {r[0] for r in res[behalten:]} | {Path(f"{stem}_{i}.jpg") for i in range(n)} - {r[0] for r in res[:behalten]}
    for p in weg:
        p.unlink(missing_ok=True)
    return res[:behalten]


def bewerten(jpg, cv2):
    """[(Pfad, groesstes Gesicht, Wert)] oder []."""
    im = Image.open(jpg).convert("RGB")
    a, best = np.asarray(im), None
    for f in look.faces(a):
        x, y, w, h = (int(max(0, v)) for v in f[:4])
        cut = a[y:y + h, x:x + w]
        if h < 80 or not cut.size:
            continue
        sharp = float(cv2.Laplacian(cv2.cvtColor(cut, cv2.COLOR_RGB2GRAY), cv2.CV_64F).var())
        hell = _helligkeit(im, f)
        wert = min(h, 420) * min(1.0, 0.4 + sharp / 150) * f[4] * min(1.0, max(0.15, (hell - 20) / 60))
        if best is None or wert > best[2]:
            best = (Path(jpg), tuple(f[:4]), wert)
    return [best] if best else []


def bogen(kand):
    """Nummerierter Kontaktbogen (JPEG-Bytes)."""
    sp = 3
    im = Image.new("RGB", (sp * 512, ((len(kand) + sp - 1) // sp) * 288))
    d = ImageDraw.Draw(im)
    for i, k in enumerate(kand):
        x, y = i % sp * 512, i // sp * 288
        im.paste(Image.open(k["bild"]).convert("RGB").resize((512, 288)), (x, y))
        d.rectangle([x, y, x + 54, y + 44], fill=(0, 0, 0))
        d.text((x + 27, y + 22), str(i), font=look.font(34, 900), fill=look.ORANGE, anchor="mm")
    b = io.BytesIO()
    im.save(b, "JPEG", quality=88)
    return b.getvalue()


def waehlen(kand, streamer, verboten=None):
    """kand: [{bild, gesicht, wert, hook, aufrufe, clip}]. Gibt (Kandidat, Text) zurueck. Bei Fehlern: bester Wert, Text = Hook."""
    try:
        import anthropic
        liste = "\n".join(f"{i}: Clip {k['hook']!r} ({k['aufrufe']} Aufrufe)" for i, k in enumerate(kand))
        msg = anthropic.Anthropic().messages.create(
            model=os.environ.get("ANTHROPIC_MODEL", "claude-sonnet-5"), max_tokens=3000, messages=[{"role": "user", "content": [
                {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": base64.b64encode(bogen(kand)).decode()}},
                {"type": "text", "text": f"""Waehle das Vorschaubild fuer ein YouTube-Video mit den besten Stream-Momenten von {streamer}.
Die Nummer steht oben links in jedem Bild:
{liste}

Bild: Die Person muss gross, hell und mit klarer Regung zu sehen sein (Lachen, Staunen, Zweifel). Nimm {streamer} selbst oder
Leute, die mit im Raum sind. Nie jemanden aus einem Video, auf das {streamer} nur reagiert (dann ist er klein in einer Ecke),
nie Kinder oder jung wirkende Personen, nie Quiz-Tafeln. Bei gleich guten Bildern gewinnt der Clip mit mehr Aufrufen.
Text aufs Bild: 2 bis 4 kurze Woerter, zusammen hoechstens 24 Zeichen, deutsch mit echten Umlauten. Er macht neugierig auf
genau diesen Clip, stimmt mit der Clip-Beschreibung ueberein, erfindet nichts und wiederholt sie nicht Wort fuer Wort.
Nichts Privates (Krankheit, Sucht, Beziehung), keine Beleidigung. Markiere das wichtigste Wort mit *Sternchen*.
Beispiele: "Rewi *vs.* Salat", "Das ging *schief*", "Kein *Notruf*?!"
Nur JSON: {{"bild": 0, "text": "..."}}"""}]}])
        txt = "".join(getattr(x, "text", "") for x in msg.content if getattr(x, "type", "") == "text")
        d = json.loads(txt[txt.find("{"):txt.rfind("}") + 1])
        k, text = kand[int(d["bild"])], str(d["text"]).strip()
        print("  Vorschaubild gewaehlt:", d, flush=True)
        if not text or len(text.replace("*", "")) > 30 or (verboten and verboten(text)):
            text = k["hook"]
        return k, text
    except Exception as e:  # noqa: BLE001
        print("  Vorschaubild-Auswahl fehlgeschlagen:", str(e)[:200], flush=True)
        k = max(kand, key=lambda k: k["wert"])
        return k, k["hook"]


def _licht(im, hell):
    """Dunkle Gesichter aufhellen (Ziel rund 125), dann etwas Kontrast und Farbe."""
    g = min(1.0, max(0.55, np.log(125 / 255) / np.log(max(hell, 12) / 255))) if hell < 125 else 1.0
    im = im.point([int(255 * (i / 255) ** g) for i in range(256)] * 3)
    return ImageEnhance.Color(ImageEnhance.Contrast(im).enhance(1.08)).enhance(1.18)


def _schnitt(im, mx, my, ch, px, py, aus=(W, H)):
    """Ausschnitt mit Hoehe ch, Punkt (mx, my) landet bei (px, py) der Ausgabe (Anteile), nie ueber den Rand."""
    ch = min(ch, im.height, im.width * aus[1] / aus[0])
    cw = ch * aus[0] / aus[1]
    x0 = min(max(mx - px * cw, 0), im.width - cw)
    y0 = min(max(my - py * ch, 0), im.height - ch)
    return im.crop((int(x0), int(y0), int(x0 + cw), int(y0 + ch))).resize(aus, Image.LANCZOS), (mx - x0) / cw


def bauen(bild, gesicht, text, streamer, out):
    src = Image.open(bild).convert("RGB")
    x, y, w, h = gesicht
    mx, my, hell = x + w / 2, y + h / 2, _helligkeit(src, gesicht)
    links = True                                             # Text links, Gesicht rechts
    if h >= GROSS:
        ch = max(h / 0.50, 470)
        im, fx = _schnitt(_licht(src, hell), mx, my, ch, 0.73, 0.46)
        if fx < 0.5:                                         # Gesicht sitzt im Original ganz links -> Text nach rechts
            im, fx = _schnitt(_licht(src, hell), mx, my, ch, 0.27, 0.46)
            links = False
    else:                                                    # Facecam: Spielbild als Grund, Gesicht als grosse Karte rechts
        gx = 0.36 * 1920 if mx > 960 else 0.64 * 1920        # Ausschnitt weg von der Facecam
        im, _ = _schnitt(ImageEnhance.Color(ImageEnhance.Brightness(src).enhance(1.12)).enhance(1.2), gx, 500, 760, 0.5, 0.5)
        kw, kh = 500, 560
        karte, _ = _schnitt(_licht(src, hell), mx, my, 2.0 * h, 0.5, 0.5, (kw, kh))
        d = ImageDraw.Draw(im)
        kx, ky = W - kw - 44, 64
        d.rounded_rectangle([kx - 10, ky - 10, kx + kw + 10, ky + kh + 10], radius=40, fill=look.ORANGE)
        m = Image.new("L", (kw, kh), 0)
        ImageDraw.Draw(m).rounded_rectangle([0, 0, kw - 1, kh - 1], radius=32, fill=255)
        im.paste(karte, (kx, ky), m)
    # dunkler Verlauf hinter dem Text, endet vor dem Gesicht
    v = np.clip(1.12 - np.arange(W) / (W * 0.52), 0, 0.9)
    if h < GROSS:
        v = np.where(np.arange(W) < W - 560, v, 0)
    if not links:
        v = v[::-1]
    # Chat und Einblendungen hinter dem Text weichzeichnen (Namen aus dem Chat sollen nicht lesbar sein)
    weich = np.clip((v - 0.12) * 5, 0, 1)
    im.paste(im.filter(ImageFilter.GaussianBlur(16)), (0, 0), Image.fromarray(np.tile((weich * 255).astype(np.uint8), (H, 1))))
    im.paste(Image.new("RGB", (W, H), look.BG), (0, 0), Image.fromarray(np.tile((v * 255).astype(np.uint8), (H, 1))))
    d = ImageDraw.Draw(im)
    if "*" not in text:                                      # ohne Markierung -> laengstes Wort orange
        lang = max(text.split(), key=lambda t: len(t.strip("?!.,–-„“")))
        text = text.replace(lang, f"*{lang}*", 1)
    words, breite = look.split_hook(text.upper()), 590
    size = 190
    while True:
        f = ImageFont.truetype(str(look.ANTON), size)
        lines, cur = [], []
        for word in words:
            if cur and d.textlength(" ".join(t for t, _ in cur + [word]), font=f) > breite:
                lines.append(cur)
                cur = []
            cur.append(word)
        lines.append(cur)
        breit = max(d.textlength(" ".join(t for t, _ in ln), font=f) for ln in lines)
        if (len(lines) <= 4 and len(lines) * size * 1.12 <= 530 and breit <= breite) or size <= 60:
            break
        size -= 4
    lh, left = size * 1.12, 44 if links else W - 44 - breite
    ty = 112 + (H - 112 - 48 - lh * len(lines)) / 2 - size * 0.1
    for ln in lines:
        tx = left
        for t, hot in ln:
            d.text((tx, ty), t, font=f, fill=look.ORANGE if hot else (255, 255, 255), stroke_width=8, stroke_fill=(10, 10, 12))
            tx += d.textlength(t + " ", font=f)
        ty += lh
    fp = look.font(38, 900)
    tw = d.textlength(streamer.upper(), font=fp)
    d.rounded_rectangle([left, 36, left + tw + 52, 94], radius=29, fill=look.ORANGE)
    d.text((left + 26 + tw / 2, 65), streamer.upper(), font=fp, fill=look.BG, anchor="mm")
    im.save(out, quality=92)
    return out

"""Vorschaubild fuer die Langvideos (Robin 24.12.2026). Bisher nahm YouTube irgendein Standbild: 62.000 Einblendungen,
aber nur 1-3 % Klicks. Jetzt: groesstes Gesicht des Titel-Clips, Hook gross links, Markenfarben."""
import subprocess
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageEnhance, ImageFont

from streamschnitt import look


def bestes_bild(raw, out, dur, n=10):
    """Schaerfstes Bild mit dem groessten Gesicht aus dem Rohclip (ohne Untertitel). Gibt (Gesicht|None, Wert) zurueck."""
    import cv2
    best = (None, 0.0)
    for i in range(n):
        jpg = Path(out).with_suffix(".tmp.jpg")
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{0.5 + i * max(0.1, dur - 1) / n:.2f}", "-i", str(raw),
                        "-frames:v", "1", "-q:v", "2", "-vf", "scale=1920:1080", str(jpg)], check=True)
        im = np.asarray(Image.open(jpg).convert("RGB"))
        for f in look.faces(im):
            x, y, w, h = (int(max(0, v)) for v in f[:4])
            cut = im[y:y + h, x:x + w]
            if h < 90 or not cut.size:
                continue
            sharp = float(cv2.Laplacian(cv2.cvtColor(cut, cv2.COLOR_RGB2GRAY), cv2.CV_64F).var())
            wert = min(h, 420) * min(1.0, 0.4 + sharp / 150) * f[4]
            if wert > best[1]:
                best = (f[:4], wert)
                Image.fromarray(im).save(out, quality=95)
        jpg.unlink(missing_ok=True)
    return best


def bauen(bild, gesicht, hook, streamer, out):
    W, H = 1280, 720
    im = Image.open(bild).convert("RGB")
    x, y, w, h = gesicht
    # Ausschnitt 16:9: Gesicht rund 42 % der Hoehe, Mitte des Gesichts bei 72 % der Breite
    ch = min(1080, max(h / 0.42, 430))
    cw = ch * 16 / 9
    x0 = min(max(x + w / 2 - 0.72 * cw, 0), 1920 - cw)
    y0 = min(max(y + h / 2 - 0.45 * ch, 0), 1080 - ch)
    im = im.crop((int(x0), int(y0), int(x0 + cw), int(y0 + ch))).resize((W, H), Image.LANCZOS)
    im = ImageEnhance.Color(ImageEnhance.Contrast(im).enhance(1.08)).enhance(1.15)
    # dunkler Verlauf links, damit der Text immer lesbar ist
    a = np.clip(1.15 - np.arange(W) / (W * 0.62), 0, 0.94)
    mask = Image.fromarray(np.tile((a * 255).astype(np.uint8), (H, 1)))
    im.paste(Image.new("RGB", (W, H), look.BG), (0, 0), mask)
    d = ImageDraw.Draw(im)
    if "*" not in hook:                       # state.json speichert den Hook ohne Markierung -> laengstes Wort orange
        lang = max(hook.split(), key=lambda t: len(t.strip("?!.,–-„“")))
        hook = hook.replace(lang, f"*{lang}*", 1)
    words = look.split_hook(hook.upper())
    size = 128
    while True:
        f = ImageFont.truetype(str(look.ANTON), size)
        lines, cur = [], []
        for word in words:
            if cur and d.textlength(" ".join(t for t, _ in cur + [word]), font=f) > 640:
                lines.append(cur)
                cur = []
            cur.append(word)
        lines.append(cur)
        breit = max(d.textlength(" ".join(t for t, _ in ln), font=f) for ln in lines)
        if (len(lines) <= 4 and len(lines) * size * 1.14 <= 510 and breit <= 640) or size <= 60:
            break
        size -= 4
    lh = size * 1.14
    ty = 110 + (H - 110 - 40 - lh * len(lines)) / 2
    for ln in lines:
        tx = 48
        for t, hot in ln:
            d.text((tx, ty), t, font=f, fill=look.ORANGE if hot else look.TEXT, stroke_width=5, stroke_fill=look.BG)
            tx += d.textlength(t + " ", font=f)
        ty += lh
    fp = look.font(38, 900)
    tw = d.textlength(streamer.upper(), font=fp)
    d.rounded_rectangle([48, 40, 48 + tw + 52, 98], radius=29, fill=look.ORANGE)
    d.text((48 + 26 + tw / 2, 69), streamer.upper(), font=fp, fill=look.BG, anchor="mm")
    d.rectangle([0, H - 12, W, H], fill=look.ORANGE)
    im.save(out, quality=92)
    return out

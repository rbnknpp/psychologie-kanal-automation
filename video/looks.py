"""Neue Optik für den Psychologie-Kanal (Robin 30.11.2026: „sieht so billig aus“ -> Wahl: Look 2, Papierwelt, für alle neuen Shorts).

Jeder Look bringt Bildstil, Schrift, Untertitel (gesprochenes Wort hervorgehoben), Einstiegstitel und Titelbild mit.
Die Pipeline nutzt config.SHORTS_LOOK über baue_short(). Die anderen Looks bleiben als Reserve, Beispiele baut video/look_beispiele.py.
"""
import subprocess
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

FONTS = Path(__file__).resolve().parent / "fonts"
W, H, FPS = 1080, 1920, 30
XFADE = 0.4
SUB_Y = 1330          # Mitte der Untertitel: über den YouTube-Bedienelementen
TITEL_SEK = 2.4
MAX_EINSTELLUNG = 6.0  # steht ein Bild länger, folgt ein näherer Ausschnitt (Schnitt etwa alle 5 s)
MIN_BILDER = 3
KEIN_TEXT = "no text, no letters, no words, no watermark, no logo, no signature"

LOOKS = {
    "figurenkino": {
        "name": "Figurenkino",
        "stil": ("high-end stylized 3D animated feature film still, original character design, very expressive face and body language, "
                 "soft cinematic key light, rich warm and teal colors, shallow depth of field, detailed fabric and hair, vertical composition, " + KEIN_TEXT),
        "schrift": "BricolageGrotesque-Bold.ttf", "groesse": 88, "titel": 118, "versal": False,
        "text": (255, 255, 255), "aktiv": (255, 209, 71), "kontur": (20, 22, 34), "kasten": None, "abdunkeln": 0.42, "akzent": (255, 209, 71),
    },
    "papierwelt": {
        "name": "Papierwelt",
        "stil": ("handcrafted layered paper cut-out diorama, intricate cut paper people with clear gestures, visible paper texture and fibers, "
                 "deep soft shadows between the layers, limited palette of midnight blue, coral red, cream and muted teal, studio light, "
                 "elegant warm editorial illustration, friendly and tasteful mood, every person fully clothed with a complete head and a fully visible uncovered face, no face masks, "
                 "no headless bodies, no anatomy, no organs, not creepy, vertical composition, " + KEIN_TEXT),
        "schrift": "YoungSerif-Regular.ttf", "groesse": 76, "titel": 108, "versal": False,
        "text": (27, 34, 64), "aktiv": (222, 72, 60), "kontur": None, "kasten": (250, 242, 226), "abdunkeln": 0.18, "akzent": (236, 92, 76),
    },
    "kopfkino": {
        "name": "Kopfkino",
        "stil": ("surreal cinematic conceptual photography, dreamlike symbolic scene about the human mind, dark graphite gray tones with one glowing "
                 "signal orange light source, dramatic volumetric light, fine film grain, premium documentary look, minimal and striking, "
                 "vertical composition, " + KEIN_TEXT),
        "schrift": "InstrumentSerif-Regular.ttf", "groesse": 112, "titel": 150, "versal": False,
        "text": (247, 243, 236), "aktiv": (255, 106, 41), "kontur": (14, 15, 17), "schatten": True, "kasten": None, "abdunkeln": 0.5, "akzent": (255, 106, 41),
    },
}


def _font(look, groesse):
    return ImageFont.truetype(str(FONTS / look["schrift"]), groesse)


def _umbruch(text, f, breite):
    zeilen, cur = [], ""
    for w in text.split():
        t = f"{cur} {w}".strip()
        if not cur or f.getlength(t) <= breite:
            cur = t
        else:
            zeilen.append(cur)
            cur = w
    return zeilen + [cur] if cur else zeilen


def gruppen(worte, max_worte=4, max_zeichen=24):
    """Fasst Wörter [(start, ende, wort)] zu kurzen Untertiteln zusammen, Satzzeichen beenden eine Gruppe."""
    out, cur = [], []
    for w in worte:
        if cur and (len(cur) >= max_worte or len(" ".join(x[2] for x in cur)) + 1 + len(w[2]) > max_zeichen):
            out.append(cur)
            cur = []
        cur.append(w)
        if w[2][-1:] in ".!?:":
            out.append(cur)
            cur = []
    return out + [cur] if cur else out


def _schatten(lay, look):
    """Weicher dunkler Schatten unter der Schrift statt eines harten Randes."""
    a = lay.split()[3]
    sch = Image.new("RGBA", lay.size, (*look["kontur"], 0))
    weich = a.filter(ImageFilter.MaxFilter(5)).filter(ImageFilter.GaussianBlur(9))
    sch.putalpha(weich.point(lambda v: min(255, int(v * 1.9))))
    sch.alpha_composite(lay)
    return sch


def untertitel(look, worte, aktiv, W=W):
    """Ebene mit einer Wortgruppe; das gerade gesprochene Wort hat die Akzentfarbe. Passt sich der Breite an."""
    groesse = look["groesse"]
    while True:
        f = _font(look, groesse)
        luecke = f.getlength(" ")
        zeilen, cur, breite = [], [], 0
        for i, w in enumerate(worte):
            lw = f.getlength(w)
            if cur and breite + luecke + lw > W - 200:
                zeilen.append((cur, breite))
                cur, breite = [], 0
            breite += lw + (luecke if cur else 0)
            cur.append((i, w, lw))
        zeilen.append((cur, breite))
        if max(b for _, b in zeilen) <= W - 200 or groesse <= 26:
            break
        groesse -= 4
    zh = int(groesse * 1.16)
    hoehe = zh * len(zeilen) + 90
    lay = Image.new("RGBA", (W, hoehe), (0, 0, 0, 0))
    if look["kasten"]:
        bmax = max(b for _, b in zeilen)
        box = ((W - bmax) / 2 - 42, 22, (W + bmax) / 2 + 42, hoehe - 22)
        sch = Image.new("RGBA", lay.size, (0, 0, 0, 0))
        ImageDraw.Draw(sch).rounded_rectangle((box[0], box[1] + 8, box[2], box[3] + 8), 10, fill=(10, 14, 34, 130))
        lay.alpha_composite(sch.filter(ImageFilter.GaussianBlur(9)))
        ImageDraw.Draw(lay).rounded_rectangle(box, 10, fill=(*look["kasten"], 255))
    d = ImageDraw.Draw(lay)
    for z, (inhalt, breite) in enumerate(zeilen):
        x, y = (W - breite) / 2, 45 + zh * z + zh / 2
        for i, w, lw in inhalt:
            farbe = look["aktiv"] if i == aktiv else look["text"]
            if look["kontur"] and not look.get("schatten"):
                d.text((x, y), w, font=f, fill=farbe, anchor="lm", stroke_width=max(4, groesse // 14), stroke_fill=look["kontur"])
            else:
                d.text((x, y), w, font=f, fill=farbe, anchor="lm")
            x += lw + luecke
    return _schatten(lay, look) if look.get("schatten") else lay


def titel_ebene(look, text, klein=""):
    """Einstiegstitel (auch für das Titelbild), oben im Bild."""
    groesse = look["titel"]
    while True:
        f = _font(look, groesse)
        zeilen = _umbruch(text, f, W - 180)
        if (len(zeilen) <= 3 and max(f.getlength(z) for z in zeilen) <= W - 160) or groesse <= 60:
            break
        groesse -= 6
    zh = int(groesse * 1.1)
    lay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(lay)
    y0 = 250
    if look["kasten"]:
        for i, z in enumerate(zeilen):           # jede Zeile wie ein eigener Papierstreifen, leicht versetzt
            b = f.getlength(z)
            x = (W - b) / 2 + (-14 if i % 2 else 14)
            y = y0 + i * (zh + 34)
            sch = Image.new("RGBA", lay.size, (0, 0, 0, 0))
            ImageDraw.Draw(sch).rectangle((x - 34, y - 4, x + b + 34, y + zh + 26), fill=(10, 14, 34, 140))
            lay.alpha_composite(sch.filter(ImageFilter.GaussianBlur(10)))
            ImageDraw.Draw(lay).rectangle((x - 34, y - 12, x + b + 34, y + zh + 14), fill=(*look["kasten"], 255))
            ImageDraw.Draw(lay).text((x, y + zh / 2), z, font=f, fill=look["aktiv"] if i == len(zeilen) - 1 else look["text"], anchor="lm")
    else:
        for i, z in enumerate(zeilen):
            d.text((W / 2, y0 + i * zh + zh / 2), z, font=f, fill=look["aktiv"] if i == len(zeilen) - 1 else look["text"],
                   anchor="mm", stroke_width=0 if look.get("schatten") else max(4, groesse // 18), stroke_fill=look["kontur"])
        yl = y0 + len(zeilen) * zh + 34
        d.rounded_rectangle((W / 2 - 70, yl, W / 2 + 70, yl + 8), 4, fill=look["akzent"])
    if look.get("schatten"):
        lay = _schatten(lay, look)
    if klein:
        fk = _font(look, 46)
        ImageDraw.Draw(lay).text((W / 2, 1640), klein, font=fk, fill=(255, 255, 255), anchor="mm", stroke_width=5, stroke_fill=(15, 18, 30))
    return lay


def abdunklung(staerke):
    """Weiche Abdunklung oben, unten und am Rand, damit Text immer lesbar ist (Faktor je Pixel)."""
    y = np.linspace(0, 1, H)[:, None]
    x = np.linspace(-1, 1, W)[None, :]
    oben = np.clip(1 - y / 0.42, 0, 1) ** 1.4
    unten = np.clip((y - 0.5) / 0.5, 0, 1) ** 1.1
    rand = np.abs(x) ** 3 * 0.35
    return (1 - staerke * np.clip(oben * 0.8 + unten + rand, 0, 1)).astype(np.float32)[..., None]


def _weich(k):
    k = max(0.0, min(1.0, k))
    return 1 - (1 - k) ** 3


def _naeher(im, anteil=0.76):
    """Näherer Ausschnitt, etwas oberhalb der Mitte (dort sind meist Gesicht und Hände)."""
    b, h = int(im.width * anteil), int(im.height * anteil)
    x, y = (im.width - b) // 2, int((im.height - h) * 0.4)
    return im.crop((x, y, x + b, y + h))


def rendere(look_id, bilder, worte, dauer, audio, titel, out):
    """bilder: [(prompt, PIL-Bild)], worte: [(start, ende, wort)]. Schreibt das fertige Hochkant-Video nach out."""
    from waswaerewenn.bewegung import Shot
    look = LOOKS[look_id]
    if dauer / len(bilder) > MAX_EINSTELLUNG:
        bilder = [x for pr, im in bilder for x in ((pr, im), (pr, _naeher(im)))]
    shots = [Shot(im, i, W, H, pr) for i, (pr, im) in enumerate(bilder)]
    dunkel = abdunklung(look["abdunkeln"])
    tit = titel_ebene(look, titel)
    subs = []
    for g in gruppen(worte):
        texte = [w[2] for w in g]
        subs.append((g, [untertitel(look, texte, i) for i in range(len(g))]))
    n, per = len(shots), dauer / len(shots)
    ff = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
                           "-i", str(audio), "-map", "0:v", "-map", "1:a", "-c:v", "libx264", "-preset", "medium", "-crf", "19", "-pix_fmt", "yuv420p",
                           "-c:a", "aac", "-b:a", "160k", "-t", f"{dauer:.3f}", "-movflags", "+faststart", str(out)], stdin=subprocess.PIPE)
    gi = 0
    try:
        for fi in range(int(dauer * FPS) + 1):
            t = fi / FPS
            si = min(n - 1, int(t / per))
            fr = shots[si].frame((t - si * per) / per, t)
            rest = (si + 1) * per - t
            # zwischen zwei Bildern weich überblenden, vom Bild zu seinem näheren Ausschnitt hart schneiden
            if si + 1 < n and rest < XFADE and bilder[si][0] is not bilder[si + 1][0]:
                fr = Image.blend(fr, shots[si + 1].frame(0.0, t), 1 - rest / XFADE)
            a = np.asarray(fr.convert("RGB"), np.float32) * dunkel
            fr = Image.fromarray(np.clip(a, 0, 255).astype(np.uint8)).convert("RGBA")
            if t < TITEL_SEK:                                   # Titel steht ab dem ersten Bild (Vorschau), blendet dann weich aus
                k = _weich((TITEL_SEK - t) / 0.4)
                lay = tit if k >= 1 else Image.merge("RGBA", (*tit.split()[:3], tit.split()[3].point(lambda v, kk=k: int(v * kk))))
                fr.alpha_composite(lay)
            while gi + 1 < len(subs) and t >= subs[gi + 1][0][0][0] - 0.04:
                gi += 1
            g, ebenen = subs[gi]
            ende = min(g[-1][1] + 0.45, subs[gi + 1][0][0][0] if gi + 1 < len(subs) else dauer)
            if g[0][0] - 0.04 <= t < ende:
                akt = max((i for i, w in enumerate(g) if t >= w[0] - 0.04), default=0)
                lay = ebenen[akt]
                k = _weich((t - g[0][0] + 0.04) / 0.14)
                if k < 1:
                    s = 0.9 + 0.1 * k
                    lay = lay.resize((int(lay.width * s), int(lay.height * s)), Image.BILINEAR)
                fr.alpha_composite(lay, ((W - lay.width) // 2, SUB_Y - lay.height // 2))
            ff.stdin.write(np.asarray(fr.convert("RGB"), np.uint8).tobytes())
    finally:
        ff.stdin.close()
        ff.wait()
    if ff.returncode:
        raise RuntimeError("Video konnte nicht geschrieben werden")
    return out


def titelbild(look_id, bild, titel, out, kanal="Psychologie & Alltags Fakten"):
    look = LOOKS[look_id]
    s = max(W / bild.width, H / bild.height)
    im = bild.convert("RGB").resize((int(bild.width * s) + 1, int(bild.height * s) + 1), Image.LANCZOS)
    x, y = (im.width - W) // 2, (im.height - H) // 2
    a = np.asarray(im.crop((x, y, x + W, y + H)), np.float32) * abdunklung(min(0.6, look["abdunkeln"] + 0.15))
    fr = Image.fromarray(np.clip(a, 0, 255).astype(np.uint8)).convert("RGBA")
    fr.alpha_composite(titel_ebene(look, titel, kanal))
    fr.convert("RGB").save(out, quality=93)
    return out


def vorschau_quer(look_id, bild, titel, out, w=1280, h=720):
    """Breites Vorschaubild (16:9): links der Titel, rechts das Bild, dahinter dasselbe Bild unscharf."""
    look = LOOKS[look_id]
    bild = bild.convert("RGB")
    s = w / bild.width
    gross = bild.resize((w, int(bild.height * s)), Image.LANCZOS)
    y = (gross.height - h) // 2
    hg = gross.crop((0, y, w, y + h)).filter(ImageFilter.GaussianBlur(26))
    fr = Image.fromarray((np.asarray(hg, np.float32) * 0.5).astype(np.uint8)).convert("RGBA")
    pb = 560
    f = max(pb / bild.width, h / bild.height)
    p = bild.resize((max(pb, round(bild.width * f)), max(h, round(bild.height * f))), Image.LANCZOS)
    # quadratische Bilder etwas rechts der Mitte schneiden, hochformatige etwas oberhalb der Mitte
    px, py = int((p.width - pb) * 0.6), int((p.height - h) * 0.4)
    fr.paste(p.crop((px, py, px + pb, py + h)), (w - pb, 0))
    platz, groesse = w - pb - 110, 104
    while True:
        f = _font(look, groesse)
        zeilen = _umbruch(titel, f, platz)
        if (len(zeilen) <= 4 and max(f.getlength(z) for z in zeilen) <= platz) or groesse <= 34:
            break
        groesse -= 4
    zh = int(groesse * 1.1)
    schritt = zh + (34 if look["kasten"] else 0)
    y0 = (h - schritt * len(zeilen)) / 2 + 8
    for i, z in enumerate(zeilen):
        b, y, farbe = f.getlength(z), y0 + i * schritt, look["aktiv"] if i == len(zeilen) - 1 else look["text"]
        if look["kasten"]:
            sch = Image.new("RGBA", fr.size, (0, 0, 0, 0))
            ImageDraw.Draw(sch).rectangle((44, y + 2, 76 + b, y + zh + 24), fill=(10, 14, 34, 150))
            fr.alpha_composite(sch.filter(ImageFilter.GaussianBlur(8)))
            ImageDraw.Draw(fr).rectangle((40, y - 8, 72 + b, y + zh + 14), fill=(*look["kasten"], 255))
            ImageDraw.Draw(fr).text((56, y + zh / 2), z, font=f, fill=farbe, anchor="lm")
        else:
            ImageDraw.Draw(fr).text((56, y + zh / 2), z, font=f, fill=farbe, anchor="lm", stroke_width=6, stroke_fill=look["kontur"])
    fr.convert("RGB").save(out, quality=92)
    return out


def baue_short(look_id, prompts, worte, dauer, audio, titel, ordner):
    """Kompletter Short im Look. worte = [{"text","start","end"}]. None = zu wenige Bilder (Aufrufer nimmt den Ersatz)."""
    from video import ai_scenes
    bilder = []
    for pr in [p for p in (prompts or []) if p][:7]:
        im = ai_scenes._fetch(pr, LOOKS[look_id]["stil"])
        if im is not None:
            bilder.append((pr, im))
    if len(bilder) < MIN_BILDER:
        print(f"  Look {look_id}: nur {len(bilder)} Bild(er)")
        return None
    ordner = Path(ordner)
    video = rendere(look_id, bilder, [(w["start"], w["end"], w["text"]) for w in worte], dauer, audio, titel, ordner / "short.mp4")
    titelbild(look_id, bilder[0][1], titel, ordner / "cover.jpg")
    vorschau = vorschau_quer(look_id, bilder[0][1], titel, ordner / "thumbnail.jpg")
    print(f"  Look {look_id}: {len(bilder)} Bilder, {dauer:.0f} s")
    return video, vorschau

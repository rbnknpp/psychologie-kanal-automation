"""„Licht an“-Reel für den Lichtfächer (03.12.2026).

Foto → 9:16-Video (1080x1920, 30 fps, ~9 s): Fächer steht weiß im Raum (Tageslicht, Relief nur angedeutet),
dann geht das Licht dahinter an und das Bild erscheint – wie beim echten Lithophan.
Nutzt dieselbe Geometrie/Dickenberechnung wie faecher.py, damit das Reel zeigt, was wir wirklich drucken.

    python licht_reel.py foto.jpg out.mp4 [--hook "Dein Foto."] [--akzent "Aus Licht."] [--cover cover.jpg]

Nur eigene oder frei nutzbare Fotos (z. B. Pexels: Landschaften, Tiere) – keine Marken-/Filmmotive,
keine erkennbaren Personen ohne Einwilligung.
"""
import argparse
import math
import os
import subprocess

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from faecher import Fan

W, H, FPS = 1080, 1920, 30
DAUER = 9.0
T_AN, T_VOLL = 2.6, 3.7          # Licht geht an … voll an
BG_TAG = np.array([46, 44, 42], np.float32)     # Raum bei Tageslicht
BG_NACHT = np.array([10, 10, 11], np.float32)   # Raum dunkel
WEISS = np.array([238, 234, 226], np.float32)   # PLA weiß bei Tageslicht
WARM = np.array([255, 222, 178], np.float32)    # LED-Licht durch PLA
ORANGE = (255, 106, 43)

HIER = os.path.dirname(os.path.abspath(__file__))
FONT_SANS = [os.path.join(HIER, "fonts", "Inter.ttf"), os.path.join(HIER, "..", "pflege", "fonts", "Inter.ttf"),
             "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"]
FONT_SERIF = [os.path.join(HIER, "fonts", "InstrumentSerif-Italic.ttf"), os.path.join(HIER, "fonts", "InstrumentSerif-Regular.ttf"),
              os.path.join(HIER, "..", "video", "fonts", "InstrumentSerif-Regular.ttf"),
              "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Italic.ttf"]


def font(cands, size, bold=False):
    for p in cands:
        if os.path.exists(p):
            f = ImageFont.truetype(p, size)
            if bold:
                try:
                    f.set_variation_by_axes([700])
                except Exception:  # noqa: BLE001 – keine variable Schrift
                    pass
            return f
    return ImageFont.load_default()


def fan_layers(photo, lamellen=10, breite=1030):
    """Fächer als zwei Bilder (RGBA, gleiche Größe): weiß bei Tageslicht und im Gegenlicht."""
    fan = Fan(lamellen=lamellen).prepare(photo)
    sc = breite / (2 * fan.R)
    w = int(2 * fan.R * sc) + 20
    h = int(fan.R * sc) + int(60 * sc)                  # unten Platz für Stäbe + Drehpunkt
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    X = (xx - w / 2) / sc
    Z = (h - 12 * sc - yy) / sc                          # Drehpunkt knapp über dem unteren Rand
    r = np.hypot(X, Z)
    beta = (180 - fan.spread) / 2
    psi = (180 - beta) - np.degrees(np.arctan2(Z, X))
    on = (r >= fan.r_in) & (r <= fan.R) & (psi >= 0) & (psi <= fan.spread)
    lum = fan.at(r, np.clip(psi, 0, fan.spread))
    t = fan.t_min + (1 - lum ** 0.9) * (fan.t_max - fan.t_min)

    # Lamellen-Fugen + Stäbe zum Drehpunkt
    seg = fan.spread / fan.n
    fuge = np.abs(((psi + seg / 2) % seg) - seg / 2) * np.pi / 180 * r   # Abstand zur nächsten Fuge in mm
    fuge_m = on & (fuge < 0.35) & (psi > 0.5) & (psi < fan.spread - 0.5)
    stab = (r < fan.r_in) & (r > 6) & (psi >= -1) & (psi <= fan.spread + 1) & (
        np.abs(((psi + seg / 2) % seg) - seg / 2) * np.pi / 180 * r < 3.2)
    nabe = r <= 6.5

    # Tageslicht: weiß, Relief nur als leichte Schattierung (Licht von oben links)
    gy, gx = np.gradient(np.where(on, t, fan.t_min))
    schatten = np.clip(1.0 + (gx - gy) * 5.5, 0.88, 1.06)
    tag = WEISS[None, None, :] * (schatten * (0.985 - 0.035 * (t - fan.t_min) / (fan.t_max - fan.t_min)))[..., None]
    # Gegenlicht: Durchlässigkeit wie in faecher.preview, warm getönt, leicht weicher Rand
    licht = np.exp(-(t - fan.t_min) * 1.25)
    nacht = WARM[None, None, :] * (0.06 + 0.94 * licht)[..., None]

    def rgba(farbe, stabfarbe, fugenfarbe):
        img = np.zeros((h, w, 4), np.float32)
        img[..., :3] = farbe
        img[..., 3] = on * 255.0
        img[fuge_m, :3] = fugenfarbe
        img[stab | nabe, :3] = stabfarbe
        img[stab | nabe, 3] = 255.0
        img[nabe & (r <= 3.0), :3] = (60, 60, 62)      # Schraube
        return Image.fromarray(np.clip(img, 0, 255).astype(np.uint8), "RGBA")

    a = rgba(tag, (226, 222, 214), (200, 196, 188))
    b = rgba(nacht, (40, 36, 32), (70, 60, 48))
    return a, b


def staender(w):
    """Einfacher Ständer unter dem Drehpunkt (dunkles PLA)."""
    s = Image.new("RGBA", (w, 120), (0, 0, 0, 0))
    d = ImageDraw.Draw(s)
    d.rounded_rectangle((w // 2 - 170, 20, w // 2 + 170, 110), 18, fill=(205, 201, 193, 255))
    d.rounded_rectangle((w // 2 - 120, 0, w // 2 + 120, 40), 10, fill=(215, 211, 203, 255))
    return s


def ease(x):
    x = min(max(x, 0.0), 1.0)
    return x * x * (3 - 2 * x)


def text_mittig(d, y, txt, f, fill):
    tw = d.textlength(txt, font=f)
    d.text(((W - tw) / 2, y), txt, font=f, fill=fill)


def render(photo, out, hook="Dein Foto.", akzent="Aus Licht.", unten="Personalisierter Lichtfächer", cta="Link in der Bio",
           lamellen=10, cover=None):
    tag, nacht = fan_layers(photo, lamellen)
    fw, fh = tag.size
    st = staender(fw)
    # Glow hinter dem Fächer (nur bei Licht)
    glow = Image.new("L", (W, H), 0)
    gd = ImageDraw.Draw(glow)
    cx, cy = W // 2, 860
    gd.ellipse((cx - 620, cy - 420, cx + 620, cy + 300), fill=120)
    glow = glow.filter(ImageFilter.GaussianBlur(160))
    glow_np = np.asarray(glow, np.float32)[..., None] / 255.0

    f_hook = font(FONT_SANS, 92, bold=True)
    f_akz = font(FONT_SERIF, 112)
    f_unten = font(FONT_SANS, 50, bold=True)
    f_cta = font(FONT_SANS, 38)

    proc = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
                             "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-preset", "medium",
                             "-crf", "20", "-movflags", "+faststart", out], stdin=subprocess.PIPE)
    n = int(DAUER * FPS)
    cover_frame = None
    for i in range(n):
        ts = i / FPS
        an = ease((ts - T_AN) / (T_VOLL - T_AN))
        if T_AN <= ts < T_AN + 0.25:                       # kurzes Flackern beim Einschalten
            an *= 0.55 + 0.45 * math.sin(ts * 90) ** 2
        bg = BG_TAG * (1 - an) + BG_NACHT * an
        frame = np.empty((H, W, 3), np.float32)
        frame[:] = bg
        frame += glow_np * np.array([255, 150, 70], np.float32) * 0.55 * an
        bild = Image.fromarray(np.clip(frame, 0, 255).astype(np.uint8))

        fan = Image.blend(tag, nacht, an) if 0 < an < 1 else (nacht if an >= 1 else tag)
        zoom = 1.0 + 0.05 * ts / DAUER                      # langsamer Zoom
        zw, zh = int(fw * zoom), int(fh * zoom)
        fz = fan.resize((zw, zh), Image.LANCZOS)
        x0, y0 = (W - zw) // 2, 900 - zh // 2
        stz = st.resize((int(st.width * zoom), int(st.height * zoom)), Image.LANCZOS)
        stz_dark = Image.blend(stz, Image.new("RGBA", stz.size, (34, 32, 30, 255)), an * 0.85)
        stz_dark.putalpha(stz.getchannel("A"))
        bild.paste(stz_dark, ((W - stz.width) // 2, y0 + zh - int(18 * zoom)), stz_dark)
        bild.paste(fz, (x0, y0), fz)

        d = ImageDraw.Draw(bild)
        a_hook = ease((ts - 0.3) / 0.5)
        if a_hook > 0:
            c = tuple(int(242 * a_hook + bg[k] * (1 - a_hook)) for k, _ in enumerate((0, 0, 0)))
            text_mittig(d, 230, hook, f_hook, c)
        a_akz = ease((ts - T_VOLL) / 0.6)
        if a_akz > 0:
            c = tuple(int(ORANGE[k] * a_akz + bg[k] * (1 - a_akz)) for k in range(3))
            text_mittig(d, 345, akzent, f_akz, c)
        a_unten = ease((ts - 5.2) / 0.6)
        if a_unten > 0:
            c = tuple(int(242 * a_unten + bg[k] * (1 - a_unten)) for k in range(3))
            text_mittig(d, 1470, unten, f_unten, c)
            c2 = tuple(int(150 * a_unten + bg[k] * (1 - a_unten)) for k in range(3))
            text_mittig(d, 1545, cta, f_cta, c2)
        # Einblenden aus Schwarz
        if ts < 0.35:
            bild = Image.blend(Image.new("RGB", (W, H), (0, 0, 0)), bild, ts / 0.35)
        if abs(ts - 6.5) < 0.5 / FPS:
            cover_frame = bild.copy()
        proc.stdin.write(bild.tobytes())
    proc.stdin.close()
    if proc.wait() != 0:
        raise RuntimeError("ffmpeg fehlgeschlagen")
    if cover and cover_frame is not None:
        cover_frame.save(cover, quality=90)
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("foto")
    ap.add_argument("out")
    ap.add_argument("--hook", default="Dein Foto.")
    ap.add_argument("--akzent", default="Aus Licht.")
    ap.add_argument("--unten", default="Personalisierter Lichtfächer")
    ap.add_argument("--cta", default="Link in der Bio")
    ap.add_argument("--lamellen", type=int, default=10)
    ap.add_argument("--cover")
    a = ap.parse_args()
    print(render(a.foto, a.out, a.hook, a.akzent, a.unten, a.cta, a.lamellen, a.cover))

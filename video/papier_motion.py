"""Motion Graphics im Papierwelt-Stil: alles gezeichnet und animiert, keine KI-Bilder, keine Bildkosten.
Beispiel (Robin 30.11.2026: „Motion Graphics zeigen“), noch nicht in der Pipeline. Aufruf: python -m video.papier_motion
"""
import math
import os
import random
import subprocess
import wave
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter

from video import looks as L

W, H, FPS = 1080, 1920, 30
NACHT, TIEF, KORALLE, DUNKELROT = (24, 32, 66), (15, 21, 46), (222, 72, 60), (168, 48, 46)
CREME, TEAL, GOLD, BLAU = (250, 242, 226), (84, 150, 156), (240, 192, 108), (66, 92, 148)
HAUT = [(242, 200, 168), (214, 160, 122), (150, 102, 74), (236, 188, 150), (190, 134, 98)]
HAAR = [(70, 42, 34), (190, 84, 46), (34, 30, 40), (222, 176, 98), (110, 64, 44)]
RAND = 60
HOCH = 120                             # Szenen sitzen so viel höher (unten liegt die YouTube-Leiste)
S = 3                                  # Zeichnen in dreifacher Größe, dann glätten
_korn = np.random.default_rng(3).normal(0, 1, (1200, 1200)).astype(np.float32)
_korn = (_korn + np.roll(_korn, 1, 0) + np.roll(_korn, 1, 1)) / 1.7


# ---------------------------------------------------------------- Bewegung
def klemm(x):
    return max(0.0, min(1.0, x))


def weich(x):
    x = klemm(x)
    return x * x * (3 - 2 * x)


def feder(x):
    """Schwingt leicht über das Ziel hinaus (wie aufklappendes Papier)."""
    x = klemm(x)
    return 1 + 2.2 * (x - 1) ** 3 + 1.2 * (x - 1) ** 2 if x < 1 else 1.0


def plopp(t, start, dauer=0.45):
    return max(0.0, feder((t - start) / dauer)) if t > start else 0.0


# ---------------------------------------------------------------- Papier
def blatt(b, h, farbe, zeichne, tiefe=1.0):
    """Ein Stück Papier: Form aus zeichne(draw, s), Faserstruktur, helle Kante und weicher Schatten."""
    bb, hh = int(b) + 2 * RAND, int(h) + 2 * RAND
    m = Image.new("L", (bb * S, hh * S), 0)
    zeichne(ImageDraw.Draw(m), lambda *p: [(v + RAND) * S for v in p])
    m = m.resize((bb, hh), Image.LANCZOS)
    k = np.tile(_korn, (hh // 1200 + 1, bb // 1200 + 1))[:hh, :bb, None]
    flaeche = np.clip(np.array(farbe, np.float32)[None, None] * (1 + 0.022 * k), 0, 255)
    kante = np.asarray(ImageChops.subtract(m, ImageChops.offset(m, 1, 2)), np.float32)[..., None] / 255
    flaeche = np.clip(flaeche + kante * 46, 0, 255).astype(np.uint8)
    papier = Image.fromarray(flaeche, "RGB").convert("RGBA")
    papier.putalpha(m)
    out = Image.new("RGBA", (bb, hh), (0, 0, 0, 0))
    for dx, dy, r, a in ((2, 4, 4, 0.34), (5, 15, 15, 0.42)):
        sch = Image.new("RGBA", (bb, hh), (5, 8, 22, 0))
        sch.putalpha(ImageChops.offset(m, int(dx * tiefe), int(dy * tiefe)).filter(ImageFilter.GaussianBlur(r * tiefe)).point(lambda v, aa=a: int(v * aa)))
        out.alpha_composite(sch)
    out.alpha_composite(papier)
    return out


def setze(fr, sp, x, y, gr=1.0, dreh=0.0, alpha=1.0, gx=1.0, gy=1.0):
    """Mittelpunkt des Blatts auf (x, y)."""
    if gr <= 0.02 or alpha <= 0.01 or gx * gr <= 0.02 or gy * gr <= 0.02:
        return
    if abs(gr * gx - 1) > 0.004 or abs(gr * gy - 1) > 0.004:
        sp = sp.resize((max(1, round(sp.width * gr * gx)), max(1, round(sp.height * gr * gy))), Image.BILINEAR)
    if abs(dreh) > 0.15:
        sp = sp.rotate(dreh, Image.BICUBIC, expand=True)
    if alpha < 0.99:
        sp = sp.copy()
        sp.putalpha(sp.split()[3].point(lambda v: int(v * alpha)))
    x0, y0 = round(x - sp.width / 2), round(y - sp.height / 2)
    if x0 >= fr.width or y0 >= fr.height or x0 + sp.width <= 0 or y0 + sp.height <= 0:
        return
    if x0 < 0 or y0 < 0:
        sp = sp.crop((max(0, -x0), max(0, -y0), sp.width, sp.height))
        x0, y0 = max(0, x0), max(0, y0)
    fr.alpha_composite(sp, (x0, y0))


def kurve(punkte, n=14, zu=True):
    """Weiche Kurve durch die Punkte (Catmull-Rom)."""
    out, p = [], list(punkte)
    k = len(p)
    for i in range(k if zu else k - 1):
        a, b, c, d = (p[(i + j) % k] if zu else p[min(max(i + j, 0), k - 1)] for j in (-1, 0, 1, 2))
        for s in range(n):
            t = s / n
            out.append(tuple(0.5 * (2 * b[q] + (c[q] - a[q]) * t + (2 * a[q] - 5 * b[q] + 4 * c[q] - d[q]) * t * t
                                    + (3 * b[q] - a[q] - 3 * c[q] + d[q]) * t ** 3) for q in (0, 1)))
    return out


def poly(d, s, pkt, fill=255):
    d.polygon([tuple(s(x, y)) for x, y in pkt], fill=fill)


def herzpunkte(r):
    pts = []
    for i in range(120):
        a = i / 120 * 2 * math.pi
        pts.append((r + r * math.sin(a) ** 3 * 0.98, r * 0.92 - r * (13 * math.cos(a) - 5 * math.cos(2 * a) - 2 * math.cos(3 * a) - math.cos(4 * a)) / 17))
    return pts


def sternpunkte(r, zacken=5, innen=0.46):
    return [(r + (r if i % 2 == 0 else r * innen) * math.cos(-math.pi / 2 + i * math.pi / zacken),
             r + (r if i % 2 == 0 else r * innen) * math.sin(-math.pi / 2 + i * math.pi / zacken)) for i in range(zacken * 2)]


@lru_cache(None)
def kreis(r, farbe, tiefe=1.0):
    return blatt(2 * r, 2 * r, farbe, lambda d, s: d.ellipse(s(0, 0, 2 * r, 2 * r), fill=255), tiefe)


@lru_cache(None)
def karte(b, h, farbe, rund=16, tiefe=1.0):
    return blatt(b, h, farbe, lambda d, s: d.rounded_rectangle(s(0, 0, b, h), rund * S, fill=255), tiefe)


@lru_cache(None)
def stern(r, farbe=GOLD):
    return blatt(2 * r, 2 * r, farbe, lambda d, s: poly(d, s, sternpunkte(r)), 0.6)


@lru_cache(None)
def herz(r, farbe):
    return blatt(2 * r, 2 * r, farbe, lambda d, s: poly(d, s, herzpunkte(r)))


@lru_cache(None)
def wolke(b, farbe):
    h = b * 0.42
    return blatt(b, h, farbe, lambda d, s: [d.rounded_rectangle(s(0, h * .52, b, h), h * .24 * S, fill=255), d.ellipse(s(b * .12, h * .2, b * .48, h * .98), fill=255),
                                            d.ellipse(s(b * .36, 0, b * .74, h * .9), fill=255), d.ellipse(s(b * .62, h * .3, b * .92, h * .98), fill=255)])


@lru_cache(None)
def welle(nr, farbe, hoehe):
    b = W + 260

    def z(d, s):
        pkt = [(0, hoehe)] + [(x, 46 + 34 * math.sin(x / 190 + nr * 1.9) + 14 * math.sin(x / 71 + nr)) for x in range(0, b + 12, 12)] + [(b, hoehe)]
        poly(d, s, pkt)
    return blatt(b, hoehe, farbe, z)


@lru_cache(None)
def text_blatt(text, groesse, farbe, papier=None, rand=(30, 16)):
    f = L._font(L.LOOKS["papierwelt"], groesse)
    b, h = f.getlength(text), groesse * 1.15
    if papier:
        im = karte(int(b + 2 * rand[0]), int(h + 2 * rand[1]), papier, 8).copy()
    else:
        im = Image.new("RGBA", (int(b) + 2 * RAND, int(h) + 2 * RAND), (0, 0, 0, 0))
    ImageDraw.Draw(im).text((im.width / 2, im.height / 2), text, font=f, fill=farbe, anchor="mm")
    return im


# ---------------------------------------------------------------- Figuren
FRISUREN = {
    "lang": lambda r: kurve([(r * .05, r * 2.05), (-r * .02, r * 1.0), (r * .25, r * .22), (r, -r * .12), (r * 1.75, r * .22), (r * 2.02, r), (r * 1.95, r * 2.05), (r * 1.6, r * 2.2), (r * .4, r * 2.2)]),
    "kurz": lambda r: kurve([(r * .0, r * 1.05), (r * .1, r * .35), (r * .6, -r * .12), (r * 1.4, -r * .14), (r * 1.92, r * .35), (r * 2.0, r * 1.05), (r * 1.5, r * .75), (r * .5, r * .75)]),
    "dutt": lambda r: kurve([(r * .0, r * 1.15), (r * .12, r * .3), (r * .7, r * .0), (r * .72, -r * .42), (r * 1.28, -r * .42), (r * 1.3, r * .0), (r * 1.88, r * .3), (r * 2.0, r * 1.15), (r * 1.0, r * .9)]),
}


@lru_cache(None)
def haare(r, art, farbe):
    return blatt(2 * r, 2.2 * r, farbe, lambda d, s: poly(d, s, FRISUREN[art](r)), 0.7)


@lru_cache(None)
def pony(r, farbe):
    return blatt(2 * r, r, farbe, lambda d, s: poly(d, s, kurve([(r * .12, r * .78), (r * .2, r * .3), (r * .75, r * .02), (r * 1.4, r * .05), (r * 1.85, r * .42), (r * 1.88, r * .82), (r * 1.4, r * .5), (r * .8, r * .42)])), 0.5)


def gesicht(fr, x, y, r, typ, augen="auf", mund="neutral", blick=(0, 0), rot=0.0, gr=1.0, dreh=0.0):
    """Papiergesicht. augen: zu/auf/weit, mund: neutral/lachen/oh/schief, rot = Wangenröte 0..1."""
    art = ("lang", "kurz", "dutt", "kurz", "lang")[typ % 5]
    lage = Image.new("RGBA", (int(4 * r), int(4.4 * r)), (0, 0, 0, 0))
    c = (lage.width / 2, lage.height / 2)
    hs = haare(r, art, HAAR[typ % 5])
    setze(lage, hs, c[0], c[1] + 0.1 * r if art != "kurz" else c[1] - 0.02 * r)
    setze(lage, kreis(int(r * .86), HAUT[typ % 5], 0.6), c[0], c[1] + r * .08)
    setze(lage, pony(r, HAAR[typ % 5]), c[0], c[1] - r * .52)
    if rot > 0:
        for sx in (-1, 1):
            setze(lage, kreis(max(6, int(r * .17)), (232, 108, 96), 0.2), c[0] + sx * r * .47, c[1] + r * .36, alpha=0.85 * rot)
    z = 4
    g = Image.new("RGBA", (lage.width * z, lage.height * z), (0, 0, 0, 0))
    d = ImageDraw.Draw(g)
    q = lambda dx, dy: ((c[0] + dx * r) * z, (c[1] + dy * r) * z)
    dunkel, dick = (*TIEF, 255), max(3, int(r * .055 * z))
    for sx in (-1, 1):
        ex, ey = q(sx * .32, .08)
        if augen == "zu":
            d.arc((ex - .15 * r * z, ey - .12 * r * z, ex + .15 * r * z, ey + .12 * r * z), 15, 165, fill=dunkel, width=dick)
        else:
            e = (.2 if augen == "weit" else .135) * r * z
            d.ellipse((ex - e, ey - e * 1.1, ex + e, ey + e * 1.1), fill=(255, 253, 247, 255), outline=dunkel, width=max(2, dick // 3))
            p = (.085 if augen == "weit" else .08) * r * z
            px, py = ex + blick[0] * (e - p) * .75, ey + blick[1] * (e - p) * .75
            d.ellipse((px - p, py - p, px + p, py + p), fill=dunkel)
            d.ellipse((px - p * .1, py - p * .75, px + p * .6, py - p * .05), fill=(255, 255, 255, 255))
            by = ey - (.36 if augen == "weit" else .27) * r * z
            d.line((ex - .16 * r * z, by - sx * .035 * r * z, ex + .16 * r * z, by + sx * .035 * r * z), fill=(*HAAR[typ % 5], 255), width=dick)
    mx, my = q(0, .5)
    if mund == "lachen":
        d.chord((mx - .26 * r * z, my - .24 * r * z, mx + .26 * r * z, my + .18 * r * z), 8, 172, fill=(*DUNKELROT, 255))
    elif mund == "oh":
        d.ellipse((mx - .1 * r * z, my - .1 * r * z, mx + .1 * r * z, my + .14 * r * z), fill=(*DUNKELROT, 255))
    elif mund == "schief":
        d.line([q(-.2, .52), q(-.08, .47), q(.06, .54), q(.2, .47)], fill=(*DUNKELROT, 255), width=dick, joint="curve")
    else:
        d.arc((mx - .17 * r * z, my - .14 * r * z, mx + .17 * r * z, my + .06 * r * z), 25, 155, fill=(*DUNKELROT, 255), width=dick)
    lage.alpha_composite(g.resize(lage.size, Image.LANCZOS))
    setze(fr, lage, x, y, gr, dreh)


def torte(fr, x, y, gr, dreh=0.0):
    lage = Image.new("RGBA", (420, 400), (0, 0, 0, 0))
    setze(lage, karte(190, 74, GOLD, 12, .5), 210, 262)
    setze(lage, karte(190, 26, CREME, 12, .4), 210, 224)
    setze(lage, karte(130, 58, KORALLE, 12, .5), 210, 186)
    setze(lage, karte(130, 20, CREME, 10, .4), 210, 158)
    setze(lage, karte(12, 46, TEAL, 5, .3), 210, 128)
    setze(lage, kreis(12, GOLD, .3), 210, 96, gx=.7)
    setze(fr, lage, x, y, gr, dreh)


def hintergrund(fr, t, mond=True):
    for i, (farbe, y) in enumerate((((31, 43, 84), 1180), ((38, 55, 100), 1390), ((29, 41, 80), 1590))):
        setze(fr, welle(i, farbe, 900), W / 2 + 60 * math.sin(t * (.22 + .07 * i) + i * 2), y + 450 + 8 * math.sin(t * .7 + i))


STERNE = [(random.Random(i).uniform(60, 1020), random.Random(i + 50).uniform(150, 1050), random.Random(i + 90).choice((11, 15, 20, 26))) for i in range(26)]


def sterne(fr, t, ab=0.0):
    for i, (x, y, r) in enumerate(STERNE):
        setze(fr, stern(r), x, y, plopp(t, ab + i * .045) * (1 + .12 * math.sin(t * 2.2 + i)), 10 * math.sin(t * .8 + i))


def mond(fr, x, y, gr=1.0, t=0.0):
    setze(fr, kreis(190, (48, 64, 112), .6), x, y, gr * (1.16 + .015 * math.sin(t)))
    setze(fr, kreis(168, (246, 224, 170)), x, y, gr)
    for dx, dy, r in ((-60, -42, 30), (52, 30, 40), (-22, 76, 20), (70, -70, 16)):
        setze(fr, kreis(r, (228, 200, 142), .25), x + dx * gr, y + dy * gr, gr)


# ---------------------------------------------------------------- Szenen: f(Bild, t seit Szenenbeginn, Dauer)
def sz_nacht(fr, t, T):
    auf = T * .52                                    # Augen springen auf
    sterne(fr, t + 1.2)
    mond(fr, 800 - 20 * weich(t / T), 1010 - 400 * weich((t + .6) / 1.8), 1.0, t)
    for i, (x, y, b, v) in enumerate(((210, 720, 300, 16), (860, 880, 360, -13))):
        setze(fr, wolke(b, ((92, 112, 166), (70, 90, 144))[i]), x + v * t, y)
    hintergrund(fr, t)
    ruck = 14 * math.exp(-5 * (t - auf)) * math.sin(38 * (t - auf)) if t > auf else 0
    y0 = 1120 + (4 * math.sin(t * 1.6) if t < auf else ruck)
    setze(fr, karte(860, 330, DUNKELROT, 60), 500, 1105)
    setze(fr, karte(430, 190, CREME, 80), 360, y0 - 30, dreh=3)
    wach = t > auf
    gesicht(fr, 360, y0 - 75, 128, 1, "weit" if wach else "zu", "oh" if wach else "neutral",
            (.9 * math.sin((t - auf) * 4.2), -.2) if wach else (0, 0), weich((t - auf - .3) / .6), 1 + .05 * (plopp(t, auf, .3) if wach else 0), -4)
    decke = blatt_decke()
    setze(fr, decke, 560, y0 + 160 + (0 if wach else 5 * math.sin(t * 1.6)))
    if wach:
        g = t - auf
        for i, (x, y, r) in enumerate(((500, 925, 16), (560, 865, 26))):
            setze(fr, kreis(r, CREME, .5), x, y, plopp(g, .08 + i * .1, .3))
        k = plopp(g, .28)
        setze(fr, wolke(430, CREME), 735, 735 + 8 * math.sin(t * 2), k * 1.06)
        torte(fr, 735, 738 + 8 * math.sin(t * 2), .62 * plopp(g, .5), 16 * math.sin(g * 3))


@lru_cache(None)
def blatt_decke():
    b, h = 900, 330
    return blatt(b, h, KORALLE, lambda d, s: poly(d, s, kurve([(0, 110), (60, 40), (220, 64), (380, 20), (560, 56), (740, 18), (880, 62), (900, 180), (880, h), (20, h)], 10)))


def sz_kalender(fr, t, T):
    sterne(fr, 9 + t)
    hintergrund(fr, t)
    k = plopp(t, -.1, .5)
    weg = weich((t - .25) / max(.6, T * .62))
    jahr_f = 2026 - 10 * weg
    for i in range(9):                               # abgerissene Seiten wirbeln weg
        st = .3 + i * max(.5, T * .6) / 9
        if t > st:
            f, r = t - st, random.Random(i)
            setze(fr, karte(150, 180, (CREME, (238, 226, 204), (226, 236, 238))[i % 3], 10, .7), 540 + r.uniform(-1, 1) * 620 * f, 860 - 330 * f + 620 * f * f, .9, r.uniform(-260, 260) * f, klemm(1.6 - f))
    setze(fr, karte(610, 600, (226, 214, 190), 34), 540, 884, k, -2.5)
    setze(fr, karte(610, 600, CREME, 34), 540, 870, k)
    setze(fr, karte(610, 150, KORALLE, 34, .5), 540, 645, k)
    for x in (390, 690):
        setze(fr, karte(30, 110, (52, 66, 112), 14, .6), x, 575, k)
    ganz, rest = int(math.floor(jahr_f)), jahr_f - math.floor(jahr_f)
    quetsch = abs(math.cos(math.pi * rest)) if 0 < weg < 1 else 1.0
    setze(fr, text_blatt(str(ganz if rest < .5 else ganz + 1), 220, NACHT), 540, 905, k, gy=max(.06, quetsch))
    setze(fr, text_blatt("10 Jahre", 92, KORALLE, CREME), 540, 1150 - 18 * (1 - plopp(t, T * .62)), plopp(t, T * .62), -3)


def sz_herz(fr, t, T):
    sterne(fr, 9 + t)
    hintergrund(fr, t)
    u = klemm(t / T)
    phase = t * 1.05 + 1.25 * t * t / (2 * max(T, .1))          # Takt wird schneller
    farben = [(104, 28, 40), (140, 38, 44), (176, 52, 50), (208, 66, 56), (232, 92, 74), (248, 136, 110)]
    ein = plopp(t, -.15, .5)
    for i, farbe in enumerate(farben):
        p = (phase - i * .045) % 1
        schlag = math.exp(-9 * p) + .55 * math.exp(-14 * abs(p - .24))
        setze(fr, herz(330 - i * 52, farbe), 540, 850 + i * 5, ein * (1 + (.05 + .07 * u) * schlag), 1.2 * math.sin(t * 3 + i))
    lage = Image.new("RGBA", (W * 2, 400), (0, 0, 0, 0))
    d, pkt = ImageDraw.Draw(lage), []
    bis = int(W * klemm(t / (T * .85)))
    for x in range(0, bis, 4):
        tx = T * .85 * x / W
        ph = (tx * 1.05 + 1.25 * tx * tx / (2 * max(T, .1))) % 1
        a = math.exp(-((ph - .12) / .022) ** 2) * 1.0 - .42 * math.exp(-((ph - .18) / .02) ** 2) + .16 * math.exp(-((ph - .42) / .05) ** 2)
        pkt.append((x * 2, 230 - a * 170))
    if len(pkt) > 1:
        d.line([(x, y + 10) for x, y in pkt], fill=(5, 8, 22, 120), width=18, joint="curve")
        d.line(pkt, fill=(*CREME, 255), width=13, joint="curve")
        d.ellipse((pkt[-1][0] - 20, pkt[-1][1] - 20, pkt[-1][0] + 20, pkt[-1][1] + 20), fill=(*KORALLE, 255))
    fr.alpha_composite(lage.resize((W, 200), Image.LANCZOS), (0, 1130))


PROFIL = [(250, 700), (262, 560), (170, 520), (70, 400), (52, 230), (130, 80), (300, 8), (480, 40), (590, 150), (612, 262), (640, 330), (694, 420), (640, 446), (650, 490),
          (628, 512), (640, 548), (600, 600), (500, 596), (470, 640), (478, 700)]


@lru_cache(None)
def kopf(farbe, schritt=0):
    def z(d, s):
        pts = kurve(PROFIL, 8)
        if schritt:
            cx, cy = 330, 280
            pts = [(cx + (x - cx) * (1 - .13 * schritt), cy + (y - cy) * (1 - .13 * schritt)) for x, y in pts if y < 590]
        poly(d, s, pts)
    return blatt(720, 720, farbe, z)


@lru_cache(None)
def zettel(art):
    """Kleine Erinnerung: Sonne, Blume oder Stern in ruhigen Farben, peinlicher Moment in Koralle."""
    farbe = {"sonne": (206, 226, 226), "blume": (190, 214, 222), "stern": (214, 222, 236), "rot": KORALLE}[art]
    im = karte(140, 150, farbe, 14, .8).copy()
    c = im.width / 2, im.height / 2
    if art == "sonne":
        for i in range(8):
            a = i * math.pi / 4
            setze(im, karte(12, 26, GOLD, 5, .2), c[0] + 48 * math.cos(a), c[1] + 48 * math.sin(a), 1, -math.degrees(a) + 90)
        setze(im, kreis(28, GOLD, .3), *c)
    elif art == "blume":
        for i in range(6):
            a = i * math.pi / 3
            setze(im, kreis(17, (236, 150, 140), .25), c[0] + 27 * math.cos(a), c[1] + 27 * math.sin(a))
        setze(im, kreis(16, GOLD, .25), *c)
    elif art == "stern":
        setze(im, stern(42), *c)
    else:
        torte(im, c[0], c[1] - 2, .5, -12)
    return im


def sz_kopf(fr, t, T):
    sterne(fr, 9 + t)
    hintergrund(fr, t)
    ein, wipp = plopp(t, -.15, .5), 5 * math.sin(t * 1.5)
    for i, farbe in enumerate(((236, 216, 186), BLAU, (46, 66, 118), (30, 42, 82))):
        setze(fr, kopf(farbe, i), 505, 900 + wipp + i * 2, ein)
    ziel = (448, 800 + wipp)
    for i in range(7):                               # schöne Erinnerungen ziehen durch und fallen wieder heraus
        st = .15 + i * T * .62 / 7
        u = (t - st) / 1.5
        if 0 < u < 1:
            art = ("sonne", "blume", "stern")[i % 3]
            if u < .45:
                a = weich(u / .45)
                x, y = 1150 + (ziel[0] - 1150) * a, 560 + 40 * (i % 3) + (ziel[1] - 560 - 40 * (i % 3)) * a - 120 * math.sin(math.pi * a)
            else:
                a = (u - .45) / .55
                x, y = ziel[0] - 620 * a, ziel[1] - 190 * math.sin(math.pi * min(1, a * 1.1)) + 420 * a * a
            setze(fr, zettel(art), x, y, .8, 200 * (u - .3) * (1 if i % 2 else -1), klemm((1 - u) * 5))
    st = T * .42                                     # der peinliche Moment bleibt kleben
    if t > st:
        a = weich((t - st) / .55)
        x, y = 1180 + (ziel[0] - 1180) * a, 500 + (ziel[1] - 500) * a - 200 * math.sin(math.pi * a)
        fest = plopp(t, st + .5, .4)
        puls = 1 + .05 * math.sin((t - st) * 7) * fest
        if fest > 0:
            for i in range(2):
                w = ((t - st) * .8 + i * .5) % 1
                setze(fr, kreis(130, KORALLE, .2), x, y, .75 + .75 * w, alpha=.36 * (1 - w))
        setze(fr, zettel("rot"), x, y, (1.0 + .5 * fest) * puls, 360 * (1 - a) - 6)
        if fest > 0:
            setze(fr, kreis(17, GOLD, .7), x + 4, y - 98 * puls, fest)


def sz_vergessen(fr, t, T):
    sterne(fr, 9 + t)
    hintergrund(fr, t)
    plaetze = [(220, 760), (540, 680), (860, 760), (370, 1060), (710, 1060)]
    for i, (x, y) in enumerate(plaetze):
        pl = T * .36 + i * T * .085
        ein = plopp(t, i * .08 - .1)
        weg = t > pl
        yy = y + 6 * math.sin(t * 2 + i) - (26 * math.sin(math.pi * klemm((t - pl) / .4)) if weg else 0)
        gesicht(fr, x, yy, 108, i, "zu" if pl < t < pl + .16 else "auf", "lachen" if weg else "neutral",
                (0, -1) if not weg else (.5 * math.sin(t * 2 + i), 0), .55 if weg else 0, ein, 5 * math.sin(t * 2.4 + i) if weg else 0)
        bx, by = x + 92, y - 148
        if not weg:
            wackel = 1 + (.06 * math.sin(t * 22) if t > pl - .35 else 0)
            setze(fr, kreis(13, CREME, .4), x + 62, y - 88, ein)
            setze(fr, kreis(58, KORALLE, .7), bx, by, plopp(t, .25 + i * .08) * wackel)
            torte(fr, bx, by, .3 * plopp(t, .3 + i * .08))
        else:
            f, r = t - pl, random.Random(i * 7)
            if f < .9:
                for j in range(12):
                    a, v = r.uniform(0, 6.28), r.uniform(160, 420)
                    farbe = (KORALLE, GOLD, CREME, TEAL)[j % 4]
                    setze(fr, karte(22, 14, farbe, 3, .3), bx + v * f * math.cos(a), by + v * f * math.sin(a) + 520 * f * f, 1, r.uniform(-600, 600) * f, klemm((.9 - f) * 3))


def sz_haus(fr, t, T):
    sterne(fr, 9 + t)
    mond(fr, 880, 545, .62, t)
    hintergrund(fr, t)
    ein = weich((t + .1) / .55)
    dy = 700 * (1 - ein)
    setze(fr, blatt_dach(), 520, 560 + dy)
    setze(fr, karte(720, 900, (52, 72, 124), 10), 520, 1030 + dy)
    r = random.Random(4)
    folge = list(range(9))
    r.shuffle(folge)
    for n, f in enumerate(folge):
        x, y = 300 + (f % 3) * 220, 730 + (f // 3) * 205 + dy
        an = .45 + n * max(.12, (T - 1.5) / 11)
        k = weich((t - an) / .18)
        setze(fr, karte(158, 158, CREME, 10, .6), x, y)
        setze(fr, karte(134, 134, (26, 36, 72), 6, .1), x, y)
        if k > 0:
            setze(fr, karte(134, 134, (250, 206, 120), 6, .1), x, y, alpha=k)
            fenster = Image.new("RGBA", (134, 134), (0, 0, 0, 0))
            gesicht(fenster, 67, 92 + 60 * (1 - plopp(t, an, .4)), 46, f, "weit", "schief" if f % 2 else "oh", (math.sin(t * 3 + f), -.3), 1)
            fr.alpha_composite(fenster, (round(x - 67), round(y - 67))) if 0 <= y - 67 < H - 134 else None
            b = plopp(t, an + .25)
            setze(fr, kreis(24, KORALLE, .5), x + 62, y - 62, b * (1 + .06 * math.sin(t * 4 + f)))
            setze(fr, text_blatt("!", 34, CREME), x + 62, y - 62, b)
    setze(fr, karte(150, 190, DUNKELROT, 40, .5), 520, 1383 + dy)


@lru_cache(None)
def blatt_dach():
    return blatt(840, 190, DUNKELROT, lambda d, s: poly(d, s, [(0, 190), (110, 0), (730, 0), (840, 190)]))


SZENEN = [sz_nacht, sz_kalender, sz_herz, sz_kopf, sz_vergessen, sz_haus]


@lru_cache(None)
def vorhang(farbe):
    return blatt(1500, 2300, farbe, lambda d, s: poly(d, s, [(90 + 60 * math.sin(y / 150) + 22 * math.sin(y / 47), y) for y in range(0, 2301, 12)]
                                                      + [(1410 + 60 * math.sin(y / 150 + 1), y) for y in range(2300, -1, -12)]))


def uebergang(fr, u):
    """Zwei Papierbögen wischen durchs Bild, bei u = 0.5 ist alles verdeckt."""
    for farbe, v in ((KORALLE, 0.0), (CREME, -.07)):
        x = W / 2 + (u - .5 + v * math.sin(math.pi * u)) * 2 * 1420
        setze(fr, vorhang(farbe), x, H / 2)


def rendere(worte, dauer, audio, titel, out):
    """worte: [(start, ende, wort)]. Jeder Satz steuert eine Szene, „Kennst du das?“ gehört zur ersten."""
    look = L.LOOKS["papierwelt"]
    starts, neu = [], True
    for s, _, w in worte:
        if neu:
            starts.append(s)
        neu = w[-1:] in ".!?"
    grenzen = [0.0] + [max(0.0, s - .12) for s in starts[2:]][: len(SZENEN) - 1] + [dauer]
    if len(grenzen) != len(SZENEN) + 1:
        raise RuntimeError(f"{len(grenzen) - 1} Abschnitte statt {len(SZENEN)}")
    print("Szenen ab:", [round(g, 1) for g in grenzen[:-1]])
    tit = L.titel_ebene(look, titel)
    subs = [(g, [L.untertitel(look, [w[2] for w in g], i) for i in range(len(g))]) for g in L.gruppen(worte)]
    sub_y = 1465                                      # unter der Grafik, über der YouTube-Leiste
    ff = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
                           "-i", str(audio), "-filter_complex", "[1:a]apad[a]", "-map", "0:v", "-map", "[a]", "-c:v", "libx264", "-preset", "medium",
                           "-crf", "19", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k", "-t", f"{dauer:.3f}", "-movflags", "+faststart", str(out)],
                          stdin=subprocess.PIPE)
    leer = Image.new("RGBA", (W, H + HOCH), (*TIEF, 255))
    try:
        for fi in range(int(dauer * FPS) + 1):
            ff.stdin.write(np.asarray(bild(fi / FPS, grenzen, tit, subs, sub_y, leer), np.uint8).tobytes())
    finally:
        ff.stdin.close()
        ff.wait()
    if ff.returncode:
        raise RuntimeError("Video konnte nicht geschrieben werden")
    return out


def bild(t, grenzen, tit, subs, sub_y, leer):
    dauer = grenzen[-1]
    si = max(i for i in range(len(SZENEN)) if t >= grenzen[i])
    fr = leer.copy()
    SZENEN[si](fr, t - grenzen[si], grenzen[si + 1] - grenzen[si])
    fr = fr.crop((0, HOCH, W, H + HOCH))
    for g in grenzen[1:-1]:
        u = (t - g) / .56 + .5
        if 0 < u < 1:
            uebergang(fr, u)
    if t < L.TITEL_SEK:
        k = L._weich((L.TITEL_SEK - t) / .4)
        fr.alpha_composite(tit if k >= 1 else Image.merge("RGBA", (*tit.split()[:3], tit.split()[3].point(lambda v: int(v * k)))))
    gi = max([i for i, (g, _) in enumerate(subs) if t >= g[0][0] - .04], default=0)
    g, ebenen = subs[gi]
    ende = min(g[-1][1] + .45, subs[gi + 1][0][0][0] if gi + 1 < len(subs) else dauer)
    if g[0][0] - .04 <= t < ende:
        lay = ebenen[max((i for i, w in enumerate(g) if t >= w[0] - .04), default=0)]
        k = L._weich((t - g[0][0] + .04) / .14)
        if k < 1:
            lay = lay.resize((int(lay.width * (.9 + .1 * k)), int(lay.height * (.9 + .1 * k))), Image.BILINEAR)
        fr.alpha_composite(lay, ((W - lay.width) // 2, sub_y - lay.height // 2))
    return fr.convert("RGB")


def main():
    from tts import stimme as St
    from tts.test_videos import PSY
    from video.look_beispiele import TITEL, hochladen
    from video.test_flux import AUDIO, ton, worte_zu
    wd = Path("output/papier_motion").resolve()
    wd.mkdir(parents=True, exist_ok=True)
    wav, pcm = ton(AUDIO, wd)
    out = rendere(worte_zu(PSY, pcm), len(pcm) / St.RATE + 0.8, wav, TITEL, wd / "motion.mp4")
    hochladen(out, f"papiermotion-{os.getenv('GITHUB_RUN_ID', 'lokal')}.mp4", "video/mp4")


if __name__ == "__main__":
    main()

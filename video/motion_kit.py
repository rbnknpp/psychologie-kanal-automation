"""Motion-Graphics-Baukasten im Papierwelt-Stil (Robin 30.11.2026: „bau den Baukasten für Motion Graphics“).

Jede Szene ist eine Funktion f(Bild, t, Dauer, p). p kommt aus dem Szenenplan (video/motion_plan.py) und ist dort schon geprüft.
Alles wird gezeichnet: keine KI-Bilder, keine Bildkosten. Noch NICHT in der täglichen Pipeline, Test: python -m video.test_motion
"""
import math
import os
import random
import subprocess
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from video import looks as L
from video import papier_motion as P
from video.papier_motion import (BLAU, CREME, DUNKELROT, GOLD, H, HOCH, KORALLE, NACHT, TEAL, TIEF, W, blatt, karte, klemm, kreis, kurve,
                                 plopp, poly, setze, text_blatt, weich)

FPS = 30
SUB_Y = 1465
MITTE = 1000                 # Mitte der Grafik in Zeichenkoordinaten (auf dem Bildschirm HOCH Pixel höher)
TITEL_TIEFER = 110           # solange der Titel steht, sitzt die Szene tiefer, danach fährt sie nach oben

# Himmel, drei Hügel von hinten nach vorn, Vorhang beim Szenenwechsel
PALETTEN = [
    (TIEF, (31, 43, 84), (38, 55, 100), (29, 41, 80), KORALLE),
    ((22, 62, 74), (36, 88, 98), (48, 108, 114), (32, 80, 90), GOLD),
    ((74, 36, 58), (104, 48, 66), (130, 60, 70), (92, 42, 62), TEAL),
    ((44, 46, 92), (62, 66, 122), (80, 86, 146), (56, 58, 110), (236, 150, 140)),
]
KLEIDUNG = [KORALLE, TEAL, GOLD, (236, 150, 140), (122, 168, 120), (150, 126, 190), (228, 214, 186), (96, 140, 196)]
# Haut, Haarfarbe, Frisur, Kleidung
PERSONEN = [(0, 1, "lang", 1), (1, 2, "kurz", 0), (2, 2, "dutt", 2), (3, 3, "kurz", 7), (4, 0, "lang", 3), (2, 2, "locken", 4), (0, 4, "dutt", 5), (1, 0, "kurz", 6)]
# Augen, Mund, Brauen (positiv = besorgt, negativ = verärgert), Wangenröte
MIMIK = {
    "neutral": ("auf", "strich", 0.0, 0.0),
    "freundlich": ("auf", "laecheln", 0.1, 0.25),
    "echtes_laecheln": ("lach", "lachen", 0.1, 0.8),
    "falsches_laecheln": ("auf", "zaehne", 0.0, 0.0),
    "ueberrascht": ("weit", "oh", 0.2, 0.2),
    "gespielt_ueberrascht": ("auf", "oh", 0.1, 0.0),
    "nachdenklich": ("schmal", "schief", 0.3, 0.0),
    "verlegen": ("auf", "schief", 0.7, 1.0),
    "traurig": ("schmal", "traurig", 1.0, 0.0),
    "veraergert": ("schmal", "traurig", -1.0, 0.3),
    "aengstlich": ("weit", "wellig", 1.0, 0.0),
    "entspannt": ("zu", "laecheln", 0.1, 0.3),
}
# Je Arm (links, rechts im Bild) Hand und Ellbogen relativ zum Halsansatz, in Körpereinheiten. Der Ellbogen ist fest vorgegeben,
# damit Arme beim Wechsel nie umspringen. Letzter Wert: Arme hinter dem Körper.
_RUHE = ((1.72, 4.0), (1.72, 2.35))


def _beide(hand, ellbogen, hinten=False):
    return ((-hand[0], hand[1]), (-ellbogen[0], ellbogen[1])), (hand, ellbogen), hinten


def _rechts(hand, ellbogen, links=None):
    return links or ((-_RUHE[0][0], _RUHE[0][1]), (-_RUHE[1][0], _RUHE[1][1])), (hand, ellbogen), False


POSEN = {
    "ruhig": _beide(*_RUHE),
    "offen": _beide((3.0, 1.55), (1.95, 2.3)),
    "verschraenkt": (((1.5, 1.8), (-1.45, 2.35)), ((-.8, 2.15), (1.45, 2.4)), False),
    "haende_versteckt": _beide((.45, 2.95), (1.95, 2.3), True),
    "hand_am_kinn": _rechts((.62, .25), (1.0, 2.0), ((.55, 2.35), (-1.45, 2.35))),
    "hand_am_hals": _rechts((.66, .8), (1.3, 2.35)),
    "hand_vor_mund": _rechts((.46, .12), (1.05, 2.0)),
    "hand_aufs_herz": _rechts((-.2, 1.5), (1.45, 2.3)),
    "haende_huefte": _beide((1.5, 2.95), (2.65, 1.95)),
    "winken": _rechts((2.6, -1.2), (2.7, .75)),
    "zeigen": _rechts((3.6, .95), (2.4, 1.75)),
    "ratlos": _beide((2.75, 1.0), (1.95, 2.1)),
}
ABSTAND = {"nah": 168, "normal": 238, "weit": 312}


# ---------------------------------------------------------------- Symbole
def _linie(d, s, pkt, dick):
    d.line([tuple(s(x, y)) for x, y in pkt], fill=255, width=int(dick * P.S), joint="curve")
    r = dick / 2
    for x, y in (pkt[0], pkt[-1]):
        d.ellipse(s(x - r, y - r, x + r, y + r), fill=255)


def _leer(g=300):
    return Image.new("RGBA", (g, g), (0, 0, 0, 0))


@lru_cache(None)
def handblatt(farbe, g=100):
    """Offene Hand, Finger zeigen nach oben. g = Höhe."""
    e = g / 100

    def z(d, s):
        for x, oben, b in ((22, 16, 15), (39, 4, 16), (57, 2, 16), (74, 12, 15)):
            d.rounded_rectangle(s((x - b / 2) * e, oben * e, (x + b / 2) * e, 70 * e), b / 2 * e * P.S, fill=255)
        d.rounded_rectangle(s(14 * e, 42 * e, 82 * e, 100 * e), 24 * e * P.S, fill=255)
        _linie(d, s, [(70 * e, 78 * e), (95 * e, 50 * e)], 17 * e)
    return blatt(100 * e, 100 * e, farbe, z, 0.5)


@lru_cache(None)
def symbol(name):
    """Kleines Papiersymbol, etwa 170 Pixel groß, auf einem Blatt mit 300 Pixeln."""
    im, c = _leer(), 150
    t = lambda sp, x=c, y=c, **k: setze(im, sp, x, y, **k)
    if name == "herz":
        t(P.herz(82, KORALLE))
    elif name == "stern":
        t(P.stern(92))
    elif name in ("uhr", "wecker"):
        t(kreis(84, TEAL)), t(kreis(68, CREME, .4))
        t(blatt(80, 90, NACHT, lambda d, s: [_linie(d, s, [(40, 62), (40, 18)], 9), _linie(d, s, [(40, 62), (68, 74)], 9)], .2), c, c - 17)
    elif name == "auge":
        t(blatt(180, 110, CREME, lambda d, s: poly(d, s, kurve([(0, 55), (45, 12), (90, 0), (135, 12), (180, 55), (135, 98), (90, 110), (45, 98)]))))
        t(kreis(40, TEAL, .3)), t(kreis(20, NACHT, .2)), t(kreis(8, CREME, .1), c + 9, c - 10)
    elif name == "hand":
        t(handblatt(P.HAUT[0], 170))
    elif name == "sprechblase":
        t(blatt(180, 150, CREME, lambda d, s: [d.rounded_rectangle(s(0, 0, 180, 112), 34 * P.S, fill=255), poly(d, s, [(40, 100), (96, 100), (44, 150)])]))
        for i in range(3):
            t(kreis(11, KORALLE, .2), c - 42 + 42 * i, c - 18)
    elif name == "geld":
        t(kreis(80, (214, 158, 66))), t(kreis(66, GOLD, .3)), t(text_blatt("€", 92, (150, 98, 34)))
    elif name == "handy":
        t(karte(104, 180, NACHT, 18)), t(karte(88, 142, (150, 206, 208), 8, .2), c, c - 6), t(kreis(7, CREME, .1), c, c + 78)
        t(P.herz(26, KORALLE), c, c - 10)
    elif name == "tasse":
        t(blatt(90, 90, KORALLE, lambda d, s: d.ellipse(s(8, 8, 82, 82), outline=255, width=16 * P.S)), c + 58, c - 4)
        t(blatt(128, 120, KORALLE, lambda d, s: d.rounded_rectangle(s(0, 0, 128, 120), 30 * P.S, fill=255)), c - 8, c + 4)
        t(blatt(128, 34, (250, 226, 206), lambda d, s: d.ellipse(s(0, 0, 128, 34), fill=255), .2), c - 8, c - 52)
        t(blatt(104, 22, (110, 70, 52), lambda d, s: d.ellipse(s(0, 0, 104, 22), fill=255), .1), c - 8, c - 51)
    elif name == "glas":
        t(blatt(104, 160, (198, 230, 234), lambda d, s: poly(d, s, [(0, 0), (104, 0), (88, 160), (16, 160)])))
        t(blatt(90, 104, (96, 168, 190), lambda d, s: poly(d, s, [(0, 0), (90, 0), (78, 104), (12, 104)]), .1), c, c + 22)
        t(karte(10, 90, (232, 248, 250), 5, .1), c - 28, c + 6)
    elif name == "teller":
        t(blatt(184, 104, CREME, lambda d, s: d.ellipse(s(0, 0, 184, 104), fill=255)))
        t(blatt(124, 64, (226, 236, 238), lambda d, s: d.ellipse(s(0, 0, 124, 64), fill=255), .3))
    elif name == "schloss":
        t(blatt(100, 100, (226, 216, 196), lambda d, s: d.arc(s(8, 8, 92, 120), 180, 360, fill=255, width=20 * P.S)), c, c - 42)
        t(karte(140, 108, GOLD, 18), c, c + 34), t(kreis(16, NACHT, .1), c, c + 26), t(karte(12, 34, NACHT, 5, .1), c, c + 44)
    elif name == "idee":
        t(kreis(64, GOLD), c, c - 22), t(karte(56, 44, (214, 222, 230), 10, .5), c, c + 58), t(karte(36, 16, BLAU, 6, .3), c, c + 86)
        t(kreis(18, (255, 238, 190), .1), c - 22, c - 44)
    elif name == "blitz":
        t(blatt(130, 180, GOLD, lambda d, s: poly(d, s, [(78, 0), (6, 104), (58, 104), (38, 180), (126, 66), (72, 66)])))
    elif name == "haken":
        t(kreis(84, (86, 164, 112)))
        t(blatt(110, 90, CREME, lambda d, s: _linie(d, s, [(12, 48), (42, 76), (98, 14)], 22), .3))
    elif name == "kreuz":
        t(kreis(84, KORALLE))
        t(blatt(90, 90, CREME, lambda d, s: [_linie(d, s, [(12, 12), (78, 78)], 22), _linie(d, s, [(78, 12), (12, 78)], 22)], .3))
    elif name in ("frage", "ausruf"):
        t(kreis(84, TEAL if name == "frage" else KORALLE)), t(text_blatt("?" if name == "frage" else "!", 130, CREME), c, c - 4)
    elif name == "lupe":
        t(blatt(80, 80, (150, 98, 62), lambda d, s: _linie(d, s, [(12, 12), (68, 68)], 24)), c + 54, c + 54)
        t(kreis(66, NACHT), c - 20, c - 20), t(kreis(50, (176, 220, 222), .2), c - 20, c - 20), t(kreis(13, CREME, .1), c - 40, c - 40)
    elif name == "sonne":
        for i in range(10):
            a = i * math.pi / 5
            t(karte(18, 40, GOLD, 8, .3), c + 76 * math.cos(a), c + 76 * math.sin(a), dreh=-math.degrees(a) + 90)
        t(kreis(52, (248, 208, 122), .6))
    elif name == "wolke":
        t(P.wolke(190, (214, 222, 236)))
    elif name == "tuer":
        t(karte(120, 180, (120, 74, 56), 10)), t(karte(96, 156, (176, 106, 74), 8, .3), c, c + 6), t(kreis(9, GOLD, .3), c + 32, c + 10)
    elif name == "ohr":
        t(blatt(120, 170, P.HAUT[0], lambda d, s: poly(d, s, kurve([(20, 80), (14, 30), (60, 0), (112, 30), (108, 90), (76, 130), (58, 168), (26, 150)]))))
        t(blatt(60, 90, (206, 148, 116), lambda d, s: d.arc(s(4, 4, 56, 80), 200, 80, fill=255, width=11 * P.S), .1), c + 2, c - 18)
    else:                                                        # „gehirn“ und alles Unbekannte
        def z(d, s):
            for x, y, r in ((45, 62, 40), (76, 38, 38), (116, 38, 38), (147, 62, 40), (40, 98, 34), (152, 98, 34), (70, 118, 34), (122, 118, 34), (96, 80, 52)):
                d.ellipse(s(x - r, y - r, x + r, y + r), fill=255)

        def furchen(d, s):
            d.line([tuple(s(96 + 5 * math.sin(y / 8), y)) for y in range(12, 146, 3)], fill=255, width=7 * P.S, joint="curve")
            for q in (-1, 1):
                for pkt in (((22, 42), (44, 52), (58, 38), (70, 48)), ((20, 84), (40, 74), (56, 88), (76, 78)), ((26, 116), (44, 108), (58, 120))):
                    d.line([tuple(s(96 + q * x, y)) for x, y in kurve(pkt, 10, False)], fill=255, width=6 * P.S, joint="curve")
        t(blatt(192, 156, (236, 150, 140), z)), t(blatt(192, 156, (190, 92, 96), furchen, .1))
    return im


SYMBOLE = ["herz", "stern", "uhr", "auge", "hand", "sprechblase", "geld", "handy", "schloss", "idee", "blitz", "haken", "kreuz",
           "frage", "ausruf", "lupe", "sonne", "wolke", "tuer", "ohr", "gehirn", "tasse", "glas", "teller"]
GEGENSTAENDE = ["tasse", "glas", "teller", "handy"]


# ---------------------------------------------------------------- Figuren
@lru_cache(None)
def _haare(r, art, farbe):
    """Haare hinter dem Kopf, Blattmitte = Kopfmitte + 0,1 r."""
    def z(d, s):
        if art == "lang":
            poly(d, s, kurve([(r * .12, r * 2.1), (-r * .06, r * 1.1), (r * .2, r * .25), (r, -r * .1), (r * 1.8, r * .25), (r * 2.06, r * 1.1), (r * 1.88, r * 2.1),
                              (r * 1.6, r * 2.2), (r * 1.5, r * 1.75), (r, r * 1.5), (r * .5, r * 1.75), (r * .4, r * 2.2)]))
        elif art == "locken":
            for i in range(11):
                w = math.pi * (.93 + i * 1.14 / 10)
                x, y = r + .92 * r * math.cos(w), r * .98 + .92 * r * math.sin(w)
                d.ellipse(s(x - .33 * r, y - .33 * r, x + .33 * r, y + .33 * r), fill=255)
            d.ellipse(s(.2 * r, .1 * r, 1.8 * r, 1.6 * r), fill=255)
        else:
            poly(d, s, P.FRISUREN["kurz"](r))
    return blatt(2 * r, 2.2 * r, farbe, z, 0.7)


@lru_cache(600)
def _kopf(person, r, mimik, zu, bx, by):
    """Kopf als fertiges Blatt (wird wiederverwendet). bx/by = Blickrichtung in Zehnteln."""
    haut, haar, frisur, _ = PERSONEN[person % len(PERSONEN)]
    augen, mund, braue, rot = MIMIK[mimik]
    if zu and augen != "lach":
        augen = "zu"
    lage = Image.new("RGBA", (int(4 * r), int(4.4 * r)), (0, 0, 0, 0))
    cx, cy = lage.width / 2, lage.height / 2
    if frisur == "dutt":
        setze(lage, kreis(int(r * .38), P.HAAR[haar], .6), cx, cy - r * 1.28)
    setze(lage, _haare(r, frisur, P.HAAR[haar]), cx, cy + (0.1 * r if frisur in ("lang", "locken") else -0.02 * r))
    for sx in (-1, 1):
        if frisur != "lang":
            setze(lage, kreis(int(r * .17), P.HAUT[haut], .4), cx + sx * r * .86, cy + r * .18)
    setze(lage, kreis(int(r * .86), P.HAUT[haut], 0.6), cx, cy + r * .08)
    if frisur != "locken":
        setze(lage, P.pony(r, P.HAAR[haar]), cx, cy - r * .52)
    if rot:
        for sx in (-1, 1):
            setze(lage, kreis(max(6, int(r * .17)), (232, 108, 96), 0.2), cx + sx * r * .5, cy + r * .36, alpha=.8 * rot)
    z = 4 if r < 150 else 3
    g = Image.new("RGBA", (lage.width * z, lage.height * z), (0, 0, 0, 0))
    d = ImageDraw.Draw(g)
    e = r * z

    def q(dx, dy):
        return (cx + dx * r) * z, (cy + dy * r) * z
    dunkel, lippe, dick = (*TIEF, 255), (*DUNKELROT, 255), max(3, int(r * .055 * z))
    for sx in (-1, 1):
        x, y = q(sx * .33, .08)
        if augen == "zu":
            d.arc((x - .15 * e, y - .12 * e, x + .15 * e, y + .12 * e), 15, 165, fill=dunkel, width=dick)
        elif augen == "lach":
            d.arc((x - .16 * e, y - .09 * e, x + .16 * e, y + .2 * e), 195, 345, fill=dunkel, width=dick)
            for k in (-.05, .04):                                # Lachfältchen außen
                ax, ay = q(sx * .56, .05 + k)
                d.line((ax, ay, ax + sx * .08 * e, ay + k * 1.2 * e), fill=(*P.HAAR[haar], 190), width=max(2, dick // 2))
        else:
            b = {"weit": .2, "auf": .15, "schmal": .145}[augen] * e
            hh = b * {"weit": 1.1, "auf": 1.08, "schmal": .62}[augen]
            d.ellipse((x - b, y - hh, x + b, y + hh), fill=(255, 253, 247, 255), outline=dunkel, width=max(2, dick // 3))
            pu = min(.088 * e, hh * .92)
            px, py = x + bx / 10 * (b - pu) * .85, y + by / 10 * max(0, hh - pu) * .85
            d.ellipse((px - pu, py - pu, px + pu, py + pu), fill=dunkel)
            d.ellipse((px - pu * .1, py - pu * .75, px + pu * .6, py - pu * .05), fill=(255, 255, 255, 255))
        hoch = .4 if augen == "weit" else .31
        (x1, y1), (x2, y2) = q(sx * .17, .08 - hoch - .09 * braue), q(sx * .5, .08 - hoch + .07 * braue)
        d.line((x1, y1, x2, y2), fill=(*P.HAAR[haar], 255), width=dick)
    mx, my = q(0, .5)
    if mund == "lachen":
        d.chord((mx - .28 * e, my - .26 * e, mx + .28 * e, my + .2 * e), 8, 172, fill=lippe)
        d.chord((mx - .22 * e, my - .09 * e, mx + .22 * e, my + .05 * e), 0, 180, fill=(255, 253, 247, 255))
    elif mund == "zaehne":                                       # breites Lächeln, die Augen machen nicht mit
        breit = [(-.3, -.1), (-.15, -.045), (0, -.03), (.15, -.045), (.3, -.1), (.2, .07), (0, .13), (-.2, .07)]
        form = [(mx + x * e, my + y * e) for x, y in kurve(breit, 8)]
        d.polygon(form, fill=(255, 253, 247, 255))
        d.line(form + form[:2], fill=lippe, width=max(3, dick * 2 // 3), joint="curve")
    elif mund == "oh":
        d.ellipse((mx - .1 * e, my - .1 * e, mx + .1 * e, my + .14 * e), fill=lippe)
    elif mund == "schief":
        d.line([q(-.19, .5), q(0, .52), q(.2, .44)], fill=lippe, width=dick, joint="curve")
    elif mund == "wellig":
        d.line([q(-.2 + i * .04, .5 + .035 * math.sin(i * 1.5)) for i in range(11)], fill=lippe, width=dick, joint="curve")
    elif mund == "strich":
        d.line((*q(-.15, .5), *q(.15, .5)), fill=lippe, width=dick)
    elif mund == "traurig":
        d.arc((mx - .18 * e, my - .02 * e, mx + .18 * e, my + .2 * e), 205, 335, fill=lippe, width=dick)
    else:
        d.arc((mx - .21 * e, my - .2 * e, mx + .21 * e, my + .08 * e), 25, 155, fill=lippe, width=dick)
    lage.alpha_composite(g.resize(lage.size, Image.LANCZOS))
    return lage


def kopf(fr, x, y, r, person, mimik, t=0.0, blick=(0.0, 0.0), gr=1.0, dreh=0.0):
    zu = (t + person * .77) % 3.1 < .12                          # alle blinzeln ab und zu, zeitversetzt
    setze(fr, _kopf(person % len(PERSONEN), int(r), mimik, zu, round(klemm((blick[0] + 1) / 2) * 20 - 10), round(klemm((blick[1] + 1) / 2) * 20 - 10)),
          x, y, gr, dreh)


@lru_cache(None)
def _rumpf(u, farbe):
    b, h = 3.2 * u, 11 * u
    return blatt(b, h, farbe, lambda d, s: poly(d, s, kurve([(.95 * u, 0), (.35 * u, .22 * u), (.06 * u, .8 * u), (.16 * u, 3 * u), (.05 * u, h), (b - .05 * u, h),
                                                             (b - .16 * u, 3 * u), (b - .06 * u, .8 * u), (b - .35 * u, .22 * u), (b - .95 * u, 0)], 8)))


def _dunkler(farbe, f=.86):
    return tuple(int(v * f) for v in farbe)


def _streifen(fr, ax, ay, bx, by, u, farbe):
    """Ein Armteil von a nach b, die Länge passt sich an."""
    dick, la = int(.74 * u), math.hypot(bx - ax, by - ay) + .52 * u
    voll = int(2.4 * u)
    sp = karte(voll, dick, farbe, dick // 2, .6)
    setze(fr, sp, (ax + bx) / 2, (ay + by) / 2, gx=la / voll, dreh=-math.degrees(math.atan2(by - ay, bx - ax)))


def _arm(fr, schulter, ellbogen, hand, u, farbe, haut, seite):
    _streifen(fr, *schulter, *ellbogen, u, farbe)
    _streifen(fr, *ellbogen, *hand, u, _dunkler(farbe, .94))
    w = math.atan2(hand[1] - ellbogen[1], hand[0] - ellbogen[0])
    sp = handblatt(haut, int(u)) if seite < 0 else _gespiegelt(haut, int(u))
    setze(fr, sp, hand[0] + .42 * u * math.cos(w), hand[1] + .42 * u * math.sin(w), dreh=-math.degrees(w) - 90)


@lru_cache(None)
def _gespiegelt(haut, g):
    return handblatt(haut, g).transpose(Image.FLIP_LEFT_RIGHT)


def _mix(a, b, k):
    return tuple(x + (y - x) * k for x, y in zip(a, b))


def figur(fr, x, y, u, person, mimik, pose, t, pose_zu=None, k=0.0, blick=(0.0, 0.0), neigung=0.0, hand_l=None, hand_r=None, rechts=True):
    """Halbkörper, (x, y) = Halsansatz, u = Körpereinheit. Von pose nach pose_zu mit k (0..1). hand_l/hand_r = festes Ziel im Bild."""
    haut, _, _, kl = PERSONEN[person % len(PERSONEN)]
    haut, farbe = P.HAUT[haut], KLEIDUNG[kl]
    a, b = POSEN[pose], POSEN[pose_zu or pose]
    atem = .05 * u * math.sin(t * 1.9 + person)
    y += atem
    name = (pose_zu or pose) if k > .5 else pose
    hoch = -.28 * u * ((1 - k) * (pose == "ratlos") + k * ((pose_zu or pose) == "ratlos"))
    arme = []
    for i, fest in enumerate((hand_l, hand_r)):
        (hx, hy), (ex, ey) = _mix(a[i][0], b[i][0], k), _mix(a[i][1], b[i][1], k)
        if name == "winken" and i == 1:
            hx += .5 * math.sin(t * 8)
        schulter = (x + (-1.2, 1.2)[i] * u, y + .62 * u + hoch)
        hand, ell = (x + hx * u, y + hy * u), (x + ex * u, y + ey * u)
        if fest:                                                 # Hand liegt an einem festen Punkt, der Ellbogen hängt darunter
            ziel = fest[:2]
            unten = max(.25, 1.75 - math.hypot(ziel[0] - schulter[0], ziel[1] - schulter[1]) / (2 * u)) * u
            hand = _mix(hand, ziel, fest[2])
            ell = _mix(ell, ((schulter[0] + ziel[0]) / 2, (schulter[1] + ziel[1]) / 2 + unten), fest[2])
        arme.append((schulter, ell, hand, (-1, 1)[i]))
    if not rechts:
        arme = arme[:1]
    hinten = b[2] if k > .5 else a[2]
    if hinten:
        for sch, ell, hand, seite in arme:
            _arm(fr, sch, ell, hand, u, _dunkler(farbe), haut, seite)
    setze(fr, karte(int(.8 * u), int(1.3 * u), _dunkler(haut, .9), int(.3 * u), .3), x, y - .05 * u)
    setze(fr, _rumpf(u, farbe), x, y + 5.6 * u + hoch * .4)
    kopf(fr, x + .25 * u * neigung, y - 1.28 * u, 1.22 * u, person, mimik, t, blick, 1.0, -6 * neigung)
    if not hinten:
        for sch, ell, hand, seite in arme:
            _arm(fr, sch, ell, hand, u, _dunkler(farbe, .93), haut, seite)


# ---------------------------------------------------------------- Bühne
def buehne(fr, t, nr):
    pal = PALETTEN[nr % len(PALETTEN)]
    deko = nr % 3
    if deko == 0:
        P.sterne(fr, 9 + t)
    elif deko == 1:
        P.mond(fr, 860, 520, .55, t)
        for i, (x, y, b) in enumerate(((190, 470, 300), (760, 760, 260))):
            setze(fr, P.wolke(b, tuple(min(255, v + 34) for v in pal[1])), x + (14, -11)[i] * t, y)
    else:
        for i in range(16):
            r = random.Random(i * 31 + nr)
            x, y = r.uniform(40, 1040), (r.uniform(150, 1250) + t * r.uniform(8, 26)) % 1250 + 60
            setze(fr, karte(26, 26, (GOLD, (236, 150, 140), CREME, TEAL)[i % 4], 6, .3), x + 18 * math.sin(t + i), y, .9, 40 * math.sin(t * .8 + i) + i * 20)
    for i, y in enumerate((1180, 1330)):
        setze(fr, P.welle(i, pal[1 + i], 900), W / 2 + 60 * math.sin(t * (.22 + .07 * i) + i * 2 + nr), y + 450 + 8 * math.sin(t * .7 + i))


def vordergrund(fr, t, nr, y=1400):
    setze(fr, P.welle(2, PALETTEN[nr % len(PALETTEN)][3], 900), W / 2 + 50 * math.sin(t * .3 + nr), y + 450)


def schild(fr, text, x, y, gr, dreh=-2.0, farbe=NACHT, papier=CREME, groesse=74, breite=900):
    """Papierschild mit Text, wird bei langen Wörtern kleiner."""
    if not text:
        return
    f = L._font(L.LOOKS["papierwelt"], groesse)
    while f.getlength(text) > breite - 60 and groesse > 36:
        groesse -= 4
        f = L._font(L.LOOKS["papierwelt"], groesse)
    setze(fr, text_blatt(text, groesse, farbe, papier), x, y, gr, dreh)


# ---------------------------------------------------------------- Szenen
def sz_haltung(fr, t, T, p):
    """Eine Person, Haltung und Mimik wechseln."""
    k, ein = weich((t - T * .38) / .6), weich((t + .15) / .5)
    figur(fr, 540, 900 + 500 * (1 - ein), 112, p["person"], p["mimik"][1 if k > .5 else 0], p["pose"][0], t, p["pose"][1], k,
          (.6 * math.sin(t * 1.1), 0), .6 * math.sin(t * .9))
    vordergrund(fr, t, p["nr"])
    schild(fr, p["text"], 540, 1350, plopp(t, T * .5))


def sz_gesicht(fr, t, T, p):
    """Ganz nah: Mimik wechselt, Lupe oder Symbol hebt etwas hervor."""
    k = t > T * .42
    ein = plopp(t, -.15, .5)
    ruck = 1 + .05 * math.exp(-6 * (t - T * .42)) * math.cos(26 * (t - T * .42)) if k else 1
    setze(fr, kreis(392, PALETTEN[(p["nr"] + 1) % len(PALETTEN)][2]), 540, MITTE - 30, ein)
    kopf(fr, 540, MITTE - 10, 292, p["person"], p["mimik"][1 if k else 0], t, (.7 * math.sin(t * 1.3), .2 * math.sin(t)), ein * ruck, 3 * math.sin(t * 1.1))
    if p["symbole"]:
        setze(fr, symbol(p["symbole"][0]), 862, 700 + 8 * math.sin(t * 2), .95 * plopp(t, T * .42), 8 * math.sin(t * 1.7))
    schild(fr, p["text"], 540, 1362, plopp(t, T * .5))


def sz_begegnung(fr, t, T, p):
    """Zwei Personen: Abstand ändert sich, Händedruck oder Hand auf der Schulter."""
    k = weich((t - T * .3) / max(.8, T * .22))
    halb = _mix((ABSTAND[p["abstand"][0]],), (ABSTAND[p["abstand"][1]],), k)[0]
    aktion = p["aktion"]
    if aktion == "handschlag":
        halb = 285
    elif aktion == "hand_auf_schulter":
        halb = 225
    ein = weich((t + .15) / .5)
    xl, xr, y, u = 540 - halb - 400 * (1 - ein), 540 + halb + 400 * (1 - ein), 930, 78
    ka = weich((t - T * .42) / .6)
    wipp = 14 * math.sin((t - T * .42) * 11) * math.exp(-.9 * max(0, t - T * .42 - .6)) if aktion == "handschlag" else 0
    hr = hl = None
    if aktion == "handschlag":
        hr, hl = (540 - 20, y + 2.05 * u + wipp, ka), (540 + 20, y + 2.05 * u + wipp, ka)
    elif aktion == "hand_auf_schulter":
        hr = (xr - 1.75 * u, y + .5 * u, ka)
    nach = k > .5 or ka > .6
    m = p["mimik"]
    pose = [q if q not in ("offen", "zeigen", "ratlos", "winken") else "ruhig" for q in p["pose"]]
    if aktion == "winken":
        pose[0] = "winken"
    figur(fr, xr, y, u, p["person2"], m[1] if nach else "neutral", pose[1], t, None, 0, (-.9, 0), .5 if nach and p["abstand"][1] != "nah" else -.2, hand_l=hl)
    figur(fr, xl, y, u, p["person"], m[0], pose[0], t + 1, None, 0, (.9, 0), .4, hand_r=hr)
    vordergrund(fr, t, p["nr"], 1330)
    pfeil = aktion == "keine" and p["abstand"][0] != p["abstand"][1]
    if pfeil:                                                   # Maßpfeil nur, wenn sich der Abstand wirklich ändert
        g = plopp(t, T * .3)
        br = int(2 * halb / 20) * 20
        setze(fr, _pfeil(max(120, br)), 540, 1345, g)
    schild(fr, p["text"], 540, 1425 if pfeil else 1345, plopp(t, T * .48), groesse=66)


@lru_cache(None)
def _pfeil(b):
    def z(d, s):
        d.rectangle(s(30, 24, b - 30, 36), fill=255)
        poly(d, s, [(0, 30), (44, 0), (44, 60)]), poly(d, s, [(b, 30), (b - 44, 0), (b - 44, 60)])
    return blatt(b, 60, CREME, z, .5)


def sz_gruppe(fr, t, T, p):
    """Fünf Personen; eine Reaktion breitet sich aus oder eine Person ist anders."""
    plaetze = [(540, 1040, 76), (170, 850, 54), (415, 820, 54), (665, 820, 54), (910, 850, 54)]
    for i in (1, 2, 3, 4, 0):                                    # hinten zuerst
        x, y, u = plaetze[i]
        st = T * .3 + i * T * .09
        um = t > st and (p["wer"] == "alle" or i == 0)
        hebt = 24 * math.sin(math.pi * klemm((t - st) / .4)) if um else 0
        ein = weich((t + .2 - i * .07) / .5)
        blick = (0, 0) if i == 0 or p["wer"] == "alle" or t < st else ((540 - x) / 320, .5)
        figur(fr, x, y - hebt + 600 * (1 - ein), u, p["person"] + i, p["mimik"][1 if um else 0], "ruhig", t + i, None, 0, blick, .4 * math.sin(t * 1.6 + i))
    vordergrund(fr, t, p["nr"], 1350)
    if p["wer"] == "eine":                                       # Symbol über der Person, um die es geht
        setze(fr, symbol((p["symbole"] or ["ausruf"])[0]), 540, 730 + 8 * math.sin(t * 2.4), .72 * plopp(t, T * .34), 6 * math.sin(t * 1.8))
    schild(fr, p["text"], 540, 1372, plopp(t, T * .55))


def sz_vergleich(fr, t, T, p):
    """Zwei Karten nebeneinander, am Ende Haken und Kreuz (wenn es eine richtige Seite gibt)."""
    for i, x in enumerate((292, 788)):
        ein = plopp(t, -.1 + i * T * .16, .5)
        hell = p["richtig"] in ("keins", ("links", "rechts")[i])
        fertig = t > T * .6
        gr = ein * (1 if not fertig else 1 + (.04 if hell and p["richtig"] != "keins" else 0) * plopp(t, T * .6))
        dy = 8 * math.sin(t * 1.6 + i * 2)
        setze(fr, karte(440, 640, (CREME, (226, 236, 238))[i], 34), x, MITTE - 20 + dy, gr, (-2, 2)[i])
        if p["art"] == "mimik":
            kopf(fr, x, MITTE - 90 + dy, 150, p["person"] if p["gleich"] else p["person"] + i * 3, p["mimik"][i], t, (.4 * math.sin(t + i), 0), gr, 2 * math.sin(t * 1.4 + i))
        else:
            setze(fr, symbol((p["symbole"] * 2)[i]), x, MITTE - 90 + dy, 1.35 * gr, 5 * math.sin(t * 1.5 + i))
        schild(fr, (p["punkte"] + ["", ""])[i], x, MITTE + 205 + dy, plopp(t, .3 + i * T * .16), 0, CREME, (KORALLE, BLAU)[i], 58, 420)
        if p["richtig"] != "keins":
            setze(fr, symbol("haken" if hell else "kreuz"), x + 150, MITTE - 318 + dy, .85 * plopp(t, T * .6 + i * .15), 6 * math.sin(t * 2))


def sz_zahl(fr, t, T, p):
    """Große Zahl zählt hoch, dahinter drehen sich Papierstrahlen."""
    setze(fr, _strahlen(PALETTEN[p["nr"] % len(PALETTEN)][2]), 540, MITTE - 40, plopp(t, -.15, .6), t * 9)
    setze(fr, kreis(318, CREME), 540, MITTE - 40, plopp(t, -.1, .5))
    u = 1 - (1 - klemm(t / min(1.6, T * .5))) ** 3
    wert, ziel = p["zahl"] * u, p["zahl"]
    if ziel == int(ziel):
        text = f"{round(wert):,}".replace(",", ".")
    else:
        text = f"{wert:.1f}".replace(".", ",")
    fest = t > min(1.6, T * .5)
    puls = 1 + (.1 * math.exp(-5 * (t - min(1.6, T * .5))) if fest else 0)
    groesse = 330 if len(text) <= 2 else 230 if len(text) <= 4 else 150
    setze(fr, _zahlblatt(text, groesse), 540, MITTE - (75 if p["einheit"] else 45), puls * plopp(t, 0, .4))
    schild(fr, p["einheit"], 540, MITTE + 125, plopp(t, .35), 0, KORALLE, (238, 226, 204), 76, 520)
    if fest:
        for j in range(14):
            r = random.Random(j + p["nr"])
            f = t - min(1.6, T * .5)
            a, v = r.uniform(0, 6.28), r.uniform(420, 900)
            if f < 1.1:
                setze(fr, karte(26, 16, (KORALLE, GOLD, CREME, TEAL)[j % 4], 3, .3), 540 + v * f * math.cos(a), MITTE - 40 + v * f * math.sin(a) + 500 * f * f,
                      1, r.uniform(-600, 600) * f, klemm((1.1 - f) * 3))
    schild(fr, p["text"], 540, 1362, plopp(t, T * .5))


@lru_cache(64)
def _zahlblatt(text, groesse):
    f = ImageFont.truetype(str(L.FONTS / "BricolageGrotesque-Bold.ttf"), groesse)
    x0, y0, x1, y1 = f.getbbox(text)
    im = Image.new("RGBA", (int(x1 - x0) + 20, int(y1 - y0) + 20), (0, 0, 0, 0))
    ImageDraw.Draw(im).text((10 - x0, 10 - y0), text, font=f, fill=NACHT)
    return im


@lru_cache(None)
def _strahlen(farbe):
    def z(d, s):
        for i in range(12):
            a = i * math.pi / 6
            poly(d, s, [(470, 470), (470 + 470 * math.cos(a), 470 + 470 * math.sin(a)), (470 + 470 * math.cos(a + .27), 470 + 470 * math.sin(a + .27))])
    return blatt(940, 940, farbe, z, .6)


def sz_uhr(fr, t, T, p):
    """Stoppuhr läuft, der Zeiger zieht ein Tortenstück auf."""
    ein, y = plopp(t, -.15, .5), MITTE - 30
    setze(fr, karte(84, 92, (214, 222, 230), 14), 540, y - 355, ein)
    setze(fr, karte(130, 44, KORALLE, 16, .5), 540, y - 400 + (12 if t < .25 else 0), ein)
    setze(fr, kreis(330, KORALLE), 540, y, ein)
    setze(fr, kreis(286, CREME, .5), 540, y, ein)
    anteil = weich(t / max(1.0, T * .75))
    if ein > .97:
        lay = Image.new("RGBA", (1040, 1040), (0, 0, 0, 0))
        ImageDraw.Draw(lay).pieslice((20, 20, 1020, 1020), -90, -90 + max(1, 359 * anteil), fill=(*GOLD, 235))
        setze(fr, lay.resize((520, 520), Image.LANCZOS), 540, y)
    for i in range(12):
        a = i * math.pi / 6
        setze(fr, karte(10, 34, NACHT, 4, .1), 540 + 252 * ein * math.cos(a), y + 252 * ein * math.sin(a), ein, 90 - math.degrees(a))
    a = -math.pi / 2 + 2 * math.pi * anteil
    setze(fr, karte(14, 230, NACHT, 6, .5), 540 + 100 * math.cos(a), y + 100 * math.sin(a), ein, 90 - math.degrees(a))
    setze(fr, kreis(26, KORALLE, .4), 540, y, ein)
    schild(fr, p["text"], 540, 1375, plopp(t, T * .4))


def sz_skala(fr, t, T, p):
    """Halbrunde Anzeige, der Zeiger wandert von einem Wert zum anderen."""
    ein, y = plopp(t, -.15, .5), 1120
    setze(fr, _halbkreis(430, CREME), 540, y - 215, ein)
    setze(fr, _bogen(), 540, y - 190, ein)
    v = p["wert"]
    k = weich((t - T * .22) / max(1.0, T * .4))
    w = v[0] + (v[1] - v[0]) * k + 1.2 * math.sin(t * 7) * (1 if k >= 1 else .4)
    a = math.pi + math.pi * klemm(w / 100)
    setze(fr, karte(20, 300, NACHT, 9, .6), 540 + 135 * math.cos(a), y + 135 * math.sin(a), ein, 90 - math.degrees(a))
    setze(fr, kreis(44, KORALLE, .6), 540, y, ein)
    if p["symbole"]:
        setze(fr, symbol(p["symbole"][0]), 540, 590 + 8 * math.sin(t * 2), 1.0 * plopp(t, .2), 5 * math.sin(t * 1.5))
    pk = p["punkte"] + ["", ""]
    schild(fr, pk[0], 265, y + 95, plopp(t, .25), -2, NACHT, (176, 212, 212), 54, 440)
    schild(fr, pk[1], 815, y + 95, plopp(t, .4), 2, CREME, KORALLE, 54, 440)
    schild(fr, p["text"], 540, 1378, plopp(t, T * .6))


@lru_cache(None)
def _halbkreis(r, farbe):
    return blatt(2 * r, r + 40, farbe, lambda d, s: [d.pieslice(s(0, 0, 2 * r, 2 * r), 180, 360, fill=255), d.rectangle(s(0, r - 1, 2 * r, r + 40), fill=255)])


@lru_cache(None)
def _bogen():
    lay = Image.new("RGBA", (780 * 3, 400 * 3), (0, 0, 0, 0))
    d = ImageDraw.Draw(lay)
    farben = [TEAL, (132, 176, 150), GOLD, (236, 140, 96), KORALLE]
    for i, f in enumerate(farben):
        d.arc((30, 30, 780 * 3 - 30, 780 * 3 - 30), 180 + 36 * i + 1, 180 + 36 * (i + 1) - 1, fill=(*f, 255), width=250)
    return lay.resize((780, 400), Image.LANCZOS)


def sz_liste(fr, t, T, p):
    """Zwei bis drei Karten klappen nacheinander auf, jede mit Symbol und kurzem Text."""
    n = len(p["punkte"])
    hoehe, start = 236, MITTE - 10 - (n - 1) * 118
    for i, text in enumerate(p["punkte"]):
        g = plopp(t, i * T * .24 - .05, .5)
        x = 540 + (900 if i % 2 else -900) * (1 - weich((t - i * T * .24 + .1) / .5))
        y = start + i * hoehe + 5 * math.sin(t * 1.5 + i)
        if g <= 0:
            continue
        setze(fr, karte(880, 196, (CREME, (226, 236, 238), (250, 228, 214))[i % 3], 28), x, y, 1, (-1.2, 1.2)[i % 2])
        setze(fr, kreis(84, PALETTEN[(p["nr"] + i) % len(PALETTEN)][2], .5), x - 320, y)
        setze(fr, symbol((p["symbole"] or ["stern"])[i % max(1, len(p["symbole"]))]), x - 320, y, .62 * g, 6 * math.sin(t * 2 + i))
        groesse = 70
        while L._font(L.LOOKS["papierwelt"], groesse).getlength(text) > 590 and groesse > 34:
            groesse -= 4
        setze(fr, text_blatt(text, groesse, NACHT), x + 100, y)
    schild(fr, p["text"], 540, 1400, plopp(t, n * T * .24), farbe=CREME, papier=KORALLE, groesse=62)


def sz_kopf(fr, t, T, p):
    """Kopf im Profil: Gedanken fliegen hinein, der letzte bleibt leuchtend hängen."""
    ein, wipp = plopp(t, -.15, .5), 5 * math.sin(t * 1.5)
    pal = PALETTEN[(p["nr"] + 1) % len(PALETTEN)]
    for i, farbe in enumerate(((236, 216, 186), pal[2], pal[1], pal[0])):
        setze(fr, P.kopf(farbe, i), 505, 985 + wipp + i * 2, ein)
    ziel, sym = (448, 885 + wipp), p["symbole"] or ["idee"]
    for i in range(6):
        u = (t - .1 - i * T * .5 / 6) / 1.3
        if 0 < u < 1 and len(sym) > 1:
            a = weich(u)
            y0 = 620 + 60 * (i % 3)
            setze(fr, symbol(sym[i % (len(sym) - 1)]), 1180 + (ziel[0] - 1180) * a, y0 + (ziel[1] - y0) * a - 120 * math.sin(math.pi * a),
                  .6 * (1 - .75 * klemm((u - .7) / .3)), 160 * (u - .5) * (1 if i % 2 else -1), klemm((1 - u) * 5))
    st = T * .45
    if t > st:
        fest = plopp(t, st, .5)
        for i in range(2):
            w = ((t - st) * .7 + i * .5) % 1
            setze(fr, kreis(120, GOLD, .2), *ziel, .7 + .8 * w, alpha=.34 * (1 - w))
        setze(fr, kreis(128, CREME, .6), *ziel, fest)
        setze(fr, symbol(sym[-1]), *ziel, fest * (1 + .05 * math.sin(t * 6)), 4 * math.sin(t * 2))
    schild(fr, p["text"], 540, 1395, plopp(t, T * .55))


def sz_herz(fr, t, T, p):
    """Papierherz schlägt, ruhiger oder schneller, mit passender Pulslinie."""
    f0, f1 = {"schneller": (1.0, 2.3), "langsamer": (2.1, .9), "ruhig": (1.0, 1.0)}[p["tempo"]]

    def phase(x):
        return f0 * x + (f1 - f0) * x * x / (2 * max(T, .1))
    ein = plopp(t, -.15, .5)
    for i, farbe in enumerate([(104, 28, 40), (140, 38, 44), (176, 52, 50), (208, 66, 56), (232, 92, 74), (248, 136, 110)]):
        q = (phase(t) - i * .045) % 1
        schlag = math.exp(-9 * q) + .55 * math.exp(-14 * abs(q - .24))
        setze(fr, P.herz(310 - i * 49, farbe), 540, 900 + i * 5, ein * (1 + .08 * schlag), 1.2 * math.sin(t * 3 + i))
    lage, pkt = Image.new("RGBA", (W * 2, 400), (0, 0, 0, 0)), []
    for x in range(0, int(W * klemm(t / (T * .85))), 4):
        ph = phase(T * .85 * x / W) % 1
        pkt.append((x * 2, 230 - 170 * (math.exp(-((ph - .12) / .022) ** 2) - .42 * math.exp(-((ph - .18) / .02) ** 2) + .16 * math.exp(-((ph - .42) / .05) ** 2))))
    if len(pkt) > 1:
        d = ImageDraw.Draw(lage)
        d.line([(x, y + 10) for x, y in pkt], fill=(5, 8, 22, 120), width=18, joint="curve")
        d.line(pkt, fill=(*CREME, 255), width=13, joint="curve")
        x, y = pkt[-1]
        d.ellipse((x - 20, y - 20, x + 20, y + 20), fill=(*GOLD, 255))
        fr.alpha_composite(lage.resize((W, 200), Image.LANCZOS), (0, 1130))
    schild(fr, p["text"], 540, 1400, plopp(t, T * .5))


def sz_tisch(fr, t, T, p):
    """Person am Tisch zieht einen Gegenstand zu sich (abstand -> nah) oder schiebt ihn weg (-> weit)."""
    u, x, ein = 100, 540, weich((t + .15) / .5)
    y = 780 + 400 * (1 - ein)
    k = weich((t - T * .34) / max(.8, T * .2))
    orte = {"nah": 0.0, "normal": .5, "weit": 1.0}
    o = orte[p["abstand"][0]] + (orte[p["abstand"][1]] - orte[p["abstand"][0]]) * k
    ox, oy, og = x + 10, 1110 + 150 * o + (y - 780), .72 + .2 * o
    figur(fr, x, y, u, p["person"], p["mimik"][1 if k > .5 else 0], "ruhig", t, None, 0, (.1, .9 if t > T * .2 else 0), 0, rechts=False)
    setze(fr, _tischplatte(), x, 1230 + (y - 780))
    setze(fr, symbol(p["gegenstand"]), ox, oy - 40, og)
    greift = weich((t - T * .12) / .5) * (1 - weich((t - T * .82) / .4))
    atem = .05 * u * math.sin(t * 1.9 + p["person"])
    schulter = (x + 1.2 * u, y + .62 * u + atem)
    hand = _mix((x + 2.0 * u, y + 3.55 * u), (ox + 105 * og, oy - 25), greift)
    ellbogen = ((schulter[0] + hand[0]) / 2 + .95 * u, (schulter[1] + hand[1]) / 2 + .1 * u)
    haut, _, _, kl = PERSONEN[p["person"] % len(PERSONEN)]
    _arm(fr, schulter, ellbogen, hand, u, _dunkler(KLEIDUNG[kl], .93), P.HAUT[haut], 1)
    vordergrund(fr, t, p["nr"], 1285)
    schild(fr, p["text"], 540, 1415, plopp(t, T * .5), groesse=66)


@lru_cache(None)
def _tischplatte():
    return blatt(1000, 330, (164, 104, 74), lambda d, s: poly(d, s, [(150, 0), (850, 0), (1000, 330), (0, 330)]))


def sz_kernaussage(fr, t, T, p):
    """Symbol groß, darunter die Aussage in Papierstreifen, Wort für Wort."""
    y = 830 if p["text"] else MITTE
    setze(fr, _strahlen(PALETTEN[p["nr"] % len(PALETTEN)][2]), 540, y, .72 * plopp(t, -.1, .6), -t * 7)
    setze(fr, kreis(196, CREME), 540, y, plopp(t, -.1, .5))
    setze(fr, symbol((p["symbole"] or ["idee"])[0]), 540, y + 5 * math.sin(t * 2), 1.5 * plopp(t, .05, .5), 5 * math.sin(t * 1.6))
    zeilen = L._umbruch(p["text"], L._font(L.LOOKS["papierwelt"], 88), 800)[:3] if p["text"] else []
    for i, z in enumerate(zeilen):
        letzte = i == len(zeilen) - 1
        schild(fr, z, 540 + (-18, 18)[i % 2], 1110 + i * 148, plopp(t, .3 + i * .3), (-1.6, 1.6)[i % 2], CREME if letzte else NACHT, KORALLE if letzte else CREME, 88)


SZENEN = {"haltung": sz_haltung, "gesicht": sz_gesicht, "begegnung": sz_begegnung, "gruppe": sz_gruppe, "vergleich": sz_vergleich, "zahl": sz_zahl,
          "uhr": sz_uhr, "skala": sz_skala, "liste": sz_liste, "kopf": sz_kopf, "herz": sz_herz, "tisch": sz_tisch,
          "kernaussage": sz_kernaussage}


# ---------------------------------------------------------------- Film
@lru_cache(None)
def _leinwand(nr):
    return Image.new("RGBA", (W, H + HOCH), (*PALETTEN[nr % len(PALETTEN)][0], 255))


def szenenbild(p, t, T, tiefer=0):
    """Ein Bild der Szene ohne Titel und Untertitel."""
    fr = _leinwand(p["nr"]).copy()
    buehne(fr, t + p["nr"] * 3, p["nr"])
    SZENEN[p["typ"]](fr, t, T, p)
    return fr.crop((0, HOCH - tiefer, W, H + HOCH - tiefer))


def _wechsel(fr, u, nr):
    """Papierbögen wischen durchs Bild, abwechselnd von links und rechts; bei u = 0.5 ist alles verdeckt."""
    richtung = 1 if nr % 2 else -1
    for farbe, v in ((PALETTEN[nr % len(PALETTEN)][4], 0.0), (CREME, -.07)):
        setze(fr, P.vorhang(farbe), W / 2 + richtung * (u - .5 + v * math.sin(math.pi * u)) * 2840, H / 2)


UEBERGAENGE = ["schieben", "zoom", "wisch", "kippen"]   # nur mit MOTION_UEBERGAENGE (Robin 21.12.2026: schönere, abwechselnde Übergänge)


def _uebergang(art, a, b, k, i):
    """a = alte Szene, b = neue Szene (RGBA, Bildschirmgröße), k = 0..1 (geglättet)."""
    if art == "schieben":                      # neue Szene schiebt die alte seitlich hinaus, abwechselnd links/rechts
        r = 1 if i % 2 else -1
        fr = Image.new("RGBA", (W, H))
        fr.alpha_composite(a, (int(-r * k * W), 0))
        fr.alpha_composite(b, (int(r * (1 - k) * W), 0))
        return fr
    if art == "zoom":                          # alte Szene zoomt weg und blendet aus, neue kommt leicht vergrößert herein
        za = a.resize((int(W * (1 + .18 * k)), int(H * (1 + .18 * k))), Image.BILINEAR)
        za = za.crop(((za.width - W) // 2, (za.height - H) // 2, (za.width - W) // 2 + W, (za.height - H) // 2 + H))
        s = 1.12 - .12 * k
        zb = b.resize((int(W * s), int(H * s)), Image.BILINEAR)
        zb = zb.crop(((zb.width - W) // 2, (zb.height - H) // 2, (zb.width - W) // 2 + W, (zb.height - H) // 2 + H))
        return Image.blend(za, zb, k)
    # kippen: wie ein Blatt, das umgelegt wird (alte Szene dreht und fällt, neue liegt darunter)
    fr = b.copy()
    if k < 1:
        g = a.rotate(-14 * k * (1 if i % 2 else -1), resample=Image.BICUBIC, center=(W // 2, H + 200))
        g = Image.merge("RGBA", (*g.split()[:3], g.split()[3].point(lambda v: int(v * (1 - k)))))
        fr.alpha_composite(g, (0, int(k * k * 500)))
    return fr


def rendere(szenen, worte, dauer, audio, titel, out):
    """szenen: geprüfter Plan mit „start“ je Szene, worte: [(start, ende, wort)]."""
    look = L.LOOKS["papierwelt"]
    grenzen = [s["start"] for s in szenen] + [dauer]
    tit = L.titel_ebene(look, titel)
    subs = [(g, [L.untertitel(look, [w[2] for w in g], i) for i in range(len(g))]) for g in L.gruppen(worte)]
    ff = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
                           "-i", str(audio), "-filter_complex", "[1:a]apad[a]", "-map", "0:v", "-map", "[a]", "-c:v", "libx264", "-preset", "medium",
                           "-crf", "19", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k", "-t", f"{dauer:.3f}", "-movflags", "+faststart", str(out)],
                          stdin=subprocess.PIPE)
    try:
        for fi in range(int(dauer * FPS) + 1):
            ff.stdin.write(np.asarray(_bild(fi / FPS, szenen, grenzen, tit, subs), np.uint8).tobytes())
    finally:
        ff.stdin.close()
        ff.wait()
    if ff.returncode:
        raise RuntimeError("Video konnte nicht geschrieben werden")
    return out


def _bild(t, szenen, grenzen, tit, subs):
    si = max(i for i in range(len(szenen)) if t >= grenzen[i])
    tiefer = round(TITEL_TIEFER * (1 - weich((t - L.TITEL_SEK + .5) / .8)))
    fr = szenenbild(szenen[si], t - grenzen[si], grenzen[si + 1] - grenzen[si], tiefer)
    for i, g in enumerate(grenzen[1:-1], 1):
        u = (t - g) / .56 + .5
        if 0 < u < 1:
            art = UEBERGAENGE[i % len(UEBERGAENGE)] if os.getenv("MOTION_UEBERGAENGE") else "wisch"
            if art == "wisch":
                _wechsel(fr, u, szenen[i]["nr"])
            else:
                a = szenenbild(szenen[i - 1], t - grenzen[i - 1], grenzen[i] - grenzen[i - 1], tiefer)
                b = szenenbild(szenen[i], max(0.0, t - grenzen[i]), grenzen[i + 1] - grenzen[i], tiefer)
                fr = _uebergang(art, a, b, weich(u), i)
    if t < L.TITEL_SEK:
        k = L._weich((L.TITEL_SEK - t) / .4)
        fr.alpha_composite(tit if k >= 1 else Image.merge("RGBA", (*tit.split()[:3], tit.split()[3].point(lambda v: int(v * k)))))
    gi = max([i for i, (g, _) in enumerate(subs) if t >= g[0][0] - .04], default=0)
    g, ebenen = subs[gi]
    ende = min(g[-1][1] + .45, subs[gi + 1][0][0][0] if gi + 1 < len(subs) else grenzen[-1])
    if g[0][0] - .04 <= t < ende:
        lay = ebenen[max((i for i, w in enumerate(g) if t >= w[0] - .04), default=0)]
        k = L._weich((t - g[0][0] + .04) / .14)
        if k < 1:
            lay = lay.resize((int(lay.width * (.9 + .1 * k)), int(lay.height * (.9 + .1 * k))), Image.BILINEAR)
        fr.alpha_composite(lay, ((W - lay.width) // 2, SUB_Y - lay.height // 2))
    return fr.convert("RGB")


def baue_short(script_worte, dauer, audio, titel, ordner):
    """Wie looks.baue_short, nur gezeichnet statt mit KI-Bildern. script_worte = [{"text","start","end"}].
    None = kein brauchbarer Szenenplan (Aufrufer nimmt den Ersatz)."""
    from video import motion_plan
    worte = [(w["start"], w["end"], w["text"]) for w in script_worte]
    szenen = motion_plan.plane(worte, dauer)
    if not szenen:
        return None
    ordner = Path(ordner)
    video = rendere(szenen, worte, dauer, audio, titel, ordner / "short.mp4")
    T = (szenen[1]["start"] if len(szenen) > 1 else dauer)
    bild = szenenbild(szenen[0], T * .8, T, TITEL_TIEFER).convert("RGB")
    L.titelbild("papierwelt", bild, titel, ordner / "cover.jpg")
    return video, L.vorschau_quer("papierwelt", bild, titel, ordner / "thumbnail.jpg")

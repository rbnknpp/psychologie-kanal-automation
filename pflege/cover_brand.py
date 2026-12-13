"""Marke „Pflege mit Plan“ – wechselnde Reel-Cover (Robin 13.12.2026: „gleich aussehende Cover sehen schrecklich aus“).

Vier Layouts, die sich von Reel zu Reel abwechseln. Das Layout richtet sich nach dem Inhalt:
  zahl      – Titel enthält Betrag, Datum oder Prozent → riesige Zahl als Blickfang (Geld & Fristen)
  lernkarte – Azubi-Reihe → Karteikarte „Prüfungswissen“ mit Figur im Kreis
  vollbild  – Figur bildfüllend, Schlagzeile weiß mit farbigem Merkwort
  split     – Figur oben schräg angeschnitten, Farbfläche mit Schlagzeile unten
Alles Wichtige liegt im mittleren 3:4-Bereich (y 240–1680), den Instagram im Profilraster zeigt.

Aufruf: brand_cover(data, figur_bild, n)  → RGBA-Bild 1080x1920
"""
import re
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

W, H = 1080, 1920
HERE = Path(__file__).resolve().parent
FONT = HERE / "fonts" / "Inter.ttf"

# Markenfarben
WALD = (31, 95, 74)        # Hauptfarbe: Vertrauen
WALD_D = (19, 58, 45)
SALBEI = (220, 235, 227)
CREME = (247, 242, 234)
APRIKOSE = (232, 128, 64)  # Akzent: Achtung, Frist, Geld
TINTE = (28, 31, 30)
WEISS = (255, 255, 255)
GRAU = (110, 116, 112)

# Reihen: Name auf dem Cover + Farbe
SERIEN = {
    "azubi": ("PRÜFUNGSWISSEN", (31, 128, 110)),
    "geld": ("GELD & FRISTEN", APRIKOSE),
    "angehoerige": ("PFLEGE ZU HAUSE", WALD),
    "news": ("PFLEGE-NEWS", (194, 69, 61)),
}
ZAHL_RX = re.compile(r"(\d{1,2}\.\s?\d{1,2}\.|\d[\d.,]*\s?(?:€|Euro|%|Prozent)|\d{2,}\s?Tage|\d+\s?Std)", re.I)
GELD_RX = re.compile(r"€|euro|zuschuss|geld|frist|antrag|betrag|kasse zahlt|rente|steuer|pauschbetrag|entlastungsbetrag", re.I)

_fc = {}


def font(size, weight="ExtraBold"):
    key = (size, weight)
    if key not in _fc:
        try:
            f = ImageFont.truetype(str(FONT), size)
            try:
                f.set_variation_by_name(weight)
            except Exception:  # noqa: BLE001
                pass
        except OSError:
            f = ImageFont.truetype("/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf", size)
        _fc[key] = f
    return _fc[key]


def tw(d, t, f):
    b = d.textbbox((0, 0), t, font=f)
    return b[2] - b[0]


def wrap(d, text, f, maxw):
    out, cur = [], ""
    for w in text.split():
        t = (cur + " " + w).strip()
        if tw(d, t, f) <= maxw or not cur:
            cur = t
        else:
            out.append(cur)
            cur = w
    if cur:
        out.append(cur)
    return out


def fit(d, text, maxw, start, stop, max_lines):
    size = start
    while True:
        f = font(size)
        lines = wrap(d, text, f, maxw)
        longest = max((tw(d, w, f) for w in text.split()), default=0) + 64
        if (len(lines) <= max_lines and longest <= maxw) or size <= stop:
            return f, lines[:max_lines + 1], size
        size -= 4


def serie(data):
    reihe = (data.get("_reihe") or "").lower()
    text = " ".join(str(data.get(k) or "") for k in ("thema", "titel", "unter", "cover"))
    if reihe == "azubi":
        return "azubi"
    if reihe == "news" and not GELD_RX.search(text):
        return "news"
    if GELD_RX.search(text):
        return "geld"
    return "angehoerige"


def headline(data):
    t = (data.get("cover") or data.get("titel") or data.get("thema") or "").strip()
    return re.sub(r"[\[\]]", "", t).rstrip(".!")


def merkwort(lines):
    """Längstes Wort der Schlagzeile wird farbig hinterlegt (ruhiger Blickfang)."""
    words = [w for ln in lines for w in ln.split()]
    cands = [w.strip(",.:;?!") for w in words if len(w.strip(",.:;?!")) >= 5]
    return max(cands, key=len) if cands else None


def draw_headline(d, lines, f, x, y, fill, mark=None, mark_fill=APRIKOSE, mark_ink=WEISS, lh=1.12, center=False):
    size = f.size
    for ln in lines:
        lw = tw(d, ln, f)
        cx = (W - lw) / 2 if center else x
        if mark and mark in ln:
            pre = ln[:ln.index(mark)]
            post = ln[ln.index(mark) + len(mark):]
            mx = cx + tw(d, pre, f) + (12 if pre else 0)
            mw = tw(d, mark, f)
            d.rounded_rectangle((mx - 14, y + size * 0.08, mx + mw + 14, y + size * 1.12), 14, fill=mark_fill)
            d.text((cx, y), pre, font=f, fill=fill)
            d.text((mx, y), mark, font=f, fill=mark_ink)
            d.text((mx + mw + (12 if post.startswith(" ") else 0), y), post, font=f, fill=fill)
        else:
            d.text((cx, y), ln, font=f, fill=fill)
        y += int(size * lh)
    return y


def pill(d, text, x, y, bg, fg=WEISS, size=36, center=False):
    f = font(size)
    w = tw(d, text, f) + 56
    if center:
        x = (W - w) / 2
    d.rounded_rectangle((x, y, x + w, y + size + 34), (size + 34) // 2, fill=bg)
    d.text((x + 28, y + 14), text, font=f, fill=fg)
    return x + w


def signet(fr, x, y, s=64, col=WALD, bg=WEISS):
    """Bildmarke: Häkchen, dessen Bogen ein Herz andeutet („mit Plan“ + „Pflege“)."""
    k = 4
    lay = Image.new("RGBA", (s * k, s * k), (0, 0, 0, 0))
    d = ImageDraw.Draw(lay)
    d.ellipse((0, 0, s * k - 1, s * k - 1), fill=bg)
    S = s * k
    pts = [(0.27 * S, 0.52 * S), (0.44 * S, 0.68 * S), (0.74 * S, 0.33 * S)]
    d.line(pts, fill=col, width=int(0.11 * S), joint="curve")
    r = 0.055 * S
    for px, py in (pts[0], pts[2]):
        d.ellipse((px - r, py - r, px + r, py + r), fill=col)
    d.ellipse((0.62 * S, 0.17 * S, 0.80 * S, 0.35 * S), fill=col)  # Herz-Bogen am Häkchen-Ende
    fr.alpha_composite(lay.resize((s, s), Image.LANCZOS), (int(x), int(y)))


def marke(fr, x, y, col=WALD, ink=TINTE, bg=WEISS):
    d = ImageDraw.Draw(fr)
    signet(fr, x, y - 6, 58, col=col, bg=bg)
    d.text((x + 74, y + 4), "pflege mit plan", font=font(36), fill=ink)


def cover_fill(img, w, h, focus_y=0.3):
    s = max(w / img.width, h / img.height)
    im = img.resize((int(img.width * s) + 1, int(img.height * s) + 1), Image.LANCZOS)
    top = int(max(0, min(im.height - h, im.height * focus_y - h * 0.3)))
    left = (im.width - w) // 2
    return im.crop((left, top, left + w, top + h))


def circle(img, d_px, ring=WEISS, ring_w=14):
    sq = cover_fill(img, d_px, d_px, focus_y=0.28).convert("RGBA")
    m = Image.new("L", (d_px * 4, d_px * 4), 0)
    ImageDraw.Draw(m).ellipse((0, 0, d_px * 4 - 1, d_px * 4 - 1), fill=255)
    sq.putalpha(m.resize((d_px, d_px), Image.LANCZOS))
    out = Image.new("RGBA", (d_px + 2 * ring_w, d_px + 2 * ring_w), (0, 0, 0, 0))
    ImageDraw.Draw(out).ellipse((0, 0, out.width - 1, out.height - 1), fill=ring)
    out.alpha_composite(sq, (ring_w, ring_w))
    return out


def shadow(fr, box, r=40, alpha=70, off=14):
    sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(sh).rounded_rectangle((box[0], box[1] + off, box[2], box[3] + off), r, fill=(0, 0, 0, alpha))
    fr.alpha_composite(sh.filter(ImageFilter.GaussianBlur(24)))


# ---------------------------------------------------------------- Layouts
def lay_vollbild(data, img, ser):
    label, col = SERIEN[ser]
    fr = Image.new("RGBA", (W, H), WALD_D + (255,))
    if img is not None:
        fr.paste(cover_fill(img, W, H, 0.22), (0, 0))
    g = Image.new("L", (1, H))
    for y in range(H):
        g.putpixel((0, y), int(max(0, min(235, (y - 820) / 700 * 235))))
    dark = Image.new("RGBA", (W, H), (12, 30, 24, 255))
    dark.putalpha(g.resize((W, H)))
    fr.alpha_composite(dark)
    d = ImageDraw.Draw(fr)
    pill(d, label, 80, 290, col)
    f, lines, _ = fit(d, headline(data), W - 200, 112, 60, 3)
    y = 1600 - int(f.size * 1.12) * len(lines)
    draw_headline(d, lines, f, 80, y, WEISS, mark=merkwort(lines), mark_fill=col if ser != "news" else APRIKOSE)
    marke(fr, 80, 1700, col=WALD, ink=WEISS, bg=WEISS)
    return fr


def lay_split(data, img, ser):
    label, col = SERIEN[ser]
    fr = Image.new("RGBA", (W, H), col + (255,))
    if img is not None:
        photo = cover_fill(img, W, 1180, 0.2).convert("RGBA")
        m = Image.new("L", (W, 1180), 0)
        ImageDraw.Draw(m).polygon([(0, 0), (W, 0), (W, 1000), (0, 1180)], fill=255)
        fr.paste(photo, (0, 0), m)
    d = ImageDraw.Draw(fr)
    pill(d, label, 80, 1060, WEISS, fg=col)
    f, lines, _ = fit(d, headline(data), W - 200, 104, 60, 3)
    draw_headline(d, lines, f, 80, 1170, WEISS, mark=merkwort(lines), mark_fill=TINTE if ser != "geld" else WALD_D)
    marke(fr, 80, 1610, col=col, ink=WEISS, bg=WEISS)
    return fr


def lay_zahl(data, img, ser):
    label, col = SERIEN[ser]
    text = " ".join(str(data.get(k) or "") for k in ("cover", "titel", "thema", "unter"))
    m = ZAHL_RX.search(text)
    zahl = re.sub(r"\s+", " ", m.group(1)).replace("Euro", "€").replace("Prozent", "%").strip() if m else "!"
    fr = Image.new("RGBA", (W, H), CREME + (255,))
    d = ImageDraw.Draw(fr)
    d.rectangle((0, 0, W, 980), fill=col)
    pill(d, label, 80, 290, WEISS, fg=col)
    zf, _, _ = fit(d, zahl, W - 420, 300, 120, 1)
    d.text((80, 400), zahl, font=zf, fill=WEISS)
    if img is not None:
        c = circle(img, 330)
        fr.alpha_composite(c, (W - c.width - 60, 760))
    f, lines, _ = fit(d, headline(data), W - 200, 96, 66, 3)
    draw_headline(d, lines, f, 80, 1170, TINTE, mark=merkwort(lines), mark_fill=col)
    marke(fr, 80, 1610, col=WEISS, bg=WALD)
    return fr


def lay_lernkarte(data, img, ser):
    label, col = SERIEN[ser]
    fr = Image.new("RGBA", (W, H), SALBEI + (255,))
    d = ImageDraw.Draw(fr)
    for y in range(0, H, 54):  # Karopapier
        d.line((0, y, W, y), fill=(205, 224, 214), width=2)
    for x in range(0, W, 54):
        d.line((x, 0, x, H), fill=(205, 224, 214), width=2)
    card = (70, 360, W - 70, 1580)
    shadow(fr, card)
    d.rounded_rectangle(card, 44, fill=WEISS)
    d.rounded_rectangle((card[0], card[1], card[2], card[1] + 26), 12, fill=col)
    pill(d, label, 120, 300, col)
    f, lines, _ = fit(d, headline(data), W - 250, 118, 64, 4)
    y = draw_headline(d, lines, f, 130, 440, TINTE, mark=merkwort(lines), mark_fill=col)
    unter = (data.get("unter") or "").strip()
    if unter:
        fu = font(46, "SemiBold")
        for ln in wrap(d, unter, fu, W - 280)[:2]:
            d.text((130, y + 16), ln, font=fu, fill=GRAU)
            y += 60
    if img is not None:
        c = circle(img, 470, ring=SALBEI, ring_w=12)
        fr.alpha_composite(c, ((W - c.width) // 2, max(y + 50, 1520 - c.height)))
    marke(fr, 80, 1650, col=WEISS, bg=WALD)
    return fr


LAYOUTS = {"vollbild": lay_vollbild, "split": lay_split, "zahl": lay_zahl, "lernkarte": lay_lernkarte}


def waehle_layout(data, ser, n):
    text = " ".join(str(data.get(k) or "") for k in ("cover", "titel", "thema"))
    if ser == "azubi":
        return ["lernkarte", "vollbild", "lernkarte", "split"][n % 4]
    if ZAHL_RX.search(text) and n % 3 != 2:
        return "zahl"
    return ["vollbild", "split"][n % 2]


def brand_cover(data, img, n=0, layout=None):
    ser = serie(data)
    lay = layout or waehle_layout(data, ser, int(n or 0))
    return LAYOUTS[lay](data, img.convert("RGB") if img is not None else None, ser)

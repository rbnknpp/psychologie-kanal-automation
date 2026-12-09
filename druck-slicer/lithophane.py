#!/usr/bin/env python3
"""Lithophanien aus Fotos (Agent-HQ, 03.12.2026) – eigene Geometrie, keine fremden Modelle.

Produkte (typ):
  rahmen      Fotolicht flach (150 × 100 mm, Hoch- oder Querformat nach Foto) + Ständer mit Mulde für ein LED-Teelicht
  nachtlicht  kleines Fotolicht 90 × 90 mm + Ständer
  herz        Herzform 130 × 120 mm mit Fuß + Ständer
  gebogen     gebogenes Panel (Radius 100 mm, 170 × 120 mm), steht von selbst, Licht dahinter
  zylinder    Zylinderlampe Ø 90 × 120 mm, wird über ein LED-Teelicht gestellt
  laterne     Sechseck-Laterne (Seite 50 mm, 130 mm hoch), über ein LED-Teelicht
  wuerfel     Fotowürfel: 4 Seiten 80 × 80 mm (1–4 Fotos) + 2 gleiche Rahmen (Boden/Deckel)
  kerze       Kerzenständer (Windlicht) viereckig, innen 80 × 80 mm, 110 mm hoch, in einem Stück gedruckt;
              jede der 4 Seiten bekommt ihr eigenes Foto (seiten = [Fotonr. je Seite vorne, rechts, hinten, links],
              None = Seite ohne Foto) + Sockel mit Nut und Mulde für ein LED-Teelicht (Robin 09.12.2026)
  mond        Mondlampe Ø 100 mm mit eingeprägtem Text (Name/Datum), unten offen für LED-Sockel
  kugel       Weihnachtskugel Ø 80 mm mit Fotofenster, Aufhänger, unten offen für Mini-LED

Helle Bildstellen = dünn (Licht kommt durch), dunkle = dick. Ausgabe: STL je Druckteil + Vorschau-PNG
(„Licht aus“ / „Licht an“, simuliert). Benötigt numpy + Pillow; Netz-Hilfen aus faecher.py.
"""
import math
import os

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

from faecher import heightfield, write_stl

RES = 0.3          # Raster flacher Teile (mm)
RES_WRAP = 0.35    # Raster gebogener Teile (mm)
TMIN, TMAX, TRAND = 0.8, 3.0, 3.4
HERE = os.path.dirname(os.path.abspath(__file__))

NAMEN = {
    "rahmen": "Fotolicht", "nachtlicht": "Nachtlicht", "herz": "Herz-Licht", "gebogen": "Gebogenes Fotolicht",
    "zylinder": "Zylinderlampe", "laterne": "Laterne", "wuerfel": "Fotowürfel", "mond": "Mondlampe", "kugel": "Weihnachtskugel",
    "kerze": "Kerzenständer",
}


# ---------- Foto ----------

class Photo:
    def __init__(self, path):
        self.src = ImageOps.exif_transpose(Image.open(path)).convert("L")

    @property
    def aspect(self):
        return self.src.width / self.src.height

    def fit(self, aspect, px=1600):
        """Mittig auf Seitenverhältnis zuschneiden (nicht strecken), Kontrast normalisieren → Array 0..1."""
        im = self.src
        w, h = im.size
        if w / h > aspect:
            nw = int(h * aspect); im = im.crop(((w - nw) // 2, 0, (w - nw) // 2 + nw, h))
        else:
            nh = int(w / aspect); im = im.crop((0, (h - nh) // 2, w, (h - nh) // 2 + nh))
        im = im.resize((px, max(2, int(px / aspect))), Image.LANCZOS)
        # Lithophanie-Aufbereitung: lokaler Kontrast (große Unschärfemaske), Details schärfen,
        # Schatten anheben – sonst werden dunkle Fotos zu dicken, fast schwarzen Flächen.
        im = ImageOps.autocontrast(im, cutoff=1)
        eq = ImageOps.equalize(im)
        im = Image.blend(im, eq, 0.25)
        im = im.filter(ImageFilter.UnsharpMask(radius=max(8, px // 40), percent=70, threshold=0))
        im = im.filter(ImageFilter.UnsharpMask(radius=1.4, percent=55, threshold=3))
        a = np.asarray(ImageOps.autocontrast(im, cutoff=0.5), dtype=np.float32) / 255.0
        return a ** 0.8


def sample(img, u, v):
    """Bilinear, u links→rechts, v oben→unten, je 0..1."""
    hgt, wid = img.shape
    x = np.clip(u, 0, 1) * (wid - 1); y = np.clip(v, 0, 1) * (hgt - 1)
    x0 = np.floor(x).astype(int); y0 = np.floor(y).astype(int)
    x1 = np.minimum(x0 + 1, wid - 1); y1 = np.minimum(y0 + 1, hgt - 1)
    fx, fy = x - x0, y - y0
    return (img[y0, x0] * (1 - fx) * (1 - fy) + img[y0, x1] * fx * (1 - fy)
            + img[y1, x0] * (1 - fx) * fy + img[y1, x1] * fx * fy)


def lum_t(lum, tmin=TMIN, tmax=TMAX):
    return tmin + (1 - np.clip(lum, 0, 1) ** 0.9) * (tmax - tmin)


# ---------- Netze ----------

def orient(tris, outward):
    """Dreiecke so drehen, dass ihre Normale in Richtung outward (je Dreieck) zeigt."""
    n = np.cross(tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0])
    bad = np.einsum("ij,ij->i", n, outward) < 0
    tris[bad] = tris[bad][:, [0, 2, 1]]
    return tris


def quads(A, closed_u):
    """Gitterpunkte (nv, nu, 3) → Dreiecke (2 je Masche)."""
    if closed_u:
        A = np.concatenate([A, A[:, :1]], 1)
    a, b, c, d = A[:-1, :-1], A[:-1, 1:], A[1:, 1:], A[1:, :-1]
    t1 = np.stack([a, b, c], -2).reshape(-1, 3, 3)
    t2 = np.stack([a, c, d], -2).reshape(-1, 3, 3)
    return np.concatenate([t1, t2])


def strip(L1, L2):
    """Wand zwischen zwei Punktlinien (n, 3)."""
    a, b, c, d = L1[:-1], L1[1:], L2[1:], L2[:-1]
    return np.concatenate([np.stack([a, b, c], 1), np.stack([a, c, d], 1)])


def shell(P, N, T, closed_u=False, walls=("v0", "v1", "u0", "u1")):
    """Geschlossener Körper: Innenfläche P (nv, nu, 3), Normale N nach außen, Dicke T (nv, nu)."""
    P = P.astype(np.float32); N = N.astype(np.float32)
    O = P + N * T[..., None]
    def mid(t):
        return t.mean(1)
    outer = quads(O, closed_u); nout = quads(N, closed_u).mean(1)
    inner = quads(P, closed_u); nin = -quads(N, closed_u).mean(1)
    parts = [orient(outer, nout), orient(inner, nin)]
    centre = O.reshape(-1, 3).mean(0)
    def wall(Lp, Lo, away):
        w = strip(Lp, Lo)
        parts.append(orient(w, np.broadcast_to(away, (len(w), 3)) if np.ndim(away) == 1 else away))
    if closed_u:
        Pv0 = np.concatenate([P[0], P[0, :1]]); Ov0 = np.concatenate([O[0], O[0, :1]])
        Pv1 = np.concatenate([P[-1], P[-1, :1]]); Ov1 = np.concatenate([O[-1], O[-1, :1]])
    else:
        Pv0, Ov0, Pv1, Ov1 = P[0], O[0], P[-1], O[-1]
    if "v0" in walls:
        d = P[0].mean(0) - P[1].mean(0); wall(Pv0, Ov0, d)
    if "v1" in walls:
        d = P[-1].mean(0) - P[-2].mean(0); wall(Pv1, Ov1, d)
    if not closed_u:
        if "u0" in walls:
            d = P[:, 0].mean(0) - P[:, 1].mean(0); wall(P[:, 0], O[:, 0], d)
        if "u1" in walls:
            d = P[:, -1].mean(0) - P[:, -2].mean(0); wall(P[:, -1], O[:, -1], d)
    return np.concatenate(parts)


def place(tris, x=0.0, y=0.0):
    """Auf das Druckbett legen (min z = 0) und verschieben."""
    t = tris.copy()
    mn = t.reshape(-1, 3).min(0)
    t[..., 0] += x - mn[0]; t[..., 1] += y - mn[1]; t[..., 2] -= mn[2]
    return t


def box_stand(length, depth=50.0, height=12.0, slot=3.9, slot_y=8.0, pocket=40.0, pocket_y=-14.0, res=0.5):
    """Ständer: Schlitz für das Panel, dahinter eine Mulde für ein LED-Teelicht (Ø 38 mm)."""
    xs = np.arange(-length / 2, length / 2 + res, res); ys = np.arange(-depth / 2, depth / 2 + res, res)
    X, Y = np.meshgrid(xs, ys)
    top = np.full(X.shape, height, np.float32)
    top = np.where(np.abs(Y - slot_y) <= slot / 2, 3.0, top)
    top = np.where(np.hypot(X, Y - pocket_y) <= pocket / 2, height - 3.0, top)
    # vorne leicht abgeschrägt
    top = np.where(Y > slot_y + slot / 2, np.minimum(top, height - (Y - slot_y - slot / 2) * 0.25), top)
    mask = np.ones((len(ys) - 1, len(xs) - 1), bool)
    return heightfield(xs, ys, top, mask, dx=length / 2 + 2, dy=depth / 2 + 2)


# ---------- Flächen für die Vorschau ----------

class Surf:
    """Abtastpunkte einer Lithophanie für die Vorschau: Außenfläche, Normale, Dicke."""
    def __init__(self, pts, nrm, t, tmin=TMIN, tmax=TMAX):
        self.pts, self.nrm, self.t, self.tmin, self.tmax = pts.reshape(-1, 3), nrm.reshape(-1, 3), t.reshape(-1), tmin, tmax


def flat_surf(xs, ys, z, mask, origin=(0, 0, 0), ux=(1, 0, 0), uy=(0, 0, 1), n=(0, -1, 0)):
    """Flaches Teil (liegend erzeugt) für die Vorschau aufrecht stellen: x → ux, y → uy, Relief → n."""
    cx = (xs[:-1] + xs[1:]) / 2; cy = (ys[:-1] + ys[1:]) / 2
    X, Y = np.meshgrid(cx, cy)
    zc = (z[:-1, :-1] + z[1:, 1:] + z[:-1, 1:] + z[1:, :-1]) / 4
    m = mask
    o, ux, uy, n = (np.array(v, np.float32) for v in (origin, ux, uy, n))
    pts = o + X[m][:, None] * ux + Y[m][:, None] * uy + zc[m][:, None] * n
    return Surf(pts, np.broadcast_to(n, pts.shape), zc[m])


def render(surfs, title, path, extra=None, view_deg=(0.0, 12.0), size=760):
    """Zwei Ansichten nebeneinander: Licht aus (weißes Relief) und Licht an (Gegenlicht, simuliert)."""
    az, el = (math.radians(v) for v in view_deg)
    # Kamera schaut aus Richtung -y (vorne), gedreht um z (az) und gekippt (el)
    Rz = np.array([[math.cos(az), -math.sin(az), 0], [math.sin(az), math.cos(az), 0], [0, 0, 1]])
    Rx = np.array([[1, 0, 0], [0, math.cos(el), -math.sin(el)], [0, math.sin(el), math.cos(el)]])
    R = Rx @ Rz
    P = np.concatenate([s.pts for s in surfs]) @ R.T
    Nn = np.concatenate([s.nrm for s in surfs]) @ R.T
    T = np.concatenate([s.t for s in surfs])
    tmin = np.concatenate([np.full(len(s.t), s.tmin) for s in surfs]); tmax = np.concatenate([np.full(len(s.t), s.tmax) for s in surfs])
    front = Nn[:, 1] < 0.15                      # Kamera bei -y
    P, Nn, T, tmin, tmax = P[front], Nn[front], T[front], tmin[front], tmax[front]
    x0, x1 = P[:, 0].min(), P[:, 0].max(); z0, z1 = P[:, 2].min(), P[:, 2].max()
    sc = (size * 0.84) / max(x1 - x0, z1 - z0)
    px = ((P[:, 0] - (x0 + x1) / 2) * sc + size / 2).astype(int)
    py = (size / 2 - (P[:, 2] - (z0 + z1) / 2) * sc).astype(int)
    ok = (px >= 0) & (px < size) & (py >= 0) & (py < size)
    px, py, depth = px[ok], py[ok], P[ok, 1]
    Nn, T, tmin, tmax = Nn[ok], T[ok], tmin[ok], tmax[ok]
    rel = np.clip((T - tmin) / np.maximum(tmax - tmin, 1e-3), 0, 1.4)
    light = np.array([-0.4, -0.8, 0.45]); light /= np.linalg.norm(light)
    lam = np.clip(Nn @ light, 0, 1)
    day = np.clip(0.62 + 0.3 * lam - 0.1 * rel, 0, 1)
    # Durchlicht (Beer-Lambert) + Anzeige-Tonkurve wie eine Kamera im dunklen Raum
    night = np.exp(-(T - tmin) * 1.25) * (0.85 + 0.15 * np.clip(-Nn[:, 1], 0, 1))
    night = np.clip(night, 0, 1) ** 0.55
    order = np.argsort(-depth)                   # weit hinten zuerst, vorne überschreibt
    out = []
    for val, bg, tint in ((day, (236, 233, 227), (1.0, 0.99, 0.96)), (night, (16, 16, 18), (1.0, 0.86, 0.62))):
        img = np.zeros((size, size), np.float32); has = np.zeros((size, size), bool)
        k = int(math.ceil(sc * 0.42)) + 1
        for dx in range(k):
            for dy in range(k):
                yy_, xx_ = np.minimum(py[order] + dy, size - 1), np.minimum(px[order] + dx, size - 1)
                img[yy_, xx_] = val[order]; has[yy_, xx_] = True
        rgb = np.empty((size, size, 3), np.uint8)
        for c in range(3):
            v = np.clip(img * 255 * tint[c] if bg[0] < 100 else img * 255 * tint[c], 0, 255)
            rgb[..., c] = np.where(has, v, bg[c]).astype(np.uint8)
        im = Image.fromarray(rgb)
        if bg[0] < 100:   # warmer Schein um das Licht
            glow = Image.fromarray((has * img * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(28))
            g = np.asarray(glow, np.float32)[..., None] * np.array([0.55, 0.38, 0.18])
            im = Image.fromarray(np.clip(np.asarray(im, np.float32) + g * (~has)[..., None], 0, 255).astype(np.uint8))
        out.append(im)
    W = size * 2 + 60; H = size + 130
    canvas = Image.new("RGB", (W, H), (17, 18, 20))
    canvas.paste(out[0], (20, 100)); canvas.paste(out[1], (size + 40, 100))
    d = ImageDraw.Draw(canvas)
    f1 = font(34, bold=True); f2 = font(20)
    d.text((20, 26), title, font=f1, fill=(242, 239, 234))
    d.text((20, 100 - 26), "Licht aus", font=f2, fill=(139, 143, 150))
    d.text((size + 40, 100 - 26), "Licht an (Simulation)", font=f2, fill=(255, 106, 43))
    if extra:
        d.text((20, H - 26), extra, font=f2, fill=(139, 143, 150))
    canvas.save(path)
    return path


def font(px, bold=False):
    for p in ([os.path.join(HERE, "fonts", "Inter.ttf")] if not bold else []) + \
             ["DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"]:
        try:
            return ImageFont.truetype(p, px)
        except OSError:
            continue
    return ImageFont.load_default()


# ---------- flache Produkte ----------

def flat_panel(img, W, H, border=4.0, bottom=None, shape=None, res=RES):
    """Liegendes Panel: Relief oben. shape(X, Y) → Maske (optional), Bildbereich = Rechteck minus Rand."""
    bottom = border if bottom is None else bottom
    xs = np.arange(0, W + res / 2, res); ys = np.arange(0, H + res / 2, res)
    X, Y = np.meshgrid(xs, ys)
    inside = (X >= border) & (X <= W - border) & (Y >= bottom) & (Y <= H - border)
    if shape is not None:
        inside &= shape(X, Y, border)
    u = (X - border) / (W - 2 * border); v = 1 - (Y - bottom) / (H - border - bottom)
    z = np.where(inside, lum_t(sample(img, u, v)), TRAND).astype(np.float32)
    cx, cy = np.meshgrid((xs[:-1] + xs[1:]) / 2, (ys[:-1] + ys[1:]) / 2)
    mask = np.ones(cx.shape, bool) if shape is None else shape(cx, cy, 0.0)
    return xs, ys, z, mask


def heart_shape(W, H, foot_w, foot_h):
    def f(X, Y, inset):
        # klassische Herzkurve in einem W × (H - foot_h)-Kasten über dem Fuß
        hx = (X - W / 2) / (W / 2 - inset) * 1.13
        hy = (Y - foot_h - (H - foot_h) * 0.42) / ((H - foot_h) / 2 - inset) * 1.13
        heart = (hx ** 2 + hy ** 2 - 1) ** 3 - hx ** 2 * hy ** 3 <= 0
        if inset > 0:
            return heart
        foot = (np.abs(X - W / 2) <= foot_w / 2) & (Y <= foot_h + 6)
        return heart | foot
    return f


def build_flat(typ, photos, outdir):
    ph = photos[0]
    if typ == "herz":
        W, H, foot_w, foot_h = 130.0, 128.0, 50.0, 9.0
        img = ph.fit((W - 8) / (H - foot_h - 8))
        xs, ys, z, mask = flat_panel(img, W, H, border=4.0, bottom=foot_h + 4, shape=heart_shape(W, H, foot_w, foot_h))
        stand_len = foot_w + 24
    else:
        if typ == "nachtlicht":
            W = H = 90.0
        else:
            W, H = (150.0, 100.0) if ph.aspect >= 1 else (100.0, 150.0)
        img = ph.fit((W - 8) / (H - 12))
        xs, ys, z, mask = flat_panel(img, W, H, border=4.0, bottom=8.0)
        stand_len = W + 16
    teil = place(heightfield(xs, ys, z, mask))
    p1 = os.path.join(outdir, f"{typ}_bild.stl"); write_stl(p1, teil)
    p2 = os.path.join(outdir, f"{typ}_staender.stl"); write_stl(p2, place(box_stand(stand_len)))
    W = xs[-1]
    surf = flat_surf(xs, ys, z, mask, origin=(-W / 2, 0, 0))
    hinweis = "Bild in den Schlitz des Ständers stecken (Relief nach vorne), LED-Teelicht in die Mulde dahinter."
    return [
        {"stl": p1, "name": f"{NAMEN[typ]} – Bild", "profil": "litho_flach"},
        {"stl": p2, "name": f"{NAMEN[typ]} – Ständer", "profil": "teil"},
    ], [surf], hinweis, (0.0, 10.0)


# ---------- gebogene Produkte ----------

def wrap_map(img_aspect, circ, h_img):
    """Wie viel vom Umfang das Foto belegt (ohne Verzerrung): Breite = Höhe × Seitenverhältnis, max. ganzer Umfang."""
    return min(circ, h_img * img_aspect)


def ring_profile(kind, res):
    """Innenprofil (Punkte, Normalen nach außen) in Umfangsrichtung, gleichmäßig nach Bogenlänge, Start = hinten."""
    if kind[0] == "kreis":
        r = kind[1]
        n = int(round(2 * math.pi * r / res))
        a = math.pi / 2 + np.arange(n) * 2 * math.pi / n           # Start hinten (+y), gegen den Uhrzeigersinn
        pts = np.stack([r * np.cos(a), r * np.sin(a)], 1); nrm = pts / r
        return pts, nrm
    # Sechseck mit gerundeten Ecken (Minkowski: kleines Sechseck + Kreis rc)
    R, rc = kind[1], kind[2]
    Rs = R - rc / math.cos(math.radians(30))
    verts = [np.array([Rs * math.cos(math.radians(60 * k)), Rs * math.sin(math.radians(60 * k))]) for k in range(6)]
    dense_p, dense_n = [], []
    for k in range(6):
        v0, v1 = verts[k], verts[(k + 1) % 6]
        e = v1 - v0; L = np.linalg.norm(e); e /= L
        nn = np.array([e[1], -e[0]])
        if np.dot(nn, (v0 + v1) / 2) < 0:
            nn = -nn
        for s in np.linspace(0, 1, 400, endpoint=False):
            dense_p.append(v0 + e * L * s + nn * rc); dense_n.append(nn)
        a0 = math.atan2(nn[1], nn[0])
        nn2 = verts[(k + 2) % 6] - v1; nn2 = np.array([nn2[1], -nn2[0]]) / np.linalg.norm(nn2)
        if np.dot(nn2, (verts[(k + 2) % 6] + v1) / 2) < 0:
            nn2 = -nn2
        a1 = math.atan2(nn2[1], nn2[0])
        da = (a1 - a0 + math.pi) % (2 * math.pi) - math.pi
        for s in np.linspace(0, 1, 60, endpoint=False):
            a = a0 + da * s
            dn = np.array([math.cos(a), math.sin(a)])
            dense_p.append(v1 + dn * rc); dense_n.append(dn)
    dp = np.array(dense_p); dn = np.array(dense_n)
    seg = np.linalg.norm(np.diff(np.vstack([dp, dp[:1]]), axis=0), axis=1)
    s = np.concatenate([[0], np.cumsum(seg)]); L = s[-1]
    n = int(round(L / res)); t = np.arange(n) * L / n
    # Start hinten: Punkt mit größtem y
    start = s[np.argmax(dp[:, 1])]
    t = (t + start) % L
    idx = np.searchsorted(s, t, side="right") - 1
    f = ((t - s[idx]) / np.maximum(seg[idx % len(seg)], 1e-9))[:, None]
    p = dp[idx % len(dp)] * (1 - f) + dp[(idx + 1) % len(dp)] * f
    nv = dn[idx % len(dn)]
    order = np.argsort((np.arctan2(p[:, 1], p[:, 0]) - math.pi / 2) % (2 * math.pi))
    return p[order], nv[order]


def build_wrap(typ, photos, outdir):
    res = RES_WRAP
    ph = photos[0]
    if typ == "gebogen":
        R, W, H, b_bot, b_top, b_side = 100.0, 170.0, 120.0, 6.0, 4.0, 4.0
        span = W / R
        n = int(round(W / res)); a = -math.pi / 2 - span / 2 + np.arange(n + 1) * span / n
        prof = np.stack([R * np.cos(a), R * np.sin(a)], 1); nrm = prof / R
        # Außenseite zeigt zur Kamera? Kamera bei -y, Bogen-Mitte bei -y → konvex nach vorne
        s = (a - a[0]) * R; L = W; closed = False
        img_w = W - 2 * b_side
        img = ph.fit(img_w / (H - b_bot - b_top))
        s0 = b_side
    else:
        H, b_bot, b_top = (120.0, 8.0, 4.0) if typ == "zylinder" else (130.0, 8.0, 4.0)
        kind = ("kreis", 42.0) if typ == "zylinder" else ("sechseck", 50.0, 5.0)
        prof, nrm = ring_profile(kind, res)
        seg = np.linalg.norm(np.diff(np.vstack([prof, prof[:1]]), axis=0), axis=1)
        s = np.concatenate([[0], np.cumsum(seg)[:-1]]); L = seg.sum(); closed = True
        img_w = wrap_map(ph.aspect, L, H - b_bot - b_top)
        img = ph.fit(img_w / (H - b_bot - b_top))
        s0 = L / 2 - img_w / 2                                    # Foto vorne mittig (Start des Profils = hinten)
    zs = np.arange(0, H + res / 2, res)
    Z, S = np.meshgrid(zs, s, indexing="ij")
    u = (S - s0) / img_w; v = 1 - (Z - b_bot) / (H - b_bot - b_top)
    inside = (u >= 0) & (u <= 1) & (v >= 0) & (v <= 1)
    if typ == "gebogen":
        inside &= (S >= b_side) & (S <= L - b_side)
    back = 2.2 if closed else TRAND                                # Rückseite ohne Foto: gleichmäßig, leuchtet schwach
    T = np.where(inside, lum_t(sample(img, u, v)), np.where((Z < b_bot) | (Z > H - b_top), TRAND, back)).astype(np.float32)
    P = np.stack([np.broadcast_to(prof[:, 0], Z.shape), np.broadcast_to(prof[:, 1], Z.shape), Z], -1)
    N = np.stack([np.broadcast_to(nrm[:, 0], Z.shape), np.broadcast_to(nrm[:, 1], Z.shape), np.zeros_like(Z)], -1)
    tris = place(shell(P, N, T, closed_u=closed))
    p = os.path.join(outdir, f"{typ}.stl"); write_stl(p, tris)
    surf = Surf(P + N * T[..., None], N, T)
    hinweis = {"gebogen": "Aufstellen, LED-Teelicht hinter die Wölbung stellen.",
               "zylinder": "Über ein LED-Teelicht stellen (Innen-Ø 84 mm).",
               "laterne": "Über ein LED-Teelicht stellen."}[typ]
    return [{"stl": p, "name": NAMEN[typ], "profil": "litho_stehend"}], [surf], hinweis, (0.0, 12.0)


# ---------- Würfel ----------

def build_cube(photos, outdir):
    side, border, foot = 80.0, 4.0, 6.0
    panels, surfs = [], []
    imgs = [p.fit((side - 2 * border) / (side - border - foot)) for p in photos[:4]]
    tri_all = []
    for k in range(4):
        img = imgs[k % len(imgs)]
        xs, ys, z, mask = flat_panel(img, side, side, border=border, bottom=foot)
        tri_all.append(place(heightfield(xs, ys, z, mask), x=(k % 2) * (side + 6), y=(k // 2) * (side + 6)))
        panels.append((xs, ys, z, mask))
    p1 = os.path.join(outdir, "wuerfel_seiten.stl"); write_stl(p1, np.concatenate(tri_all))
    # Rahmen (Boden = Deckel): Ringnut für die vier Seiten (Windmühlen-Anordnung), Loch in der Mitte fürs Licht
    res, S, Wd, out_ = 0.4, side + TRAND, 3.9, 98.0
    xs = np.arange(-out_ / 2, out_ / 2 + res, res); X, Y = np.meshgrid(xs, xs)
    m = np.maximum(np.abs(X), np.abs(Y))
    top = np.where(np.abs(m - S / 2) <= Wd / 2, 3.0, 8.0).astype(np.float32)
    cx, cy = np.meshgrid((xs[:-1] + xs[1:]) / 2, (xs[:-1] + xs[1:]) / 2)
    mask = np.hypot(cx, cy) > 30.0
    ring = heightfield(xs, xs, top, mask)
    p2 = os.path.join(outdir, "wuerfel_rahmen_2x.stl")
    write_stl(p2, np.concatenate([place(ring), place(ring, x=out_ + 6)]))
    # Vorschau: Würfel um 35° gedreht, zwei Seiten sichtbar
    h = side / 2 - 2.6
    cfg = [((-side / 2, -h, 0), (1, 0, 0), (0, -1, 0)), ((h, -side / 2, 0), (0, 1, 0), (1, 0, 0)),
           ((side / 2, h, 0), (-1, 0, 0), (0, 1, 0)), ((-h, side / 2, 0), (0, -1, 0), (-1, 0, 0))]
    for (xs, ys, z, mask), (o, ux, n) in zip(panels, cfg):
        surfs.append(flat_surf(xs, ys, z, mask, origin=o, ux=ux, uy=(0, 0, 1), n=n))
    return [
        {"stl": p1, "name": "Fotowürfel – 4 Seiten", "profil": "litho_flach"},
        {"stl": p2, "name": "Fotowürfel – Rahmen (Boden + Deckel)", "profil": "teil"},
    ], surfs, "Seiten in die Nut des Bodens stecken (Windmühle, Relief nach außen), Deckel drauf, über ein LED-Teelicht stellen.", (35.0, 14.0)


# ---------- Kerzenständer (viereckig, je Seite ein Foto) ----------

SEITEN = ("vorne", "rechts", "hinten", "links")


def square_profile(hs, rc, res):
    """Innenprofil eines Quadrats mit gerundeten Ecken (halbe Innenbreite hs, Eckradius rc), Start hinten (+y),
    gegen den Uhrzeigersinn wie ring_profile. Je Punkt: Seite (0 vorne, 1 rechts, 2 hinten, 3 links, -1 Ecke)
    und Lage auf der Seite (-a..a), von außen gesehen links → rechts."""
    a = hs - rc
    # Abschnitte: ("gerade", p0, p1, normale, seite, lage0, lage1) / ("ecke", mitte, winkel0, winkel1)
    segs = [
        ("g", (0, hs), (-a, hs), (0, 1), 2, 0.0, a),
        ("e", (-a, a), 90, 180),
        ("g", (-hs, a), (-hs, -a), (-1, 0), 3, -a, a),
        ("e", (-a, -a), 180, 270),
        ("g", (-a, -hs), (a, -hs), (0, -1), 0, -a, a),
        ("e", (a, -a), 270, 360),
        ("g", (hs, -a), (hs, a), (1, 0), 1, -a, a),
        ("e", (a, a), 0, 90),
        ("g", (a, hs), (0, hs), (0, 1), 2, -a, 0.0),
    ]
    lens = [math.dist(g[1], g[2]) if g[0] == "g" else math.radians(g[3] - g[2]) * rc for g in segs]
    L = sum(lens); n = int(round(L / res)); t = np.arange(n) * L / n
    pts, nrm, seite, lage = [], [], [], []
    acc = np.concatenate([[0], np.cumsum(lens)])
    for ti in t:
        k = min(int(np.searchsorted(acc, ti, side="right") - 1), len(segs) - 1)
        g = segs[k]; f = (ti - acc[k]) / lens[k]
        if g[0] == "g":
            p = np.array(g[1]) * (1 - f) + np.array(g[2]) * f
            pts.append(p); nrm.append(g[3]); seite.append(g[4]); lage.append(g[5] + (g[6] - g[5]) * f)
        else:
            w = math.radians(g[2] + (g[3] - g[2]) * f); d = np.array([math.cos(w), math.sin(w)])
            pts.append(np.array(g[1]) + d * rc); nrm.append(d); seite.append(-1); lage.append(0.0)
    return np.array(pts), np.array(nrm, float), np.array(seite), np.array(lage), a


def build_candle(photos, outdir, seiten=None):
    res = RES_WRAP
    hs, rc, H, b_bot, b_top, b_side = 40.0, 4.0, 110.0, 8.0, 4.0, 3.0
    prof, nrm, seite, lage, a = square_profile(hs, rc, res)
    img_w, img_h = 2 * a - 2 * b_side, H - b_bot - b_top
    # Zuordnung Seite → Foto (Standard: der Reihe nach, bei weniger Fotos wiederholt)
    if not seiten:
        seiten = [i % len(photos) for i in range(4)] if photos else [None] * 4
    zuord = [s if isinstance(s, int) and 0 <= s < len(photos) else None for s in (list(seiten) + [None] * 4)[:4]]
    imgs = {i: photos[i].fit(img_w / img_h) for i in set(z for z in zuord if z is not None)}
    zs = np.arange(0, H + res / 2, res)
    Z = np.broadcast_to(zs[:, None], (len(zs), len(prof)))
    v = 1 - (Z - b_bot) / img_h
    T = np.full(Z.shape, TRAND, np.float32)
    band = (v >= 0) & (v <= 1)
    for k in range(4):
        col = seite == k
        u = (lage[col] + a - b_side) / img_w
        inside_u = (u >= 0) & (u <= 1)
        cols = np.nonzero(col)[0][inside_u]
        if not len(cols):
            continue
        U = np.broadcast_to(u[inside_u][None, :], (len(zs), len(cols)))
        sub = band[:, cols]
        if zuord[k] is None:
            vals = np.where(sub, 2.2, TRAND)                      # Seite ohne Foto: gleichmäßig, leuchtet schwach
        else:
            vals = np.where(sub, lum_t(sample(imgs[zuord[k]], U, v[:, cols])), TRAND)
        T[:, cols] = vals
    P = np.stack([np.broadcast_to(prof[:, 0], Z.shape), np.broadcast_to(prof[:, 1], Z.shape), Z], -1)
    N = np.stack([np.broadcast_to(nrm[:, 0], Z.shape), np.broadcast_to(nrm[:, 1], Z.shape), np.zeros_like(Z)], -1)
    p1 = os.path.join(outdir, "kerze_huelle.stl"); write_stl(p1, place(shell(P, N, T, closed_u=True)))
    # Sockel: Nut (3 mm tief) für die Hülle, Mulde Ø 41 mm für ein LED-Teelicht
    r2, top, nut, mulde = 0.4, 7.0, 3.0, 4.0
    out_ = 2 * (hs + TRAND + 7.0)
    xs = np.arange(-out_ / 2, out_ / 2 + r2, r2); X, Y = np.meshgrid(xs, xs)
    def sdist(X, Y):                                               # Abstand zur Innenwand der Hülle (außen positiv)
        dx, dy = np.abs(X) - a, np.abs(Y) - a
        return np.hypot(np.maximum(dx, 0), np.maximum(dy, 0)) + np.minimum(np.maximum(dx, dy), 0) - rc
    d = sdist(X, Y)
    z = np.full(X.shape, top, np.float32)
    z = np.where((d >= -0.4) & (d <= TRAND + 0.4), top - nut, z)
    z = np.where(np.hypot(X, Y) <= 20.5, mulde, z)
    cx, cy = np.meshgrid((xs[:-1] + xs[1:]) / 2, (xs[:-1] + xs[1:]) / 2)
    mask = sdist(cx, cy) <= TRAND + 6.0
    p2 = os.path.join(outdir, "kerze_sockel.stl"); write_stl(p2, place(heightfield(xs, xs, z, mask)))
    surf = Surf(P + N * T[..., None], N, T)
    hinweis = "Hülle in die Nut des Sockels stecken, LED-Teelicht in die Mulde. Nur LED-Licht, keine echte Kerze."
    return [
        {"stl": p1, "name": "Kerzenständer – Fotohülle", "profil": "litho_stehend"},
        {"stl": p2, "name": "Kerzenständer – Sockel", "profil": "teil"},
    ], [surf], hinweis, (35.0, 14.0)


# ---------- Kugeln ----------

def moon_texture(text, w=2048, h=1024, seed=7):
    """Eigene Mondoberfläche (prozedural): Meere, Krater, Rauschen + Text vorne am Äquator. 1 = hell."""
    rng = np.random.default_rng(seed)
    def noise(scale):
        small = rng.random((max(2, h // scale), max(2, w // scale))).astype(np.float32)
        return np.asarray(Image.fromarray((small * 255).astype(np.uint8)).resize((w, h), Image.BICUBIC), np.float32) / 255
    base = 0.62 + 0.18 * (noise(256) - 0.5) + 0.1 * (noise(64) - 0.5) + 0.06 * (noise(16) - 0.5) + 0.04 * (noise(4) - 0.5)
    m1 = np.asarray(Image.fromarray((noise(220) * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(40)), np.float32) / 255
    m2 = np.asarray(Image.fromarray((noise(90) * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(14)), np.float32) / 255
    maria = 0.65 * m1 + 0.35 * m2
    base -= np.clip(maria - 0.52, 0, 1) * 1.6
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    for _ in range(420):
        r = float(np.clip(rng.pareto(1.8) * 5 + 3, 3, 55))
        cx, cy = rng.uniform(0, w), rng.uniform(h * 0.08, h * 0.92)
        d = np.hypot(np.minimum(np.abs(xx - cx), w - np.abs(xx - cx)) * math.cos((cy / h - 0.5) * math.pi), yy - cy) / r
        sel = d < 1.6
        if not sel.any():
            continue
        base[sel] += np.where(d[sel] < 1, -0.16 * (1 - d[sel] ** 2), 0.09 * np.exp(-((d[sel] - 1.08) / 0.16) ** 2))
    tex = Image.fromarray((np.clip(base, 0, 1) * 255).astype(np.uint8))
    if text:
        d = ImageDraw.Draw(tex)
        f = font(int(h * 0.075), bold=True)
        d.text((w * 0.5, h * 0.5), text, font=f, fill=25, anchor="mm")   # vorne (lon -90°) liegt bei u = 0.5
    return np.asarray(tex, np.float32) / 255


def sphere_grid(r, res, theta_open):
    n_lon = int(round(2 * math.pi * r / res)); n_th = int(round((math.pi - theta_open) * r / res))
    lon = math.pi / 2 + np.arange(n_lon) * 2 * math.pi / n_lon      # Start hinten
    th = np.linspace(theta_open, math.pi, n_th + 1)                  # 0 = unten, π = oben (Pol)
    TH, LON = np.meshgrid(th, lon, indexing="ij")
    N = np.stack([np.sin(TH) * np.cos(LON), np.sin(TH) * np.sin(LON), -np.cos(TH)], -1)
    return TH, LON, N


def torus(R, r, center, res=0.6):
    a = np.linspace(0, 2 * math.pi, int(2 * math.pi * R / res), endpoint=False)
    b = np.linspace(0, 2 * math.pi, int(2 * math.pi * r / res) + 6, endpoint=False)
    A, B = np.meshgrid(a, b, indexing="ij")
    # Ring steht senkrecht in der x-z-Ebene
    x = (R + r * np.cos(B)) * np.cos(A); z = (R + r * np.cos(B)) * np.sin(A); y = r * np.sin(B)
    P = np.stack([x, y, z], -1) + np.array(center)
    def q(M):
        M = np.concatenate([M, M[:, :1]], 1); M = np.concatenate([M, M[:1]], 0)
        return quads(M, False)
    tris = q(P)
    cen = np.stack([R * np.cos(A), np.zeros_like(A), R * np.sin(A)], -1) + np.array(center)
    out = q(P - cen).mean(1)
    return orient(tris, out)


def build_sphere(typ, photos, outdir, text=""):
    res = RES_WRAP
    if typ == "mond":
        r, tmin, tmax, open_r = 48.0, 0.8, 2.6, 18.0
        tex = moon_texture(text)
        TH, LON, N = sphere_grid(r, res, math.asin(open_r / r))
        u = ((LON - math.pi / 2) / (2 * math.pi)) % 1.0
        v = 1 - TH / math.pi
        T = lum_t(sample(tex, u, v), tmin, tmax)
        T = np.where(TH < math.asin(open_r / r) + 4 / r, TRAND, T)        # Ring um die Öffnung
        hinweis = "Auf einen LED-Sockel (Öffnung Ø 36 mm) oder über ein LED-Teelicht setzen."
        extra = []
    else:
        r, tmin, tmax, open_r = 38.0, TMIN, TMAX, 11.0
        TH, LON, N = sphere_grid(r, res, math.asin(open_r / r))
        img_w, img_h = r * math.radians(110), r * math.radians(84)
        img = photos[0].fit(img_w / img_h)
        lon_f = (LON - 3 * math.pi / 2 + math.pi) % (2 * math.pi) - math.pi   # 0 = vorne (−y)
        lat = TH - math.pi / 2
        u = 0.5 + lon_f * r / img_w; v = 0.5 - lat * r / img_h
        inside = (u >= 0) & (u <= 1) & (v >= 0) & (v <= 1)
        rim = (u >= -0.05) & (u <= 1.05) & (v >= -0.06) & (v <= 1.06) & ~inside
        T = np.where(inside, lum_t(sample(img, u, v)), np.where(rim, TRAND, 1.5))
        T = np.where(TH < math.asin(open_r / r) + 3 / r, TRAND, T)
        hinweis = "Mini-LED (Knopfzelle) von unten einsetzen oder vor eine Lichterkette hängen."
        extra = [torus(6.0, 2.0, (0, 0, r + 1.5 + 6.0))]
    # am oberen Pol alle Dicken angleichen (sonst entsteht dort eine Spitze)
    wpol = np.clip((TH - (math.pi - 0.4)) / 0.4, 0, 1) ** 1.5
    T = T * (1 - wpol) + T.mean(axis=1, keepdims=True) * wpol
    T[-1] = T[-1].mean()
    T = T.astype(np.float32)
    P = N * r
    tris = shell(P, N, T, closed_u=True, walls=("v0",))
    tris = place(np.concatenate([tris] + extra))
    p = os.path.join(outdir, f"{typ}.stl"); write_stl(p, tris)
    surf = Surf(P + N * T[..., None], N, T, tmin, tmax)
    return [{"stl": p, "name": NAMEN[typ], "profil": "litho_kugel"}], [surf], hinweis, (0.0, 8.0)


# ---------- Einstieg ----------

def build(typ, photo_paths, outdir, text="", seiten=None):
    os.makedirs(outdir, exist_ok=True)
    photos = [Photo(p) for p in photo_paths if p]
    if typ in ("rahmen", "nachtlicht", "herz"):
        teile, surfs, hinweis, view = build_flat(typ, photos, outdir)
    elif typ in ("gebogen", "zylinder", "laterne"):
        teile, surfs, hinweis, view = build_wrap(typ, photos, outdir)
    elif typ == "wuerfel":
        teile, surfs, hinweis, view = build_cube(photos, outdir)
    elif typ == "kerze":
        teile, surfs, hinweis, view = build_candle(photos, outdir, seiten=seiten)
    elif typ in ("mond", "kugel"):
        teile, surfs, hinweis, view = build_sphere(typ, photos, outdir, text=text)
    else:
        raise SystemExit(f"Unbekanntes Produkt: {typ}")
    pv = render(surfs, NAMEN[typ], os.path.join(outdir, f"{typ}_vorschau.png"), extra=hinweis, view_deg=view)
    return {"typ": typ, "name": NAMEN[typ], "teile": teile, "vorschau": pv, "hinweis": hinweis}


if __name__ == "__main__":
    import json
    import sys
    t, out = sys.argv[1], sys.argv[2]
    rest = sys.argv[3:]
    text, seiten = "", None
    if rest and rest[0].startswith("text="):
        text = rest.pop(0)[5:]
    if rest and rest[0].startswith("seiten="):     # z. B. seiten=0,1,-,2  (- = Seite ohne Foto)
        seiten = [None if x in ("-", "") else int(x) for x in rest.pop(0)[7:].split(",")]
    print(json.dumps(build(t, rest, out, text=text, seiten=seiten), ensure_ascii=False, indent=1))

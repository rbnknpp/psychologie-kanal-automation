#!/usr/bin/env python3
"""Lithophan-Fächer aus einem Foto (Agent-HQ, 03.12.2026) – eigene Umsetzung, kein MakerLab.

Das Foto liegt flach und unverzerrt über dem geöffneten Fächer (Robin 03.12.2026: nicht biegen/strecken),
die Fächerform schneidet es nur aus; jede Lamelle zeigt ihr Stück vom Bild. Helle Stellen = dünn, dunkle = dick (Gegenlicht).
Lamellen liegen flach (Relief oben), sind nummeriert (1 = unten im Stapel, links) und
werden mit einer M3-Schraube (30 mm) + Mutter verbunden. Dazu ein Ständer mit V-Rinne,
in der der geöffnete Fächer steht (die äußeren Lamellen liegen auf, er kann nicht kippen).

Ausgabe: STL-Dateien je Druckplatte (Kobra X, 260 × 260 mm) + Ständer, Vorschau-PNG.
Benötigt numpy + Pillow.
"""
import math
import os
import struct

import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageOps

BED = 250.0            # nutzbare Bettbreite (Kobra X 260 mm, Rand)
RES = 0.3              # Rasterweite in mm (Lithophan-Auflösung)


class Fan:
    def __init__(self, lamellen=10, spread=150.0, radius=185.0, r_in=55.0,
                 t_max=2.4, t_min=0.6, overlap=1.5):
        self.n = int(min(max(lamellen, 6), 16))
        self.spread = spread
        self.a = spread / self.n                 # Winkel je Lamelle (Grad)
        self.R, self.r_in = radius, r_in
        self.t_max, self.t_min = t_max, t_min    # Stapelabstand = t_max
        self.o = overlap                         # dünner Überlappungsstreifen rechts (Grad)
        self.stick = 12.0                        # Breite des Stiels
        self.head = 7.0                          # Radius Kopf am Drehpunkt
        self.hole = 1.7                          # Loch für M3
        self.border = 0.9                        # Rahmen um das Bild (mm)

    # ---------- Bild ----------
    def prepare(self, path):
        im = ImageOps.exif_transpose(Image.open(path)).convert("L")
        # Bildfläche = Rechteck um den Bildbereich des geöffneten Fächers (Drehpunkt bei 0/0)
        beta = math.radians((180 - self.spread) / 2)
        self.box = (-self.R * math.cos(beta), self.R * math.cos(beta), self.r_in * math.sin(beta), self.R)
        aspect = (self.box[1] - self.box[0]) / (self.box[3] - self.box[2])
        w, h = im.size
        if w / h > aspect:
            nw = int(h * aspect); im = im.crop(((w - nw) // 2, 0, (w - nw) // 2 + nw, h))
        else:
            nh = int(w / aspect); im = im.crop((0, (h - nh) // 2, w, (h - nh) // 2 + nh))
        im = ImageOps.autocontrast(im.resize((1800, int(1800 / aspect)), Image.LANCZOS), cutoff=1)
        self.img = np.asarray(im, dtype=np.float32) / 255.0
        return self

    def at(self, r, psi):
        """Helligkeit an Fächer-Position (Radius, Winkel ab linkem Rand) – flache Abbildung, ohne Verzerrung."""
        phi = np.radians(180 - (180 - self.spread) / 2 - psi)
        x, z = r * np.cos(phi), r * np.sin(phi)
        x0, x1, z0, z1 = self.box
        return self.sample((x - x0) / (x1 - x0), (z1 - z) / (z1 - z0))

    def sample(self, u, v):
        """Bilineare Abtastung, u/v in 0..1 (u links→rechts, v oben→unten)."""
        hgt, wid = self.img.shape
        x = np.clip(u, 0, 1) * (wid - 1); y = np.clip(v, 0, 1) * (hgt - 1)
        x0 = np.floor(x).astype(int); y0 = np.floor(y).astype(int)
        x1 = np.minimum(x0 + 1, wid - 1); y1 = np.minimum(y0 + 1, hgt - 1)
        fx, fy = x - x0, y - y0
        i = self.img
        return (i[y0, x0] * (1 - fx) * (1 - fy) + i[y0, x1] * fx * (1 - fy)
                + i[y1, x0] * (1 - fx) * fy + i[y1, x1] * fx * fy)

    # ---------- eine Lamelle (lokal: Drehpunkt 0/0, Achse +y) ----------
    def grid(self):
        half = self.R * math.sin(math.radians(self.a / 2 + self.o)) + 2
        xs = np.arange(-half, half + RES, RES)
        ys = np.arange(-self.head - 1, self.R + 1 + RES, RES)
        return xs, ys

    def shape(self, k, x, y):
        r = np.hypot(x, y)
        al = np.degrees(np.arctan2(x, y))
        right = self.a / 2 + (self.o if k < self.n - 1 else 0)
        sector = (r <= self.R) & (al >= -self.a / 2) & (al <= right) & (y > 0)
        stick = (np.abs(x) <= self.stick / 2) & (y >= 0) & (y <= self.r_in)
        return (sector | stick | (r <= self.head)) & (r > self.hole)

    def thickness(self, k, x, y, nummer=None):
        t = np.full(x.shape, self.t_max, dtype=np.float32)
        r = np.hypot(x, y)
        al = np.degrees(np.arctan2(x, y))
        b = np.degrees(self.border / np.maximum(r, 1))
        litho = (r >= self.r_in + self.border) & (r <= self.R - self.border) & \
                (al >= -self.a / 2 + b) & (al <= self.a / 2 - b)
        psi = (k + 0.5) * self.a + al
        lum = self.at(r, psi)
        t = np.where(litho, self.t_min + (1 - lum ** 0.9) * (self.t_max - self.t_min), t)
        t = np.where(al > self.a / 2, self.t_min, t)            # Überlappungsstreifen
        if nummer is not None:
            t = np.where(nummer, self.t_max - 0.8, t)
        return t

    def number_mask(self, k, xs, ys):
        """Lamellennummer vertieft auf dem Stiel, lesbar von oben."""
        px = 1 / RES
        w, h = int(len(xs)), int(len(ys))
        im = Image.new("L", (w, h), 0)
        try:
            f = ImageFont.truetype("DejaVuSans-Bold.ttf", int(7 * px))
        except OSError:
            f = ImageFont.load_default(size=int(7 * px))
        txt = Image.new("L", (int(14 * px), int(9 * px)), 0)
        ImageDraw.Draw(txt).text((txt.width / 2, txt.height / 2), str(k + 1), font=f, fill=255, anchor="mm")
        txt = txt.rotate(90, expand=True)                       # liest entlang des Stiels
        cx = int((0 - xs[0]) * px); cy_mm = 32.0
        cy = int(h - (cy_mm - ys[0]) * px)                       # PIL-Zeilen laufen nach unten
        im.paste(txt, (cx - txt.width // 2, cy - txt.height // 2))
        a = np.flipud(np.asarray(im) > 127)
        return a

    def blade(self, k):
        xs, ys = self.grid()
        X, Y = np.meshgrid(xs, ys)                               # Eckpunkte
        cx, cy = np.meshgrid(xs[:-1] + RES / 2, ys[:-1] + RES / 2)
        mask = self.shape(k, cx, cy)
        z = self.thickness(k, X, Y, self.number_mask(k, xs, ys))
        return xs, ys, z, mask


# ---------- Netz aus Höhenfeld ----------

def heightfield(xs, ys, z, mask, dx=0.0, dy=0.0, flip=False):
    """Geschlossenes Dreiecksnetz: Oberseite z, Unterseite 0, Wände an den Maskenrändern."""
    if flip:   # 180° drehen (nicht spiegeln)
        xs = -xs[::-1]; ys = -ys[::-1]
        z = z[::-1, ::-1]; mask = mask[::-1, ::-1]
    X, Y = np.meshgrid(xs + dx, ys + dy)
    P = np.stack([X, Y, z], -1).astype(np.float32)
    B = P.copy(); B[..., 2] = 0
    iy, ix = np.nonzero(mask)
    a, b, c, d = (iy, ix), (iy, ix + 1), (iy + 1, ix + 1), (iy + 1, ix)
    tris = [np.stack([P[a], P[b], P[c]], 1), np.stack([P[a], P[c], P[d]], 1),
            np.stack([B[a], B[c], B[b]], 1), np.stack([B[a], B[d], B[c]], 1)]
    m = np.pad(mask, 1)
    # Kanten: (Nachbar-Versatz, Eckpunkt 1, Eckpunkt 2) so, dass die Wand nach außen zeigt
    for oy, ox, p, q in ((0, -1, d, a), (0, 1, b, c), (-1, 0, a, b), (1, 0, c, d)):
        sel = ~m[iy + 1 + oy, ix + 1 + ox]
        if not sel.any():
            continue
        p1 = (p[0][sel], p[1][sel]); q1 = (q[0][sel], q[1][sel])
        tris.append(np.stack([B[p1], B[q1], P[q1]], 1))
        tris.append(np.stack([B[p1], P[q1], P[p1]], 1))
    return np.concatenate(tris)


def write_stl(path, tris):
    tris = tris.astype(np.float32)
    n = np.cross(tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0])
    n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)
    rec = np.zeros(len(tris), dtype=[("n", "<f4", 3), ("v", "<f4", (3, 3)), ("a", "<u2")])
    rec["n"] = n; rec["v"] = tris
    with open(path, "wb") as f:
        f.write(b"Agent-HQ Lithophan-Faecher".ljust(80, b" "))
        f.write(struct.pack("<I", len(tris)))
        rec.tofile(f)


# ---------- Platten belegen ----------

def rows_extent(xs, mask, flip):
    if flip:
        xs = -xs[::-1]; mask = mask[::-1, ::-1]
    cx = xs[:-1] + RES / 2
    left = np.where(mask.any(1), np.where(mask, cx, np.inf).min(1), np.inf)
    right = np.where(mask.any(1), np.where(mask, cx, -np.inf).max(1), -np.inf)
    return left, right


def plates(fan, outdir):
    files, plate, env = [], [], None
    gap = 2.0

    def flush():
        if plate:
            p = os.path.join(outdir, f"faecher_platte{len(files) + 1}.stl")
            write_stl(p, np.concatenate(plate))
            files.append(p)

    for k in range(fan.n):
        xs, ys, z, mask = fan.blade(k)
        flip = k % 2 == 1
        left, right = rows_extent(xs, mask, flip)
        if env is None:
            ox = -np.nanmin(np.where(np.isfinite(left), left, np.nan))
        else:
            d = env - left
            ox = np.nanmax(np.where(np.isfinite(d), d, np.nan)) + gap
        if np.nanmax(np.where(np.isfinite(right), right, np.nan)) + ox > BED:
            flush(); plate, env = [], None
            ox = -np.nanmin(np.where(np.isfinite(left), left, np.nan))
        plate.append(heightfield(xs, ys, z, mask, dx=ox, dy=(ys[0] + ys[-1]) if flip else 0.0, flip=flip))
        r = right + ox
        env = r if env is None else np.maximum(env, r)
    flush()
    return files


# ---------- Ständer ----------

def fan_points(fan, zp):
    """Silhouette des geöffneten Fächers (Vorderansicht), Drehpunkt bei (0, zp)."""
    beta = (180 - fan.spread) / 2
    pts = []
    for k in range(fan.n):
        xs, ys = fan.grid()
        cx, cy = np.meshgrid(xs[:-1] + RES / 2, ys[:-1] + RES / 2)
        m = fan.shape(k, cx, cy)
        x, y = cx[m][::7], cy[m][::7]
        g = math.radians(180 - beta - (k + 0.5) * fan.a)
        pts.append(np.stack([y * math.cos(g) + x * math.sin(g), zp + y * math.sin(g) - x * math.cos(g)], 1))
    return np.concatenate(pts)


def stand(fan, path):
    zp = 13.0                      # Höhe des Drehpunkts über dem Tisch
    res = 0.5
    pts = fan_points(fan, zp)
    half = 70.0
    xs = np.arange(-half, half + res, res)
    floor = np.full(len(xs), np.inf)
    idx = np.clip(((pts[:, 0] + half) / res).astype(int), 0, len(xs) - 1)
    inside = np.abs(pts[:, 0]) <= half
    np.minimum.at(floor, idx[inside], pts[inside, 1])
    floor = np.minimum.reduce([np.roll(floor, s) for s in range(-6, 7)]) - 0.5   # Spiel
    floor = np.clip(floor, 3.0, 60.0)
    slot = fan.n * fan.t_max + 1.2
    cheek, foot = 5.0, 42.0
    ys = np.arange(-foot, foot + res, res)
    X, Y = np.meshgrid(xs, ys)
    F = np.interp(X, xs, floor)
    ay = np.abs(Y)
    top = np.where(ay <= slot / 2, F, 4.0)
    wall = (ay > slot / 2) & (ay <= slot / 2 + cheek)
    ch = F + 14.0
    ch = np.where(np.abs(X) < 9, np.minimum(ch, zp - 4.0), ch)   # Platz für Schraubenkopf/Mutter
    top = np.where(wall, np.maximum(ch, F + 1.0), top)
    top = np.where((ay > slot / 2 + cheek) & (np.abs(X) > half - 1), 4.0, top)
    cx, cy = np.meshgrid(xs[:-1] + res / 2, ys[:-1] + res / 2)
    mask = np.ones(cx.shape, bool)
    write_stl(path, heightfield(xs, ys, top.astype(np.float32), mask, dx=half + 5, dy=foot + 5))
    return path


# ---------- Vorschau ----------

def preview(fan, path):
    """Wie der Fächer im Gegenlicht aussieht (grob simuliert)."""
    sc = 3.0
    W = int(2 * fan.R * sc) + 40; H = int(fan.R * sc) + 60
    beta = (180 - fan.spread) / 2
    im = np.full((H, W), 30, np.uint8)
    yy, xx = np.mgrid[0:H, 0:W]
    X = (xx - W / 2) / sc; Z = (H - 30 - yy) / sc
    r = np.hypot(X, Z)
    ang = np.degrees(np.arctan2(Z, X))                 # 0 = rechts, 180 = links
    psi = (180 - beta) - ang
    on = (r >= fan.r_in) & (r <= fan.R) & (psi >= 0) & (psi <= fan.spread)
    lum = fan.at(r, psi)
    t = fan.t_min + (1 - lum ** 0.9) * (fan.t_max - fan.t_min)
    light = np.exp(-(t - fan.t_min) * 1.25)
    im = np.where(on, (light * 235 + 15).astype(np.uint8), im)
    rgb = np.stack([im, (im * 0.93).astype(np.uint8), (im * 0.8).astype(np.uint8)], -1)
    Image.fromarray(rgb).save(path)
    return path


def build(photo, outdir, lamellen=10):
    os.makedirs(outdir, exist_ok=True)
    fan = Fan(lamellen=lamellen).prepare(photo)
    files = plates(fan, outdir)
    st = stand(fan, os.path.join(outdir, "faecher_staender.stl"))
    pv = preview(fan, os.path.join(outdir, "faecher_vorschau.png"))
    return {"platten": files, "staender": st, "vorschau": pv, "lamellen": fan.n,
            "schraube": f"M3 × {int(math.ceil((fan.n * fan.t_max + 6) / 5) * 5)} mm + Mutter"}


if __name__ == "__main__":
    import sys
    print(build(sys.argv[1], sys.argv[2], int(sys.argv[3]) if len(sys.argv) > 3 else 10))

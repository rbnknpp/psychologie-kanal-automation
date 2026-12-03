"""Etsy-Mockup: echtes Postermotiv in einem realistischen Raum (Robin 03.12.2026).

Raum-Vorlagen (KI-Bilder, von Robin freigegeben) liegen mit Metadaten in rooms.json:
  {"name": {"file": "...png", "frame": [x0,y0,x1,y1] (ungefähr), "tags": [...], "scale": 1.12}}
Ablauf: alten (oft querformatigen) Rahmen samt Schatten aus der Wand entfernen
(Coons-Füllung aus den Randpixeln), dann einen neuen Rahmen im Seitenverhältnis des
Motivs zeichnen (Rahmenfarbe aus dem Original, Passepartout, Schlagschatten) und das
Licht der Wand (Sonnenverlauf) darüberlegen. Das Motiv wird NIE beschnitten –
Etsy verlangt, dass das Bild zeigt, was Käufer bekommen.

    python compose.py <raum-name> motiv.jpg out.jpg
"""
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter
from scipy import ndimage

HERE = Path(__file__).parent


def refine_frame(a, box, pad=60):
    """Genaue Rahmen-Box: Pixel, die sich deutlich von der Wand unterscheiden."""
    x0, y0, x1, y1 = box
    X0, Y0, X1, Y1 = max(0, x0 - pad), max(0, y0 - pad), min(a.shape[1], x1 + pad), min(a.shape[0], y1 + pad)
    win = a[Y0:Y1, X0:X1]
    border = np.concatenate([win[:8].reshape(-1, 3), win[-8:].reshape(-1, 3), win[:, :8].reshape(-1, 3), win[:, -8:].reshape(-1, 3)])
    wall = np.median(border, 0)
    diff = np.abs(win - wall).max(2)
    mask = ndimage.binary_opening(diff > 22, iterations=2)
    lab, n = ndimage.label(mask)
    if n:
        sizes = ndimage.sum(mask, lab, range(1, n + 1))
        mask = lab == (1 + int(np.argmax(sizes)))
    ys, xs = np.where(mask)
    fb = (X0 + xs.min(), Y0 + ys.min(), X0 + xs.max() + 1, Y0 + ys.max() + 1)
    # Rahmenfarbe: äußerster Ring der Box
    fx0, fy0, fx1, fy1 = fb
    t = max(3, int((fy1 - fy0) * 0.008))
    ring = np.concatenate([a[fy0 + 2:fy0 + 2 + t, fx0 + 20:fx1 - 20].reshape(-1, 3), a[fy1 - 2 - t:fy1 - 2, fx0 + 20:fx1 - 20].reshape(-1, 3)])
    return fb, np.median(ring, 0)


def coons_fill(a, box):
    """Füllt box glatt aus den Randzeilen/-spalten (Wand ohne Rahmen)."""
    x0, y0, x1, y1 = box
    top, bot = a[y0 - 1, x0:x1].copy(), a[y1, x0:x1].copy()
    lef, rig = a[y0:y1, x0 - 1].copy(), a[y0:y1, x1].copy()
    # Randlinien leicht glätten, damit Störungen nicht als Streifen durchziehen
    top, bot = [ndimage.uniform_filter1d(v, 25, axis=0) for v in (top, bot)]
    lef, rig = [ndimage.uniform_filter1d(v, 25, axis=0) for v in (lef, rig)]
    h, w = y1 - y0, x1 - x0
    v = np.linspace(0, 1, h)[:, None, None]
    u = np.linspace(0, 1, w)[None, :, None]
    c00, c01, c10, c11 = a[y0 - 1, x0 - 1], a[y0 - 1, x1], a[y1, x0 - 1], a[y1, x1]
    fill = ((1 - v) * top[None] + v * bot[None] + (1 - u) * lef[:, None] + u * rig[:, None]
            - ((1 - u) * (1 - v) * c00 + u * (1 - v) * c01 + (1 - u) * v * c10 + u * v * c11))
    fill += np.random.default_rng(1).normal(0, 1.2, fill.shape)  # Wandstruktur
    a[y0:y1, x0:x1] = fill
    return a


def compose(room_name, motif_path, out_path):
    rooms = json.loads((HERE / "rooms.json").read_text(encoding="utf-8"))
    r = rooms[room_name]
    room = Image.open(HERE / "rooms" / r["file"]).convert("RGB")
    a = np.asarray(room).astype(np.float32)
    (fx0, fy0, fx1, fy1), fcol = refine_frame(a, r["frame"])
    if "frame_color" in r:
        fcol = np.array(r["frame_color"], np.float32)
    # 1) alten Rahmen + Schatten entfernen
    p = int((fy1 - fy0) * 0.06)
    ex = (fx0 - p, fy0 - p, fx1 + p, fy1 + int(p * 1.6))
    a = coons_fill(a, ex)
    wall_lum = a.mean(2)
    # 2) neuer Rahmen im Seitenverhältnis des Motivs
    motif = Image.open(motif_path).convert("RGB")
    ratio = motif.height / motif.width
    cx, cy = (fx0 + fx1) / 2, (fy0 + fy1) / 2
    H = (fy1 - fy0) * r.get("scale", 1.12)
    ft = H * 0.022                       # Rahmenleiste
    mat = H * r.get("mat", 0.07)         # Passepartout
    iw = (H - 2 * ft - 2 * mat) / ratio  # Motivbreite
    W = iw + 2 * ft + 2 * mat
    X0, Y0 = int(round(cx - W / 2)), int(round(cy - H / 2 + r.get("dy", 0)))
    X1, Y1 = int(round(X0 + W)), int(round(Y0 + H))
    # Schlagschatten
    sh = np.zeros(wall_lum.shape, np.float32)
    off = int(H * 0.012)
    sh[Y0 + off * 2:Y1 + off * 2, X0 + off:X1 + off] = 1
    sh = ndimage.gaussian_filter(sh, H * 0.018) * 0.38
    a *= (1 - sh)[..., None]
    # Rahmen, Passepartout, Motiv
    ft_i, mat_i = int(round(ft)), int(round(mat))
    a[Y0:Y1, X0:X1] = fcol
    a[Y0 + ft_i:Y1 - ft_i, X0 + ft_i:X1 - ft_i] = np.array(r.get("mat_color", [246, 244, 239]), np.float32)
    mx0, my0 = X0 + ft_i + mat_i, Y0 + ft_i + mat_i
    mw, mh = (X1 - ft_i - mat_i) - mx0, (Y1 - ft_i - mat_i) - my0
    a[my0:my0 + mh, mx0:mx0 + mw] = np.asarray(motif.resize((mw, mh), Image.LANCZOS)).astype(np.float32)
    # Fase am Passepartout (dünne Schattenkante oben/links)
    a[my0:my0 + 2, mx0:mx0 + mw] *= 0.8
    a[my0:my0 + mh, mx0:mx0 + 2] *= 0.85
    # Rahmen-Innenschatten aufs Passepartout
    g = np.zeros((Y1 - Y0, X1 - X0), np.float32)
    g[:ft_i + 6, :] = 1
    g[:, :ft_i + 4] = 1
    g = ndimage.gaussian_filter(g, 5) * 0.18
    a[Y0:Y1, X0:X1] *= (1 - g)[..., None]
    # 3) Licht der Wand übernehmen (Verlauf, Sonne)
    L = ndimage.gaussian_filter(wall_lum[Y0:Y1, X0:X1], 25)
    L = np.clip(L / np.percentile(L, 90), 0.6, 1.08)
    a[Y0:Y1, X0:X1] *= L[..., None] * r.get("light", 1.0)
    out = Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))
    out = out.filter(ImageFilter.UnsharpMask(radius=1, percent=35, threshold=2))
    if r.get("crop"):
        out = out.crop(tuple(r["crop"]))
    out = out.resize((2000, round(2000 * out.height / out.width)), Image.LANCZOS)
    out.save(out_path, quality=92)


if __name__ == "__main__":
    compose(*sys.argv[1:4])

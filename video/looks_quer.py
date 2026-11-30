"""Papierwelt im Querformat für lange Psychologie-Videos (VORSCHLAG vom 30.11.2026, noch nicht in der Pipeline).

Aufbau: links Kapitel, Titel und Untertitel auf Papierstreifen, rechts eine große quadratische Papier-Szene mit Kamerafahrt.
Quadratische Bilder reichen dafür in voller Auflösung, darum geht das sehr günstige Modell Flux Schnell (1024x1024).
Beispiel: python -m video.looks_quer   (fertige Tonspur, keine Veröffentlichung)
"""
import base64
import io
import os
import subprocess
import time
import wave
from pathlib import Path

import numpy as np
import requests
from PIL import Image, ImageDraw, ImageFilter

from video import looks as L

W, H, FPS = 1920, 1080, 30
BILD, BX, BY = 968, 896, 56             # quadratische Szene rechts
LINKS_X, LINKS_B = 84, 730              # Textspalte links
SUB_Y = 850
KARTE_SEK = 2.6                         # Kapitelkarte vor jedem Thema
XFADE = 0.4
NACHT, TIEF, KORALLE, CREME = (24, 32, 66), (15, 21, 46), (222, 72, 60), (250, 242, 226)
BILDER_URL = "https://kfiiaqjzzwwacthzrcut.supabase.co/functions/v1/site-bilder"
MODELL = "@cf/black-forest-labs/flux-1-schnell"
STIL = ("handcrafted layered paper cut-out diorama, intricate cut paper figures, visible paper texture, deep soft shadows between "
        "the layers, limited palette of midnight blue, coral red, cream and muted teal, studio light, elegant editorial "
        "illustration, friendly and tasteful mood, every person fully clothed with a complete head and face, no anatomy, not creepy, " + L.KEIN_TEXT)


def hole_bild(prompt):
    for n in range(3):
        try:
            r = requests.post(BILDER_URL, json={"prompt": f"{prompt}, {STIL}"[:1900], "model": MODELL, "steps": 8},
                              headers={"x-pflege-token": os.environ["PFLEGE_UPLOAD_TOKEN"].strip()}, timeout=120).json()
            if "b64" in r:
                return Image.open(io.BytesIO(base64.b64decode(r["b64"]))).convert("RGB")
            print("  Bild-Fehler:", str(r)[:200])
        except Exception as e:  # noqa: BLE001
            print("  Bild-Fehler:", type(e).__name__)
        time.sleep(4 * (n + 1))
    return None


def hintergrund():
    """Nachtblaue, geschichtete Papierwellen mit weichen Schatten (gezeichnet, kein KI-Bild)."""
    im = Image.new("RGB", (W, H), TIEF)
    farben = [(20, 28, 60), (25, 35, 72), (31, 44, 84), (38, 56, 94)]
    for i, farbe in enumerate(farben):
        xs = np.arange(0, W + 8, 8)
        ys = H * (0.22 + 0.2 * i) + (46 - 5 * i) * np.sin(xs / W * np.pi * (2.2 + 0.5 * i) + i * 1.7) + 16 * np.sin(xs / 130 + i)
        pkt = [(0, H)] + [(float(x), float(y)) for x, y in zip(xs, ys)] + [(W, H)]
        sch = Image.new("L", (W, H), 0)
        ImageDraw.Draw(sch).polygon([(x, y - 10) for x, y in pkt], fill=150)
        im.paste((6, 9, 24), (0, 0), sch.filter(ImageFilter.GaussianBlur(16)))
        ImageDraw.Draw(im).polygon(pkt, fill=farbe)
    korn = np.random.default_rng(7).normal(0, 2.6, (H, W, 1))
    return Image.fromarray(np.clip(np.asarray(im, np.float32) + korn, 0, 255).astype(np.uint8))


def streifen(im, text, x, y, f, farbe, rand=(26, 14)):
    """Ein Papierstreifen mit Schatten. Rückgabe: Höhe des Streifens."""
    b, zh = f.getlength(text), int(f.size * 1.12)
    box = (x, y, x + b + 2 * rand[0], y + zh + 2 * rand[1])
    sch = Image.new("RGBA", im.size, (0, 0, 0, 0))
    ImageDraw.Draw(sch).rectangle((box[0] + 3, box[1] + 9, box[2] + 3, box[3] + 9), fill=(4, 7, 20, 150))
    im.alpha_composite(sch.filter(ImageFilter.GaussianBlur(9)))
    d = ImageDraw.Draw(im)
    d.rectangle(box, fill=(*CREME, 255))
    d.text((x + rand[0], (box[1] + box[3]) / 2), text, font=f, fill=farbe, anchor="lm")
    return box[3] - box[1]


def passend(text, start, breite, max_zeilen):
    look, g = L.LOOKS["papierwelt"], start
    while True:
        f = L._font(look, g)
        z = L._umbruch(text, f, breite)
        if (len(z) <= max_zeilen and max(f.getlength(x) for x in z) <= breite) or g <= 30:
            return f, z
        g -= 3


def punkte(d, x, y, nr, anzahl):
    """Fortschritt: ein Punkt je Kapitel, das aktuelle als Korallenstrich."""
    for i in range(1, anzahl + 1):
        if i == nr:
            d.rounded_rectangle((x, y - 7, x + 46, y + 7), 7, fill=KORALLE)
            x += 62
        else:
            d.ellipse((x, y - 6, x + 12, y + 6), fill=CREME if i < nr else (88, 102, 142))
            x += 28


def grundbild(titel, nr, anzahl):
    """Alles, was während eines Kapitels stehen bleibt (ohne Szene und Untertitel)."""
    im = hintergrund().convert("RGBA")
    look = L.LOOKS["papierwelt"]
    d = ImageDraw.Draw(im)
    d.text((LINKS_X, 108), f"Kapitel {nr}", font=L._font(look, 40), fill=(255, 138, 120), anchor="lm")
    f, zeilen = passend(titel, 70, LINKS_B - 60, 4)
    y = 160
    for i, z in enumerate(zeilen):
        y += streifen(im, z, LINKS_X, y, f, KORALLE if i == len(zeilen) - 1 else NACHT) + 6
    punkte(ImageDraw.Draw(im), LINKS_X, 1010, nr, anzahl)
    sch = Image.new("RGBA", im.size, (0, 0, 0, 0))
    ImageDraw.Draw(sch).rectangle((BX - 10, BY, BX + BILD + 18, BY + BILD + 30), fill=(4, 7, 20, 190))
    im.alpha_composite(sch.filter(ImageFilter.GaussianBlur(22)))
    ImageDraw.Draw(im).rectangle((BX - 14, BY - 14, BX + BILD + 14, BY + BILD + 14), fill=(*CREME, 255))
    return im


def kapitelkarte(titel, nr, bild):
    s = W / bild.width
    g = bild.resize((W, int(bild.height * s)), Image.LANCZOS)
    y = (g.height - H) // 2
    hg = g.crop((0, y, W, y + H)).filter(ImageFilter.GaussianBlur(20))
    im = Image.fromarray((np.asarray(hg, np.float32) * 0.42).astype(np.uint8)).convert("RGBA")
    look = L.LOOKS["papierwelt"]
    sch = Image.new("RGBA", im.size, (0, 0, 0, 0))
    ImageDraw.Draw(sch).ellipse((W / 2 - 92, 176, W / 2 + 92, 360), fill=(4, 7, 20, 170))
    im.alpha_composite(sch.filter(ImageFilter.GaussianBlur(14)))
    d = ImageDraw.Draw(im)
    d.ellipse((W / 2 - 90, 166, W / 2 + 90, 346), fill=(*KORALLE, 255))
    d.text((W / 2, 252), str(nr), font=L._font(look, 116), fill=CREME, anchor="mm")
    f, zeilen = passend(titel, 112, W - 420, 3)
    yy = 430
    for i, z in enumerate(zeilen):
        yy += streifen(im, z, (W - f.getlength(z)) / 2 - 34, yy, f, KORALLE if i == len(zeilen) - 1 else NACHT, (34, 18)) + 8
    return im.convert("RGB")


def rendere(bilder, worte, dauer, audio, titel, nr, anzahl, out):
    from waswaerewenn.bewegung import Shot
    shots = [Shot(im, i, BILD, BILD, pr) for i, (pr, im) in enumerate(bilder)]
    basis, karte = grundbild(titel, nr, anzahl), kapitelkarte(titel, nr, bilder[0][1])
    look = {**L.LOOKS["papierwelt"], "groesse": 66}
    subs = [(g, [L.untertitel(look, [w[2] for w in g], i, LINKS_B + 60) for i in range(len(g))]) for g in L.gruppen(worte, 5, 26)]
    n, per, total = len(shots), dauer / len(shots), KARTE_SEK + dauer
    ff = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
                           "-i", str(audio), "-filter_complex", f"[1:a]adelay={int(KARTE_SEK * 1000)}:all=1,apad[a]", "-map", "0:v", "-map", "[a]",
                           "-c:v", "libx264", "-preset", "medium", "-crf", "19", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k",
                           "-t", f"{total:.3f}", "-movflags", "+faststart", str(out)], stdin=subprocess.PIPE)
    gi = 0
    try:
        for fi in range(int(total * FPS) + 1):
            t = fi / FPS - KARTE_SEK
            tt = max(0.0, t)
            si = min(n - 1, int(tt / per))
            szene = shots[si].frame(min(1.0, (tt - si * per) / per), tt)
            rest = (si + 1) * per - tt
            if si + 1 < n and rest < XFADE:
                szene = Image.blend(szene, shots[si + 1].frame(0.0, tt), 1 - rest / XFADE)
            fr = basis.copy()
            fr.paste(szene.convert("RGB"), (BX, BY))
            while gi + 1 < len(subs) and t >= subs[gi + 1][0][0][0] - 0.04:
                gi += 1
            g, ebenen = subs[gi]
            ende = min(g[-1][1] + 0.45, subs[gi + 1][0][0][0] if gi + 1 < len(subs) else dauer)
            if g[0][0] - 0.04 <= t < ende:
                lay = ebenen[max((i for i, w in enumerate(g) if t >= w[0] - 0.04), default=0)]
                fr.alpha_composite(lay, (int(LINKS_X - 30 + (LINKS_B + 60 - lay.width) / 2), SUB_Y - lay.height // 2))
            fr = fr.convert("RGB")
            if t < 0.35:                     # Kapitelkarte, danach weich ins Kapitel
                fr = karte if t < 0 else Image.blend(karte, fr, L._weich(t / 0.35))
            ff.stdin.write(np.asarray(fr, np.uint8).tobytes())
    finally:
        ff.stdin.close()
        ff.wait()
    if ff.returncode:
        raise RuntimeError("Video konnte nicht geschrieben werden")
    return out


KAPITEL = "Warum peinliche Momente hängen bleiben"
SZENEN = [
    "close-up of a paper woman lying awake in a red paper bed at night, huge open eyes, a big cream moon behind her",
    "a paper woman at a party covering her blushing face with both hands, a fallen paper cake in front of her, two surprised guests",
    "side profile of a paper head made of many layers, inside it one small open drawer glows coral red",
    "a paper woman holds one hand on her chest, a large layered coral red paper heart glows behind her",
    "two paper friends laughing together at a small cafe table, relaxed open gestures, small paper clouds above them",
]


def main():
    from tts import stimme as S
    from tts.test_videos import PSY
    from video.look_beispiele import AUDIO, hochladen
    wd = Path("output/looks_quer").resolve()
    wd.mkdir(parents=True, exist_ok=True)
    quelle, ton = wd / "quelle.mp4", wd / "ton.wav"
    r = requests.get(AUDIO, timeout=120)
    r.raise_for_status()
    quelle.write_bytes(r.content)
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(quelle), "-vn", "-ac", "1", "-ar", str(S.RATE), str(ton)], check=True)
    with wave.open(str(ton), "rb") as w:
        pcm = np.frombuffer(w.readframes(w.getnframes()), np.int16)
    dauer = len(pcm) / S.RATE
    worte, quote = S.ordne(PSY, S._hoere(pcm, 0.0), 0.0, dauer)
    if quote < 0.9:
        raise SystemExit("Untertitel passen nicht sicher zum Ton")
    bilder = [(p, b) for p in SZENEN if (b := hole_bild(p)) is not None]
    if len(bilder) < len(SZENEN):
        raise SystemExit(f"Nur {len(bilder)} von {len(SZENEN)} Bildern")
    print("Bildgrößen:", {b.size for _, b in bilder})
    video = rendere(bilder, worte, dauer + 0.6, ton, KAPITEL, 1, 10, wd / "video.mp4")
    L.vorschau_quer("papierwelt", bilder[0][1], "Das denkst du nur nachts", wd / "vorschau.jpg")
    mini = wd / "vorschau.mp4"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-loop", "1", "-t", "1", "-i", str(wd / "vorschau.jpg"), "-c:v", "libx264",
                    "-crf", "12", "-pix_fmt", "yuv420p", "-r", "5", str(mini)], check=True)
    lauf = os.getenv("GITHUB_RUN_ID", "lokal")
    hochladen(video, f"papierquer-{lauf}.mp4", "video/mp4")
    hochladen(mini, f"papierquer-vorschau-{lauf}.mp4", "video/mp4")


if __name__ == "__main__":
    main()

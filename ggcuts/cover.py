"""gg.cuts – Marken-Titelbild fuer TikTok (Robin 14.12.2026: Vorschaubilder waren schwarz).

TikTok nimmt als Vorschaubild standardmaessig das erste Bild des Videos. Die Clips starten oft mit einem fast
schwarzen Bild (Spielbild noch nicht geladen, Graphit-Hintergrund). Darum kommt vor jeden Clip fuer 3 Frames (0,1 s)
ein Titelbild im gg.cuts-Look: Standbild aus dem Clip, Graphit-Verlauf, Hook in Anton, orange Akzente.

    titelbild(clip_mp4, hook, streamer, out_jpg)   -> Titelbild rendern
    mit_titelbild(clip_mp4, jpg, out_mp4)          -> Titelbild vor den Clip setzen (Ton um 0,1 s Stille verlaengert)
"""
import re
import subprocess
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

HERE = Path(__file__).parent
FONT = str(HERE / "fonts" / "Anton-Regular.ttf")
W, H = 1080, 1920
GRAPHIT = (22, 23, 26)
ORANGE = (255, 106, 26)
GELB = (255, 214, 0)
FRAMES = 3  # 0,1 s bei 30 fps


def _frame(clip, t):
    tmp = Path(clip).with_suffix(".cov.jpg")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{t:.2f}", "-i", str(clip), "-frames:v", "1",
                    "-vf", f"scale={W}:{H}", str(tmp)], check=True)
    im = Image.open(tmp).convert("RGB")
    tmp.unlink(missing_ok=True)
    return im


def _helligkeit(im):
    g = im.convert("L").resize((54, 96))
    return sum(g.getpixel((x, y)) for x in range(54) for y in range(96)) / (54 * 96)


def _inhalt(im):
    """Laengster zusammenhaengender Bereich 'unruhiger' Zeilen = Spielbild/Kamera (ohne Graphit-Raender und
    die kurzen Text-Zeilen von Hook/Untertitel). Rueckgabe (y0, y1)."""
    g = im.convert("RGB").resize((108, H // 4))
    busy = []
    for y in range(g.height):
        anders = sum(1 for x in range(108) if sum(abs(a - b) for a, b in zip(g.getpixel((x, y)), GRAPHIT)) > 30)
        busy.append(anders > 108 * 0.6)
    best, cur, start = (0, g.height), 0, 0
    best_len = 0
    for y, b in enumerate(busy + [False]):
        if b:
            if cur == 0:
                start = y
            cur += 1
        else:
            if cur > best_len:
                best_len, best = cur, (start, y)
            cur = 0
    return best[0] * 4, best[1] * 4


def _bestes_bild(clip):
    """Hellstes von ein paar Standbildern (30-70 % der Laenge) – vermeidet dunkle/leere Momente."""
    dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                                str(clip)], capture_output=True, text=True).stdout.strip() or 10)
    kand = [_frame(clip, dur * f) for f in (0.3, 0.45, 0.6, 0.7)]
    return max(kand, key=_helligkeit)


def _zeilen(text, font, max_w, draw):
    words, lines, cur = text.split(), [], ""
    for w in words:
        t = (cur + " " + w).strip()
        if draw.textlength(t, font=font) <= max_w or not cur:
            cur = t
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def titelbild(clip, hook, streamer, out):
    bild = _bestes_bild(clip)
    # Hintergrund: Standbild, leicht abgedunkelt; unten Graphit-Verlauf fuer den Text
    y0, y1 = _inhalt(bild)
    if y1 - y0 < 400:
        y0, y1 = 0, H
    band = bild.crop((0, y0, W, y1))
    TOP = 1240  # Bildbereich oben, darunter Text auf Graphit
    sc = max(W / band.width, TOP / band.height)
    band = band.resize((int(band.width * sc) + 1, int(band.height * sc) + 1), Image.LANCZOS)
    bx = (band.width - W) // 2
    by = int((band.height - TOP) * 0.25)
    bg = Image.new("RGB", (W, H), GRAPHIT)
    bg.paste(band.crop((bx, by, bx + W, by + TOP)), (0, 0))
    verlauf = Image.new("L", (1, H))
    for y in range(H):
        verlauf.putpixel((0, y), int(255 * max(0.0, min(1.0, (y - TOP * 0.72) / (TOP * 0.28)))))
    bg.paste(Image.new("RGB", (W, H), GRAPHIT), (0, 0), verlauf.resize((W, H)))
    d = ImageDraw.Draw(bg)

    # Logo oben: "gg.cuts" mit orangem Punkt-Balken
    f_logo = ImageFont.truetype(FONT, 78)
    lx, ly = 64, 96
    d.rounded_rectangle([lx - 26, ly - 14, lx + d.textlength("gg.cuts", font=f_logo) + 26, ly + 104], 22, fill=GRAPHIT)
    d.text((lx, ly), "gg", font=f_logo, fill=(255, 255, 255))
    gx = lx + d.textlength("gg", font=f_logo)
    d.text((gx, ly), ".", font=f_logo, fill=ORANGE)
    d.text((gx + d.textlength(".", font=f_logo), ly), "cuts", font=f_logo, fill=(255, 255, 255))

    # Hook gross, Grossbuchstaben, letzte Zeile in Gelb
    text = re.sub(r"\s+", " ", (hook or "").strip()).upper() or streamer.upper()
    size = 150
    while True:
        f = ImageFont.truetype(FONT, size)
        lines = _zeilen(text, f, W - 140, d)
        if (len(lines) <= 4 and max(d.textlength(l, font=f) for l in lines) <= W - 140) or size <= 84:
            break
        size -= 6
    lh = int(size * 1.08)
    y = int(H * 0.85) - lh * len(lines)
    for i, l in enumerate(lines):
        col = GELB if i == len(lines) - 1 and len(lines) > 1 else (255, 255, 255)
        tw = d.textlength(l, font=f)
        x = (W - tw) / 2
        d.text((x, y), l, font=f, fill=col, stroke_width=6, stroke_fill=(0, 0, 0))
        y += lh

    # Streamer-Schild + oranger Balken
    f_tag = ImageFont.truetype(FONT, 58)
    tag = streamer.upper()
    tw = d.textlength(tag, font=f_tag)
    ty = int(H * 0.85) + 34
    d.rounded_rectangle([(W - tw) / 2 - 34, ty, (W + tw) / 2 + 34, ty + 92], 18, fill=ORANGE)
    d.text(((W - tw) / 2, ty + 8), tag, font=f_tag, fill=GRAPHIT)
    d.rectangle([0, H - 18, W, H], fill=ORANGE)
    bg.save(out, quality=92)
    return out


def mit_titelbild(clip, jpg, out, export=None):
    """Titelbild (FRAMES Bilder) vor den Clip haengen. Gleiche Exportwerte wie make.EXPORT."""
    if export is None:
        from ggcuts.make import EXPORT as export
    dauer = FRAMES / 30
    fc = (f"[0:v]scale={W}:{H},setsar=1,fps=30,format=yuv420p[v0];"
          f"[2:v]scale={W}:{H},setsar=1,fps=30,format=yuv420p[v1];"
          "[1:a]aformat=sample_rates=48000:channel_layouts=stereo[a0];"
          "[2:a]aformat=sample_rates=48000:channel_layouts=stereo[a1];"
          "[v0][a0][v1][a1]concat=n=2:v=1:a=1[v][a]")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error",
                    "-loop", "1", "-framerate", "30", "-t", f"{dauer:.3f}", "-i", str(jpg),
                    "-f", "lavfi", "-t", f"{dauer:.3f}", "-i", "anullsrc=r=48000:cl=stereo",
                    "-i", str(clip), "-filter_complex", fc, "-map", "[v]", "-map", "[a]", *export, str(out)],
                   check=True)
    return out


if __name__ == "__main__":
    import sys
    clip, hook, streamer = sys.argv[1], sys.argv[2], sys.argv[3]
    jpg = Path(clip).with_name(Path(clip).stem + "_cover.jpg")
    titelbild(clip, hook, streamer, jpg)
    if len(sys.argv) > 4:
        mit_titelbild(clip, jpg, sys.argv[4])
    print(jpg)

"""Kanal „Was wäre wenn" (@Waswärewenn97, seit 17.11.2026): animierte Gedankenexperimente im 3D-Cartoon-Look.

Ablauf je Folge (waswaerewenn/folgen/NNN_*.json):
  Stimme (edge-tts, Wortzeiten) -> Bilder je Szene (Cloudflare Lucid Origin 1536x864 über Edge-Funktion site-bilder)
  -> Bewegung (2,5D-Kamerafahrten mit Tiefenkarte + Partikel-Effekte, waswaerewenn/bewegung.py; Überblendungen), große Texteinblendungen, Untertitel, leise Musik -> video.mp4 + thumb.jpg

Aufruf:  python -m waswaerewenn.make waswaerewenn/folgen/001_erde_stoppt.json [--upload]
"""
import argparse
import base64
import hashlib
import io
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import numpy as np
import requests
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import pflege.tiktok_news as _pt  # noqa: E402
from pflege.tiktok_news import align, chunks, font, tts, wrap  # noqa: E402
from waswaerewenn.bewegung import Shot  # noqa: E402
_pt.RATE = os.getenv("WWW_RATE", "+0%")  # erzählend, etwas ruhiger als die TikToks

HERE = Path(__file__).resolve().parent
OUT = ROOT / "output" / "waswaerewenn"
W, H, FPS = 1920, 1080, 30
BILDER = "https://kfiiaqjzzwwacthzrcut.supabase.co/functions/v1/site-bilder"
MODEL = "@cf/leonardo/lucid-origin"
STYLE = "3D pixar style animation still, vibrant colors, cinematic lighting, highly detailed, no text, no letters, no watermark"
# Nur für Szenen mit Planeten oder Weltraum (Robin 30.11.2026): In jeder Vorgabe brachte der Satz Planeten sogar in Gartenszenen.
STYLE_WELTRAUM = STYLE.replace("no text,", "planets without rings unless saturn, no text,")
WELTRAUM = re.compile(r"\b(planets?|earth|mercury|venus|mars|jupiter|saturn|uranus|neptune|pluto|solar system|milky way|"
                      r"(outer|deep|in|into|through|from) space|orbit(s|ing)?|asteroids?|black holes?|space ?ships?|space ?stations?|"
                      r"supernova|nebula)\b", re.I)
YELLOW, WHITE, BLACK = (255, 214, 70), (255, 255, 255), (0, 0, 0)
XFADE = 0.45


def prompt_for(scene_bild, figur):
    p = scene_bild.replace("Leo,", f"{figur},").replace("Leo ", f"{figur} ", 1) if "Leo" in scene_bild else scene_bild
    if figur not in p and re.search(r"\bLeo\b", p):
        # „Leo's face“, „Leo.“ usw.: ohne Beschreibung zeichnet das Modell einen Löwen oder Affen (30.11.2026).
        # Beschreibung voranstellen und den Namen durch „the boy“ ersetzen, weil Leo auch „Löwe“ heißt.
        m = re.search(r"\b(boy|girl|man|woman|child)\b", figur)
        wort = f"the {m.group(1) if m else 'character'}"
        szene = re.sub(r"\bLeo\b", wort, p)
        wer = re.sub(r"^Leo,\s*", "", figur)
        p = f"{wer}, human character, not an animal. Scene: {szene}"
    return f"{p}, {STYLE_WELTRAUM if WELTRAUM.search(scene_bild) else STYLE}"


# Bild-Bibliothek (Robin 21.12.2026: Bilder wiederverwenden statt immer neu bezahlen). Liegt im GitHub-Actions-Cache
# (Workflow „Bild-Bibliothek“) und wächst mit jedem Lauf. index.json: Datei -> Prompt.
LIB = Path(os.getenv("WWW_BILDLIB", str(Path.home() / ".cache" / "waswaerewenn" / "bilder")))
AEHNLICH = float(os.getenv("WWW_AEHNLICH", "0.6"))
_STOP = set("a an the and or of in on at to with from into over under by for is are his her their its very no not unless "
            "3d pixar style animation still vibrant colors cinematic lighting highly detailed text letters watermark "
            "planets without rings saturn human character animal scene".split())
STATS = {"neu": 0, "bibliothek": 0}


def _woerter(prompt):
    return {w for w in re.findall(r"[a-z]{3,}", prompt.lower()) if w not in _STOP}


def _lib_index():
    f = LIB / "index.json"
    try:
        return json.loads(f.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return {}


def _lib_suchen(prompt, w, h):
    idx, ww = _lib_index(), _woerter(prompt)
    best, score = None, 0.0
    for name, info in idx.items():
        if info.get("size") != f"{w}x{h}" or not (LIB / name).exists():
            continue
        o = set(info.get("w", []))
        j = len(ww & o) / max(1, len(ww | o))
        if j > score:
            best, score = name, j
    return (best, score) if best and score >= AEHNLICH else (None, score)


def _lib_ablegen(prompt, w, h, im):
    LIB.mkdir(parents=True, exist_ok=True)
    name = hashlib.sha1(f"{prompt}|{w}x{h}".encode()).hexdigest()[:16] + ".jpg"
    im.save(LIB / name, quality=92)
    idx = _lib_index()
    idx[name] = {"prompt": prompt[:400], "w": sorted(_woerter(prompt)), "size": f"{w}x{h}"}
    (LIB / "index.json").write_text(json.dumps(idx, ensure_ascii=False), encoding="utf-8")


def fetch(prompt, cache, w=1536, h=864):
    cache.mkdir(parents=True, exist_ok=True)
    p = cache / (hashlib.sha1(f"{prompt}|{w}x{h}".encode()).hexdigest()[:16] + ".jpg")
    if p.exists():
        return Image.open(p).convert("RGB")
    name, score = _lib_suchen(prompt, w, h)
    if name:
        print(f"  Bild aus der Bibliothek ({score:.2f}): {name}")
        STATS["bibliothek"] += 1
        return Image.open(LIB / name).convert("RGB")
    tok = os.environ.get("PFLEGE_UPLOAD_TOKEN", "").strip()
    for attempt in range(4):
        try:
            r = requests.post(BILDER, json={"prompt": prompt[:1900], "model": MODEL, "width": w, "height": h},
                              headers={"x-pflege-token": tok}, timeout=180).json()
            if "b64" in r:
                im = Image.open(io.BytesIO(base64.b64decode(r["b64"]))).convert("RGB")
                im.save(p, quality=94)
                STATS["neu"] += 1
                try:
                    _lib_ablegen(prompt, w, h, im)
                except Exception as e:  # noqa: BLE001
                    print("  Bibliothek nicht gespeichert:", e)
                return im
            print("  Bild-Fehler:", str(r)[:200])
        except Exception as e:  # noqa: BLE001
            print("  Bild-Fehler:", e)
    return None


def outlined(d, xy, text, f, fill, stroke=8, anchor="mm"):
    d.text(xy, text, font=f, fill=fill, stroke_width=stroke, stroke_fill=BLACK, anchor=anchor)


def title_layer(text):
    lay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(lay)
    size = 150
    f = font(size, "ExtraBold")
    while d.textlength(text, font=f) > W - 240 and size > 70:
        size -= 10
        f = font(size, "ExtraBold")
    glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(glow).text((W / 2, 230), text, font=f, fill=(255, 160, 0, 200), anchor="mm")
    lay.alpha_composite(glow.filter(ImageFilter.GaussianBlur(25)))
    outlined(d, (W / 2, 230), text, f, YELLOW, stroke=10)
    return lay


def caption_layer(text):
    lay = Image.new("RGBA", (W, 200), (0, 0, 0, 0))
    d = ImageDraw.Draw(lay)
    outlined(d, (W / 2, 100), text.upper(), font(64, "ExtraBold"), WHITE, stroke=7)
    return lay


def motion(idx, k):
    """Kamerafahrt je Bild (k = 0..1 über die Standzeit): abwechselnd Zoom rein/raus und Schwenk."""
    m = idx % 4
    if m == 0:
        return 1.0 + 0.10 * k, 0.5, 0.5
    if m == 1:
        return 1.10 - 0.10 * k, 0.5, 0.45
    if m == 2:
        return 1.08, 0.35 + 0.3 * k, 0.5
    return 1.08, 0.65 - 0.3 * k, 0.55


def frame_from(big, z, cx, cy):
    bw, bh = big.size
    cw, ch = bw / z, bh / z
    x0 = (bw - cw) * cx
    y0 = (bh - ch) * cy
    return big.resize((W, H), Image.BILINEAR, box=(x0, y0, x0 + cw, y0 + ch))


MAX_BILDER_SHORT = int(os.getenv("WWW_MAX_BILDER_SHORT", "4"))


def render_nur_shorts(ep, wd, n_shorts):
    """Robin 21.12.2026 (Kosten): Langfolgen sind pausiert. Früher wurden trotzdem alle 50-67 Bilder der Folge erzeugt,
    um daraus 3-4 Shorts zu schneiden. Jetzt: Stimme + Zeiten für die ganze Folge (kostenlos), Abschnitte wählen und nur
    deren Bilder holen (höchstens MAX_BILDER_SHORT je Short, aus Bibliothek wenn möglich). Kein langes Video."""
    from waswaerewenn.shorts import auto_segments
    wd.mkdir(parents=True, exist_ok=True)
    scenes = ep["szenen"]
    words = tts(" ".join(s["say"].strip() for s in scenes), wd / "voice.mp3", "waswaerewenn")
    align(scenes, words)
    total = scenes[-1]["t1"] + 1.2
    # Gruppe je Szene (gleich = Bild der vorigen Szene)
    grp, start = [], []
    for i, sc in enumerate(scenes):
        b = (sc.get("bild") or "gleich").strip()
        if b != "gleich" or not start:
            start.append(i)
        grp.append(len(start) - 1)
    tl0 = {"scenes": [{"t0": sc["t0"], "t1": sc["t1"], "titel": sc.get("titel", "")} for sc in scenes]}
    segs = ep.get("shorts") or auto_segments(tl0, n=n_shorts)
    segs = segs[:n_shorts]
    bild_von = {}  # Szene -> Gruppe, deren Bild sie zeigt
    for seg in segs:
        gs = sorted({grp[i] for i in range(seg["von"], seg["bis"] + 1)})
        if len(gs) > MAX_BILDER_SHORT:  # gleichmäßig ausdünnen, Szenen zeigen das letzte behaltene Bild
            keep = [gs[round(k * (len(gs) - 1) / (MAX_BILDER_SHORT - 1))] for k in range(MAX_BILDER_SHORT)]
        else:
            keep = gs
        for i in range(seg["von"], seg["bis"] + 1):
            bild_von[i] = max([g for g in keep if g <= grp[i]] or [keep[0]])
    (wd / "bilder").mkdir(exist_ok=True)
    for g in sorted(set(bild_von.values())):
        b = scenes[start[g]]["bild"].strip()
        im = fetch(prompt_for(b, ep["figur"]), wd / "img")
        if im is None:
            raise RuntimeError(f"Bild fehlt (Szene {start[g] + 1}): {b[:60]}")
        im.save(wd / "bilder" / f"{g:03d}.jpg", quality=92)
    try:
        from video.ambient_music import build_music_loop
        build_music_loop(wd / "music.wav", seed=ep["titel"], minutes=total / 60 + 0.3)
    except Exception as e:  # noqa: BLE001
        print("  Musik übersprungen:", e)
    (wd / "timeline.json").write_text(json.dumps({"total": total, "segs": segs, "scenes": [
        {"t0": sc["t0"], "t1": sc["t1"], "bild": f"bilder/{bild_von.get(i, grp[i]):03d}.jpg", "titel": sc.get("titel", ""),
         "words": [list(w) for w in sc["words"]]} for i, sc in enumerate(scenes)]}, ensure_ascii=False), encoding="utf-8")
    print(f"Bilder: {STATS['neu']} neu erzeugt, {STATS['bibliothek']} aus der Bibliothek (Szenen gesamt: {len(scenes)})")
    return total


def render(ep, wd):
    wd.mkdir(parents=True, exist_ok=True)
    scenes = ep["szenen"]
    words = tts(" ".join(s["say"].strip() for s in scenes), wd / "voice.mp3", "waswaerewenn")
    align(scenes, words)
    total = scenes[-1]["t1"] + 1.2
    # Bilder laden (gleich = vorheriges Bild weiterführen)
    groups, cur = [], None
    for i, sc in enumerate(scenes):
        b = (sc.get("bild") or "gleich").strip()
        if b != "gleich" or cur is None:
            im = fetch(prompt_for(b, ep["figur"]), wd / "img")
            if im is None:
                raise RuntimeError(f"Bild fehlt (Szene {i + 1}): {b[:60]}")
            cur = {"img_src": im, "t0": sc["t0"], "scenes": [], "prompt": b}
            groups.append(cur)
        cur["scenes"].append(i)
        sc["_g"] = len(groups) - 1
    for gi, g in enumerate(groups):
        g["t1"] = groups[gi + 1]["t0"] if gi + 1 < len(groups) else total
        g["shot"] = Shot(g["img_src"], gi, W, H, g["prompt"])
    titles = {i: title_layer(sc["titel"]) for i, sc in enumerate(scenes) if sc.get("titel")}
    caps = [(a, z, caption_layer(t)) for sc in scenes for a, z, t in chunks(sc["words"], maxw=4, maxc=28)]
    music = wd / "music.wav"
    try:
        from video.ambient_music import build_music_loop
        build_music_loop(music, seed=ep["titel"], minutes=total / 60 + 0.3)
    except Exception as e:  # noqa: BLE001
        print("  Musik übersprungen:", e)
        music = None
    vid = wd / "video_silent.mp4"
    ff = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
                           "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-preset", "medium", "-crf", "20",
                           "-pix_fmt", "yuv420p", str(vid)], stdin=subprocess.PIPE)
    gi = si = ci = 0
    for fi in range(int(total * FPS)):
        t = fi / FPS
        while gi + 1 < len(groups) and t >= groups[gi + 1]["t0"]:
            gi += 1
        while si + 1 < len(scenes) and t >= scenes[si + 1]["t0"]:
            si += 1
        g = groups[gi]
        k = (t - g["t0"]) / max(0.1, g["t1"] - g["t0"] + XFADE)
        fr = g["shot"].frame(k, t)
        if gi > 0 and t - g["t0"] < XFADE:  # Überblendung vom vorigen Bild
            p = groups[gi - 1]
            kp = (t - p["t0"]) / max(0.1, p["t1"] - p["t0"] + XFADE)
            fr = Image.blend(p["shot"].frame(kp, t), fr, (t - g["t0"]) / XFADE)
        fr = fr.convert("RGBA")
        if si in titles:
            ts = t - scenes[si]["t0"]
            lay = titles[si]
            if ts < 0.25:  # Pop-in
                s = 0.7 + 0.3 * (ts / 0.25)
                sm = lay.resize((int(W * s), int(H * s)), Image.BILINEAR)
                sm.putalpha(sm.split()[3].point(lambda v: int(v * min(1, ts / 0.15))))
                fr.alpha_composite(sm, (int(W / 2 - W * s / 2), int(230 - 230 * s)))
            else:
                fr.alpha_composite(lay)
        while ci + 1 < len(caps) and t >= caps[ci + 1][0] - 0.05:
            ci += 1
        a, z, cl = caps[ci]
        if a - 0.05 <= t < z + 0.3:
            fr.alpha_composite(cl, (0, H - 260))
        ff.stdin.write(fr.convert("RGB").tobytes())
        if fi % (FPS * 30) == 0:
            print(f"  {t:.0f}/{total:.0f} s", flush=True)
    ff.stdin.close()
    ff.wait()
    out = wd / "video.mp4"
    inputs = ["-i", str(vid), "-i", str(wd / "voice.mp3")]
    if music and music.exists():
        inputs += ["-stream_loop", "-1", "-i", str(music)]
        af = ("[1:a]aformat=sample_rates=44100:channel_layouts=stereo[v];"
              "[2:a]aformat=sample_rates=44100:channel_layouts=stereo,volume=0.12[m];[v][m]amix=inputs=2:duration=first:normalize=0[a]")
    else:
        af = "[1:a]aformat=sample_rates=44100:channel_layouts=stereo[a]"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *inputs, "-filter_complex", af, "-map", "0:v", "-map", "[a]",
                    "-t", f"{total:.2f}", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(out)], check=True)
    # Zeitachse für die Shorts (Szenenzeiten, Bild je Szene, Untertitel-Wörter)
    (wd / "bilder").mkdir(exist_ok=True)
    for gi, g in enumerate(groups):
        g["img_src"].save(wd / "bilder" / f"{gi:03d}.jpg", quality=92)
    (wd / "timeline.json").write_text(json.dumps({"total": total, "scenes": [
        {"t0": sc["t0"], "t1": sc["t1"], "bild": f"bilder/{sc['_g']:03d}.jpg", "titel": sc.get("titel", ""),
         "words": [list(w) for w in sc["words"]]} for sc in scenes]}, ensure_ascii=False), encoding="utf-8")
    return out, total


def thumbnail(ep, wd):
    im = fetch(prompt_for(ep["thumb_bild"], ep["figur"]) + ", expressive face, close-up, high contrast", wd / "img", 1536, 864)
    im = im.resize((1280, 720), Image.LANCZOS).convert("RGBA")
    d = ImageDraw.Draw(im)
    text = ep["thumb_text"]
    size = 130
    f = font(size, "ExtraBold")
    while d.textlength(text, font=f) > 1180 and size > 60:
        size -= 8
        f = font(size, "ExtraBold")
    lines = wrap(d, text, f, 700) if d.textlength(text, font=f) > 700 else [text]
    y = 120
    for ln in lines:
        d.text((60, y), ln, font=f, fill=YELLOW, stroke_width=12, stroke_fill=BLACK)
        y += int(size * 1.05)
    p = wd / "thumb.jpg"
    im.convert("RGB").save(p, quality=92)
    return p


def publish_at(day, hhmm="17:00"):
    import datetime as dt
    from zoneinfo import ZoneInfo
    h, m = map(int, hhmm.split(":"))
    local = dt.datetime.combine(dt.date.fromisoformat(day), dt.time(h, m), ZoneInfo("Europe/Berlin"))
    return local.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def upload(path, thumb, ep, when):
    from upload.upload_video import upload as yt_upload
    desc = ep["beschreibung"].strip() + "\n\nAnimationen und Stimme mit KI-Unterstützung erstellt."
    if when == "now":
        vid = yt_upload(str(path), ep["titel"][:100], desc, ep.get("tags", []), privacy_status="public", thumbnail_path=str(thumb))
    else:
        vid = yt_upload(str(path), ep["titel"][:100], desc, ep.get("tags", []), publish_at=when, thumbnail_path=str(thumb))
    print("hochgeladen:", vid, "Veröffentlichung", when)
    return vid


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("folge", nargs="?", default="", help="Folgen-JSON; leer + --auto = nächste Folge von Claude schreiben lassen")
    ap.add_argument("--auto", action="store_true")
    ap.add_argument("--publish", default="", help="Datum YYYY-MM-DD (17 Uhr) -> geplant hochladen")
    ap.add_argument("--shorts-from", default="", help="Shorts ab diesem Datum (2/Tag, 12 und 19 Uhr) planen")
    ap.add_argument("--shorts-days", type=int, default=2)
    ap.add_argument("--time", default="17:00", help="Uhrzeit der Veröffentlichung (Berlin)")
    ap.add_argument("--no-long", action="store_true", help="ganze Folge nicht hochladen, nur die Shorts daraus (Robin 03.12.2026)")
    ap.add_argument("--render-only-upload", action="store_true", help="vorhandenes Video hochladen, nicht neu rendern")
    a = ap.parse_args()
    import projekt
    if (a.auto or a.publish or a.shorts_from) and not projekt.aktiv("yt-waswaerewenn"):
        print("Kanal-Schalter: yt-waswaerewenn ruht – nichts zu tun.")
        return
    if a.auto and not a.folge:
        from waswaerewenn.autor import next_episode
        a.folge = str(next_episode())
    ep = json.loads(Path(a.folge).read_text(encoding="utf-8"))
    wd = OUT / Path(a.folge).stem
    if a.no_long and a.shorts_from:
        from waswaerewenn.shorts import TIMES, make_shorts
        render_nur_shorts(ep, wd, len(TIMES) * a.shorts_days)
        start = a.shorts_from
        if start == "today":
            import datetime as dt
            start = dt.date.today().isoformat()
        make_shorts(ep, wd, start, a.shorts_days, upload=bool(a.publish), main_video=None, no_long=True)
        return
    if a.render_only_upload and (wd / "video.mp4").exists() and (wd / "thumb.jpg").exists():
        path, secs, thumb = wd / "video.mp4", json.loads((wd / "timeline.json").read_text(encoding="utf-8"))["total"], wd / "thumb.jpg"
    else:
        path, secs = render(ep, wd)
        thumb = thumbnail(ep, wd)
    print(f"fertig: {path} ({secs / 60:.1f} min), Titelbild {thumb}")
    vid = None
    if a.publish and not a.no_long:
        vid = upload(path, thumb, ep, "now" if a.publish == "now" else publish_at(a.publish, a.time))
    if a.shorts_from:
        from waswaerewenn.shorts import make_shorts
        start = a.shorts_from
        if start == "today":
            import datetime as dt
            start = dt.date.today().isoformat()
        make_shorts(ep, wd, start, a.shorts_days, upload=bool(a.publish), main_video=vid, no_long=a.no_long)


if __name__ == "__main__":
    main()

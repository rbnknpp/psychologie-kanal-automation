"""Streamschnitt-Look v2 (Robin 20.12.2026): Bild fuellt das Hochformat, Markenkopf, bessere Untertitel.

Auswertung 20.12. (107 Shorts): Das Spielbild war nur ein 1080x720-Streifen in der Mitte, 60 % des Bildschirms waren leer.
Untertitel kamen vom kleinen Whisper-Modell mit vielen Hoerfehlern. Neu:
  * Layout je Clip automatisch (Gesichtserkennung YuNet):
      cam   = Spiel + kleine Facecam -> Facecam oben gross, Spiel darunter (Split-Screen)
      irl   = Kamera-Szene (Villa, Just Chatting) -> Ausschnitt um die Gesichter, so gross wie moeglich
      plain = keine Gesichter -> 16:9 vergroessert, Seiten leicht beschnitten
  * Markenkopf: Logo + STREAMSCHNITT + Streamer-Schild, Hook gross (wichtigstes Wort orange), oranger Fortschrittsbalken
  * Untertitel: grosses Whisper-Modell, Namen als Vorgabe, Rechtschreibung per Claude, 1-3 Woerter, aktives Wort orange
  * Abspann (letzte 2,5 s): grosse Karte "Mehr <Streamer>? ABONNIEREN" (Robin 01.01.2027: viele Aufrufe, kaum Abos)
  * Abo-Erinnerung mitten im Clip: Pille "STREAMSCHNITT ABONNIEREN" gleitet ca. bei 40 % fuer 3 s herein,
    weil die meisten vor dem Abspann weiterwischen
Keine Unschaerfe-Hintergruende (Robin 07.12.2026).
"""
import json
import os
import re
import subprocess
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).parent
ASSETS = HERE / "assets"
ANTON = HERE.parent / "ggcuts" / "fonts" / "Anton-Regular.ttf"
ORANGE, ORANGE_ASS = (255, 106, 43), "&H002B6AFF"
BG = (17, 18, 20)
TEXT = (242, 239, 234)
HEAD_H = 300            # Markenkopf oben
SUB_FS = 92
SAFE_BOTTOM = 1400      # darunter liegen bei YouTube Titel/Kanalname


def sh(cmd, **kw):
    subprocess.run(cmd, check=True, **kw)


def duration(p):
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p)],
                         capture_output=True, text=True).stdout.strip()
    return float(out or 0)


# ---------------------------------------------------------------- Gesichter / Layout
_det = None


def faces(img):
    """[(x, y, w, h, score)] in 1920x1080-Koordinaten (YuNet, deutlich zuverlaessiger als Haar)."""
    import cv2
    global _det
    if _det is None:
        _det = cv2.FaceDetectorYN.create(str(ASSETS / "yunet.onnx"), "", (1920, 1080), 0.6)
    _det.setInputSize((img.shape[1], img.shape[0]))
    _, r = _det.detect(np.ascontiguousarray(img[:, :, ::-1]))
    return [tuple(float(v) for v in x[:4]) + (float(x[-1]),) for x in (r if r is not None else [])]


def probe_faces(video, dur, work, n=8):
    res = []
    for i in range(n):
        t = 0.4 + i * max(0.1, dur - 0.8) / (n - 1)
        jpg = work / f"probe_{i}.jpg"
        sh(["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{t:.2f}", "-i", str(video), "-frames:v", "1",
            "-vf", "scale=1920:1080", str(jpg)])
        res.append(faces(np.asarray(Image.open(jpg).convert("RGB"))))
    return res


def trim_cam(work, box, cx, fh):
    """Rand der Facecam-Box suchen (senkrechte Kante zwischen Ausschnitt-Rand und Gesicht) und Spielbild-Streifen abschneiden."""
    x, y, cw, ch = box
    try:
        g = np.mean([np.asarray(Image.open(work / f"probe_{i}.jpg").convert("L"), dtype=np.float32) for i in range(8)], axis=0)
        band = g[y:y + ch]
        if cx > 960:                                   # Facecam rechts -> linke Kante suchen
            lo, hi = x, int(cx - 1.3 * fh)
        else:
            lo, hi = int(cx + 1.3 * fh), x + cw
        if hi - lo < 8:
            return box
        col = np.abs(np.diff(band[:, lo:hi], axis=1)).mean(axis=0)
        i = int(np.argmax(col))
        if col[i] < 3 * (np.median(col) + 1e-3):
            return box
        edge = lo + i + 1
        if cx > 960:
            nx, nw = edge + 3, x + cw - edge - 3
        else:
            nx, nw = x, edge - x - 3
        if nw < 0.7 * cw:
            return box
        nh = int(nw * 620 / 1080)
        ny = int(min(max(y + (ch - nh) / 2, 0), 1080 - nh))
        print(f"  Facecam-Rand bei x={edge}: Ausschnitt {nw}x{nh}", flush=True)
        return nx, ny, nw, nh
    except Exception as e:  # noqa: BLE001
        print("  Facecam-Rand nicht bestimmt:", e, flush=True)
        return box


def plan(video, dur, work):
    """Waehlt das Layout und die Ausschnitte (feste Werte je Clip, damit nichts wackelt)."""
    probes = probe_faces(video, dur, work)
    # Facecam = kleines Gesicht in einer oberen Ecke; alles andere ist Teil der Szene (IRL, auch kleine Gesichter)
    corner = lambda f: f[3] < 190 and (f[0] + f[2] / 2 > 1440 or f[0] + f[2] / 2 < 480) and f[1] + f[3] / 2 < 420
    small = [[f for f in p if corner(f)] for p in probes]
    big = [[f for f in p if not corner(f) and f[3] >= 60] for p in probes]
    n_small = sum(1 for s in small if s)
    n_big = sum(1 for b in big if b)
    print(f"  Layout-Probe: Facecam {n_small}/8, Kamera-Szene {n_big}/8", flush=True)
    if n_big >= 4 and n_big >= n_small:
        fs = [f for b in big for f in b]
        lefts = sorted(f[0] for f in fs)
        rights = sorted(f[0] + f[2] for f in fs)
        lo, hi = lefts[int(0.1 * (len(lefts) - 1))], rights[int(0.9 * (len(rights) - 1))]
        fw = float(np.median([f[2] for f in fs]))
        cw = int(min(1280, max(864, hi - lo + 1.0 * fw)))
        cx = (lo + hi) / 2
        x = int(min(max(cx - cw / 2, 0), 1920 - cw))
        main = max(fs, key=lambda f: f[2] * f[3])          # groesstes Gesicht = meist der Streamer
        foc = ((main[0] + main[2] / 2 - x) / cw, (main[1] + main[3] / 2) / 1080)
        return {"mode": "irl", "crop": (x, 0, cw, 1080), "focus": foc}
    if n_small >= 4:
        fs = [max(s, key=lambda f: f[4]) for s in small if s]
        cx = float(np.median([f[0] + f[2] / 2 for f in fs]))
        cy = float(np.median([f[1] + f[3] / 2 for f in fs]))
        fh = float(np.median([f[3] for f in fs]))
        ch = int(min(520, max(200, fh * 2.7)))
        cw = int(ch * 1080 / 620)
        x = int(min(max(cx - cw / 2, 0), 1920 - cw))
        y = int(min(max(cy + 0.15 * fh - ch / 2, 0), 1080 - ch))
        x, y, cw, ch = trim_cam(work, (x, y, cw, ch), cx, fh)
        # Spielausschnitt: Bildmitte, aber nicht in die Facecam hinein
        gw = int(1080 * 1080 / 992)
        gx = 960 - gw / 2
        if cx > 960:
            gx = min(gx, x - gw + 40)
        else:
            gx = max(gx, x + cw - 40)
        gx = int(min(max(gx, 0), 1920 - gw))
        return {"mode": "cam", "cam": (x, y, cw, ch), "game": (gx, 0, gw, 1080),
                "focus": ((cx - x) / cw, (cy - y) / ch)}
    return {"mode": "plain", "crop": (320, 0, 1280, 1080)}


# ---------------------------------------------------------------- Grafiken
def font(size, wght=None, path=None):
    f = ImageFont.truetype(str(path or ASSETS / "InterTight.ttf"), size)
    if wght:
        try:
            f.set_variation_by_axes([wght])
        except Exception:  # noqa: BLE001
            pass
    return f


def split_hook(hook):
    """'Rewi gegen den *Salat*' -> [(wort, hervorgehoben)]. Ohne Sternchen: kein Wort hervorgehoben."""
    out, on = [], False
    for w in hook.replace("**", "*").split():
        w2 = w.lstrip("„\"(")
        if w2.startswith("*"):
            on = True
        ends = "*" in w2.lstrip("*")
        out.append((w.replace("*", ""), on))
        if ends:
            on = False
    return out


UMLAUT_FIX = [("GERAEUSCH", "GERÄUSCH"), ("SAEGE", "SÄGE"), ("FUER", "FÜR"), ("UEBER", "ÜBER"), ("MUESS", "MÜSS"),
              ("WAEHR", "WÄHR"), ("KOENN", "KÖNN"), ("HOER", "HÖR"), ("SCHOEN", "SCHÖN"), ("GROESS", "GRÖSS"), ("AERGER", "ÄRGER"),
              ("FAELL", "FÄLL"), ("LAEUFT", "LÄUFT"), ("DRUECK", "DRÜCK"), ("ZURUECK", "ZURÜCK"), ("WUET", "WÜT"), ("RAEUM", "RÄUM")]


def header_png(path, hook, streamer, serie=""):
    for a_, b_ in UMLAUT_FIX:
        hook = hook.upper().replace(a_, b_)            # Kopfzeile ist ohnehin in Grossbuchstaben
    im = Image.new("RGBA", (1080, HEAD_H), BG + (255,))
    d = ImageDraw.Draw(im)
    logo = Image.open(ASSETS / "logo.png").convert("RGBA").resize((64, 64), Image.LANCZOS)
    im.alpha_composite(logo, (40, 26))
    fw = font(32, 800)
    d.text((112, 58), "STREAM", font=fw, fill=TEXT, anchor="lm")
    d.text((112 + d.textlength("STREAM", font=fw), 58), "SCHNITT", font=fw, fill=ORANGE, anchor="lm")
    # Streamer-Schild rechts
    fp = font(28, 800)
    name = streamer.upper()
    tw = d.textlength(name, font=fp)
    x1 = 1040
    d.rounded_rectangle([x1 - tw - 44, 36, x1, 82], radius=23, fill=ORANGE)
    d.text((x1 - tw / 2 - 22, 59), name, font=fp, fill=BG, anchor="mm")
    if serie:                                          # Serien-Schild links daneben, z. B. "ARK VILLA #53"
        fs, t, rechts = font(28, 800), serie.upper(), x1 - tw - 44 - 14
        sw = d.textlength(t, font=fs)
        d.rounded_rectangle([rechts - sw - 40, 36, rechts, 82], radius=23, outline=ORANGE, width=3)
        d.text((rechts - sw / 2 - 20, 59), t, font=fs, fill=TEXT, anchor="mm")
    # Hook: Anton, max. 2 Zeilen, wichtigstes Wort orange
    words = split_hook(hook.upper())
    size = 84
    while True:
        fa = ImageFont.truetype(str(ANTON), size)
        lines, cur = [], []
        for w, h in words:
            test = " ".join(x for x, _ in cur + [(w, h)])
            if cur and d.textlength(test, font=fa) > 980:
                lines.append(cur)
                cur = [(w, h)]
            else:
                cur.append((w, h))
        lines.append(cur)
        if len(lines) <= 2 or size <= 52:
            break
        size -= 4
    lh = size * 1.12
    top = 104 + (HEAD_H - 104 - 14 - lh * len(lines)) / 2
    for i, ln in enumerate(lines):
        full = " ".join(w for w, _ in ln)
        x = 540 - d.textlength(full, font=fa) / 2
        y = top + i * lh
        for j, (w, h) in enumerate(ln):
            t = w + (" " if j < len(ln) - 1 else "")
            d.text((x, y), t, font=fa, fill=ORANGE if h else TEXT)
            x += d.textlength(t, font=fa)
    im.save(path)


def endcard_png(path, streamer, y):
    """Abspann: grosse Karte mit Logo, Frage und Abo-Knopf (auf YouTube heisst der Knopf "Abonnieren")."""
    y = min(y, SAFE_BOTTOM - 330)
    im = Image.new("RGBA", (1080, 1920), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle([90, y, 990, y + 310], radius=44, fill=BG + (245,), outline=ORANGE, width=6)
    logo = Image.open(ASSETS / "logo.png").convert("RGBA").resize((120, 120), Image.LANCZOS)
    im.alpha_composite(logo, (130, y + 35))
    fq = font(50, 800)
    frage = f"Mehr {streamer}?"
    while d.textlength(frage, font=fq) > 680 and fq.size > 34:
        fq = font(fq.size - 2, 800)
    d.text((280, y + 70), frage, font=fq, fill=TEXT, anchor="lm")
    d.text((280, y + 125), "Jeden Tag neue Clips", font=font(34, 600), fill=(170, 170, 170), anchor="lm")
    d.rounded_rectangle([130, y + 185, 950, y + 275], radius=45, fill=ORANGE)
    d.text((540, y + 230), "STREAMSCHNITT ABONNIEREN", font=font(44, 900), fill=BG, anchor="mm")
    im.save(path)


def abo_png(path):
    """Kleine Abo-Erinnerung mitten im Clip (gleitet von rechts herein)."""
    fw = font(36, 900)
    t1, t2 = "STREAM", "SCHNITT"
    d0 = ImageDraw.Draw(Image.new("RGBA", (10, 10)))
    tw = d0.textlength(t1 + t2, font=fw)
    w = int(40 + 64 + 20 + max(tw, d0.textlength("ABONNIEREN", font=font(30, 900))) + 50)
    im = Image.new("RGBA", (w, 120), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle([0, 0, w - 1, 119], radius=60, fill=BG + (235,), outline=ORANGE, width=4)
    logo = Image.open(ASSETS / "logo.png").convert("RGBA").resize((72, 72), Image.LANCZOS)
    im.alpha_composite(logo, (28, 24))
    d.text((116, 42), t1, font=fw, fill=TEXT, anchor="lm")
    d.text((116 + d.textlength(t1, font=fw), 42), t2, font=fw, fill=ORANGE, anchor="lm")
    d.text((116, 84), "ABONNIEREN", font=font(30, 900), fill=ORANGE, anchor="lm")
    im.save(path)
    return w


# ---------------------------------------------------------------- Untertitel
_wm = {}


def whisper(name):
    if name not in _wm:
        from faster_whisper import WhisperModel
        _wm[name] = WhisperModel(name, device="cpu", compute_type="int8")
    return _wm[name]


def fix_words(words, context):
    """Hoerfehler per Claude korrigieren (gleiche Wortanzahl -> Zeitstempel bleiben). Bei Fehlern unveraendert."""
    if not os.environ.get("ANTHROPIC_API_KEY") or not words:
        return words
    try:
        import anthropic
        prompt = f"""Das ist ein automatisches Transkript (Wort fuer Wort) aus einem deutschen Twitch-Stream. Kontext: {context}
Korrigiere nur eindeutige Hoerfehler und Rechtschreibung (Namen der Streamer richtig schreiben, Umlaute, Gross/Klein egal).
Erfinde nichts dazu, lass nichts weg: GENAU {len(words)} Eintraege, gleiche Reihenfolge, ein Wort pro Eintrag.
Nur JSON: {{"w": [...]}}
{json.dumps(words, ensure_ascii=False)}"""
        msg = anthropic.Anthropic().messages.create(model=os.environ.get("ANTHROPIC_MODEL", "claude-sonnet-5"),
                                                    max_tokens=4000, messages=[{"role": "user", "content": prompt}])
        txt = "".join(getattr(b, "text", "") for b in msg.content if getattr(b, "type", "") == "text")
        new = json.loads(txt[txt.find("{"):txt.rfind("}") + 1])["w"]
        if len(new) == len(words) and all(isinstance(x, str) and x.strip() for x in new):
            changed = [(a, b) for a, b in zip(words, new) if a.strip(".,!?").lower() != b.strip(".,!?").lower()]
            if changed:
                print("  Untertitel korrigiert:", changed[:12], flush=True)
            return [x.strip() for x in new]
    except Exception as e:  # noqa: BLE001
        print("  Untertitel-Korrektur uebersprungen:", e, flush=True)
    return words


def ass_time(t):
    t = max(0.0, t)
    return f"{int(t // 3600)}:{int(t % 3600 // 60):02d}:{t % 60:05.2f}"


def text_w(txt, size):
    f = ImageFont.truetype(str(ANTON), size)
    return f.getlength(txt) + len(txt) * 1 + 16


def subtitles(src, ass, sub_y, context, names, size=SUB_FS, spikes=()):
    model = os.environ.get("WHISPER_SUB_MODEL", "large-v3-turbo")
    segs, _ = whisper(model).transcribe(str(src), language="de", word_timestamps=True, vad_filter=True,
                                        initial_prompt=f"Twitch-Stream. Namen: {', '.join(names)}.", condition_on_previous_text=False)
    wl = [w for s in segs for w in s.words if w.word.strip()]
    texts = fix_words([w.word.strip() for w in wl], context)
    words = [(w.start, w.end, t.upper()) for w, t in zip(wl, texts)]
    head = f"""[Script Info]
PlayResX: 1080
PlayResY: 1920
WrapStyle: 2
[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: W,Anton,{size},&H00EAEFF2,&H00EAEFF2,&H00141211,&H96000000,0,0,0,0,100,100,1,0,1,7,3,5,40,40,0,1
[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    # Gruppen: max. 3 Woerter / 18 Zeichen, neue Gruppe nach Sprechpause > 0,5 s
    groups, cur = [], []
    for w in words:
        if cur and (len(cur) >= 3 or len(" ".join(x[2] for x in cur + [w])) > 18 or w[0] - cur[-1][1] > 0.5):
            groups.append(cur)
            cur = []
        cur.append(w)
    if cur:
        groups.append(cur)
    ev = []
    for gi, grp in enumerate(groups):
        g_end = grp[-1][1] + 0.25
        if gi + 1 < len(groups):
            g_end = min(g_end, groups[gi + 1][0][0])
        plain = " ".join(x[2] for x in grp)
        fs = size
        while fs > 56 and text_w(plain, fs) > 900:
            fs -= 2
        loud = any(sp - 0.3 <= grp[0][0] <= sp + 1.0 or grp[0][0] <= sp <= grp[-1][1] for sp in spikes)
        if loud:                                         # laute Stelle: Untertitel groesser
            fs = min(int(fs * 1.25), fs + 26)
            while fs > 60 and text_w(plain, fs) > 960:
                fs -= 2
        for k, w in enumerate(grp):
            ws = w[0] if k else max(0.0, w[0] - 0.05)       # Gruppe minimal frueher zeigen -> wirkt synchron
            we = grp[k + 1][0] if k + 1 < len(grp) else g_end
            pop = "\\fscx86\\fscy86\\t(0,90,\\fscx100\\fscy100)" if k == 0 else ""
            txt = " ".join((f"{{\\c{ORANGE_ASS}}}" + x[2] + "{\\c&H00EAEFF2&}") if x is w else x[2] for x in grp)
            ev.append(f"Dialogue: 0,{ass_time(ws)},{ass_time(max(we, ws + 0.06))},W,,0,0,0,,"
                      f"{{\\pos(540,{sub_y})\\fs{fs}{pop}}}{txt}")
    ass.write_text(head + "\n".join(ev), encoding="utf-8")
    return " ".join(t for _, _, t in words)


# ---------------------------------------------------------------- Laute Momente -> Zoom (Robin 20.12.2026)
def loud_spikes(raw, dur, max_n=4, gap=2.5):
    """Zeitpunkte, an denen es ploetzlich laut wird (Schrei, Lachen, Ausraster)."""
    pcm = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", str(raw), "-ac", "1", "-ar", "8000", "-f", "s16le", "-"],
                         capture_output=True, check=True).stdout
    a = np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768
    n = 800                                    # 0,1 s
    if len(a) < n * 20:
        return []
    rms = np.sqrt(np.add.reduceat(a * a, np.arange(0, len(a) - n, n)) / n)
    med = float(np.median(rms)) + 1e-4
    before = np.array([rms[max(0, i - 15):max(1, i - 3)].mean() for i in range(len(rms))])
    score = rms / (before + 1e-4)              # Sprung gegenueber der Sekunde davor
    picks = []
    for i in np.argsort(-score):
        t = i * 0.1
        if rms[i] < 2.2 * med or score[i] < 2.0 or t < 0.8 or t > dur - 2.0:
            continue
        if all(abs(t - q) >= gap for q in picks):
            picks.append(round(t, 2))
        if len(picks) >= max_n:
            break
    return sorted(picks)


def zoom_expr(spikes, amount=0.22, hold=0.9):
    """Faktor ueber die Zeit (Variable it = Zeit im Clip): schnell rein (0,08 s), kurz halten, weich raus (0,2 s)."""
    if not spikes:
        return "1"
    parts = [f"clip((it-{a - 0.05:.2f})/0.08\\,0\\,1)*clip(({a + hold:.2f}-it)/0.2\\,0\\,1)" for a in spikes]
    return f"1+{amount}*min(1\\,{'+'.join(parts)})"


def zoomed(ow, oh, spikes, focus):
    """Panel (ow x oh) bei lauten Momenten auf den Fokus (Gesicht) heranzoomen. zoompan haelt die Bildgroesse fest
    (scale mit eval=frame aenderte sie -> Cloud-ffmpeg brach mit "Error reinitializing filters" ab). Doppelte
    Aufloesung vorher, damit der Zoom nicht ruckelt."""
    if not spikes:
        return ""
    z = zoom_expr(spikes)
    fx, fy = (min(max(v, 0.0), 1.0) for v in focus)
    return (f",scale={ow * 2}:{oh * 2}:flags=bicubic,"
            f"zoompan=z='{z}':x='(iw-iw/zoom)*{fx:.3f}':y='(ih-ih/zoom)*{fy:.3f}':d=1:s={ow}x{oh}:fps=30")


# ---------------------------------------------------------------- Rendern
EXPORT = ["-c:v", "libx264", "-preset", "medium", "-crf", "18", "-profile:v", "high", "-pix_fmt", "yuv420p",
          "-r", "30", "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-movflags", "+faststart"]


def build_graph(p, spikes, foc, head, end, ass, dur, use_zoom=True, use_bar=True, use_movie=True, abo=None):
    """Filtergraph fuer das fertige Hochformat. Schalter fuer die Rueckfall-Varianten (siehe render)."""
    sp = spikes if use_zoom else []
    if p["mode"] == "cam":
        x, y, w, h = p["cam"]
        gx, gy, gw, gh = p["game"]
        fc = (f"[0:v]fps=30,scale=1920:1080,setsar=1,split=2[a][b];[a]crop={w}:{h}:{x}:{y},scale=1080:620:flags=lanczos{zoomed(1080, 620, sp, foc)}[cam];"
              f"[b]crop={gw}:{gh}:{gx}:{gy},scale=1080:992:flags=lanczos[game];"
              f"color=c=0x111214:s=1080x1920:r=30[bg];[bg][cam]overlay=0:{HEAD_H}:shortest=1[t1];"
              f"[t1][game]overlay=0:{HEAD_H + 628}[t2]")
        bars = [HEAD_H + 620]
    else:
        x, y, w, h = p["crop"]
        vh = p["vh"]
        zf = zoomed(1080, vh, sp, foc if p["mode"] == "irl" else (0.5, 0.5))
        fc = (f"[0:v]fps=30,scale=1920:1080,setsar=1,crop={w}:{h}:{x}:{y},scale=1080:{vh}:flags=lanczos{zf}[v0];"
              f"color=c=0x111214:s=1080x1920:r=30[bg];[bg][v0]overlay=0:{HEAD_H + 8}:shortest=1[t2]")
        bars = [HEAD_H + 8 + vh]
    t0 = max(0.0, dur - 2.5)
    lines = "".join(f",drawbox=x=0:y={b}:w=1080:h=8:color=0xFF6A2B:t=fill" for b in bars)
    # Fortschrittsbalken: orange Leiste gleitet von links herein. (drawbox mit w=f(t) brach im Cloud-ffmpeg ab,
    # weil t beim Einrichten unbekannt ist.)
    bar = "null"
    if use_movie:
        # Grafiken als Einzelbild per movie= (overlay wiederholt das letzte Bild)
        pb = (f";color=c=0xFF6A2B:s=1080x10:r=30[pb];[t3][pb]overlay=x='if(isnan(t)\\,-1080\\,-1080+1080*min(1\\,t/{dur:.2f}))':y=0:"
              f"shortest=1[t3b]") if use_bar else ";[t3]null[t3b]"
        fc += (f";movie={head.name},format=rgba[hd];[t2][hd]overlay=0:0[t3]{pb};[t3b]{bar}{lines},ass={ass.name}:fontsdir=fonts[t4];"
               f"movie={end.name},format=rgba[ec];[t4][ec]overlay=0:0:enable='gte(t,{t0:.2f})'[t5]")
        if abo and dur >= 9:
            name, aw, ay = abo
            ta = min(max(4.0, dur * 0.4), dur - 5.5)
            xe = 1080 - aw - 30
            # gleitet in 0,3 s herein, bleibt 2,4 s, gleitet in 0,3 s wieder hinaus
            fc += (f";movie={name},format=rgba[ab];[t5][ab]overlay=y={ay}:x='if(lt(t\\,{ta + 0.3:.2f})\\,1080-(1080-{xe})*(t-{ta:.2f})/0.3\\,"
                   f"if(lt(t\\,{ta + 2.7:.2f})\\,{xe}\\,{xe}+(1080-{xe})*(t-{ta + 2.7:.2f})/0.3))':enable='between(t,{ta:.2f},{ta + 3:.2f})'[t6];"
                   f"[t6]format=yuv420p[v]")
        else:
            fc += ";[t5]format=yuv420p[v]"
        return fc, []
    # einfachste Variante: Grafiken als normale Eingaben
    fc += (f";[1:v]format=rgba[hd];[t2][hd]overlay=0:0:eof_action=repeat[t3];[t3]{bar}{lines},ass={ass.name}:fontsdir=fonts,"
           f"format=yuv420p[v]")
    return fc, ["-i", head.name]


def render(raw, out, work, hook, streamer, context="", names=(), serie=None):
    """raw (16:9 Ausschnitt vom VOD) -> out (1080x1920). Gibt (Untertiteltext, Layout) zurueck."""
    work = Path(work)
    # Vorstufe: Rohclip vereinheitlichen (1920x1080, 30 fps, yuv420p)
    norm = work / f"{Path(out).stem}_norm.mp4"
    sh(["ffmpeg", "-y", "-loglevel", "error", "-i", str(Path(raw).resolve()), "-vf",
        "fps=30,scale=1920:1080:flags=lanczos,setsar=1,format=yuv420p", "-c:v", "libx264", "-preset", "veryfast", "-crf", "14",
        "-c:a", "aac", "-b:a", "192k", "-ar", "48000", str(norm)])
    raw = norm
    dur = duration(raw)
    p = plan(raw, dur, work)
    print("  Layout:", p, flush=True)
    stem = Path(out).stem
    head, end, ass = work / f"{stem}_head.png", work / f"{stem}_end.png", work / f"{stem}.ass"
    abo_p = work / f"{stem}_abo.png"
    abo = (abo_p.name, abo_png(abo_p), HEAD_H + 40)
    header_png(head, hook, streamer, f"{serie[1].replace('Rewi ', '')} #{serie[2]}" if serie else "")
    spikes = [float(t) for t in loud_spikes(raw, dur)]
    print("  Zoom bei lauten Momenten:", spikes, flush=True)
    foc = p.get("focus", (0.5, 0.45))
    if p["mode"] == "cam":
        sub_y, below, top, vh = HEAD_H + 624, False, 0, 0
    else:
        x, y, w, h = p["crop"]
        vh = min(int(round(1080 * h / w / 2) * 2), 1380)
        p["vh"] = vh
        top = HEAD_H + 8
        # Untertitel unter dem Bild auf ruhigem Grund, wenn Platz ist; sonst im unteren Bilddrittel
        sub_y = top + vh + 100 if top + vh + 100 <= SAFE_BOTTOM - 40 else min(top + vh - 150, SAFE_BOTTOM - 60)
        below = sub_y > top + vh
    endcard_png(end, serie[1] if serie else streamer, 1250 if p["mode"] == "cam" else (min(top + vh + 40, 1250) if below else max(HEAD_H + 200, top + vh - 210)))
    text = subtitles(raw, ass, sub_y, context, [streamer, *names], size=104 if below else SUB_FS, spikes=spikes)
    fonts = work / "fonts"
    fonts.mkdir(exist_ok=True)
    (fonts / "Anton-Regular.ttf").write_bytes(ANTON.read_bytes())
    # Cloud-ffmpeg (master) brach am 20.12. mehrfach mit "Error reinitializing filters" ab. Darum Varianten von voll bis
    # einfach; die genaue Meldung landet im Log, damit sich die Ursache finden laesst.
    variants = [dict(), dict(use_zoom=False), dict(use_zoom=False, use_bar=False),
                dict(use_zoom=False, use_bar=False, use_movie=False)]
    last = None
    for i, v in enumerate(variants):
        fc, extra = build_graph(p, spikes, foc, head, end, ass, dur, abo=abo, **v)
        r = subprocess.run(["ffmpeg", "-y", "-loglevel", "warning", "-i", str(Path(raw).resolve()), *extra,
                            "-filter_complex", fc, "-map", "[v]", "-map", "0:a", "-t", f"{dur:.2f}", *EXPORT,
                            str(Path(out).resolve())], cwd=work, capture_output=True, text=True)
        if r.returncode == 0:
            if i:
                print(f"  Rendern klappte erst mit Variante {i} ({v})", flush=True)
            break
        last = r.stderr
        print(f"  Rendern Variante {i} ({v}) fehlgeschlagen:\n    " + "\n    ".join(r.stderr.strip().splitlines()[-12:]), flush=True)
    else:
        raise RuntimeError("Rendern fehlgeschlagen: " + (last or "")[-400:])
    norm.unlink(missing_ok=True)
    return text, p["mode"]


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("raw")
    ap.add_argument("out")
    ap.add_argument("--hook", default="Rewi gegen den *Salat* – wer gewinnt?")
    ap.add_argument("--streamer", default="Rewinside")
    a = ap.parse_args()
    w = Path(a.out).resolve().parent / "work"
    w.mkdir(exist_ok=True)
    print(render(a.raw, a.out, w, a.hook, a.streamer, names=["Rewi", "Trymacs", "Eli", "Zarbex", "Max", "Kevin"]))

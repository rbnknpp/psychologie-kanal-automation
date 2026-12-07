"""Streamschnitt-Effekte fuer Langvideos (16:9): Intro, Countdown-Karten, Bauchbinde, Untertitel, Zoom + Text-Popup
am lautesten Moment, Outro, Qualitaetspruefung je Clip (Schwarzbild, Standbild, Unschaerfe).

Alles mit ffmpeg + libass + eigenen Sounds (keine fremden Memes, Musik oder Sounds -> kein Content-ID-Risiko).
Robin 07.12.2026: Zuschauer beschweren sich ueber die Langvideos (schwarze/verschwommene Stellen, keine Abwechslung).
"""
import json
import os
import re
import subprocess
from pathlib import Path

W, H, FPS = 1920, 1080, 30
BG = "0x16171A"                     # Graphit
ORANGE = "&H001A6AFF"               # Signal-Orange (#FF6A1A) im ASS-Format &HAABBGGRR
WHITE, BLACK = "&H00FFFFFF", "&H00000000"
ENC = ["-r", str(FPS), "-fps_mode", "cfr", "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p",
       "-g", "60", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
       "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2"]
POPUP_FALLBACK = ["NEIN!", "WAS?!", "OHA!", "DIGGA!", "AUA!", "LOL"]


def sh(cmd, **kw):
    print("  $", " ".join(str(c) for c in cmd)[:220], flush=True)
    subprocess.run([str(c) for c in cmd], check=True, **kw)


def duration(p):
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p)],
                         capture_output=True, text=True).stdout
    return float(out or 0)


def esc(t):
    """Text fuer ASS: geschweifte Klammern/Backslashes entschaerfen."""
    return (t or "").replace("\\", "").replace("{", "(").replace("}", ")").replace("\n", " ").strip()


def t_ass(t):
    t = max(0.0, t)
    return f"{int(t // 3600)}:{int(t % 3600 // 60):02d}:{t % 60:05.2f}"


ASS_HEAD = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {W}
PlayResY: {H}
WrapStyle: 2
ScaledBorderAndShadow: yes
[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Big,Anton,190,{WHITE},{WHITE},{BLACK},&H80000000,0,0,0,0,100,100,2,0,1,0,0,5,60,60,0,1
Style: Mid,Anton,84,{WHITE},{WHITE},{BLACK},&H80000000,0,0,0,0,100,100,1,0,1,0,0,5,120,120,0,1
Style: Small,Anton,56,{ORANGE},{ORANGE},{BLACK},&H80000000,0,0,0,0,100,100,3,0,1,0,0,5,60,60,0,1
Style: Sub,Anton,70,{WHITE},{WHITE},{BLACK},&H96000000,0,0,0,0,100,100,1,0,1,5,2,2,120,120,70,1
Style: Name,Anton,44,{WHITE},{WHITE},{BLACK},&H00000000,0,0,0,0,100,100,1,0,1,0,0,7,0,0,0,1
Style: Pop,Anton,150,{ORANGE},{ORANGE},{BLACK},&H96000000,0,0,0,0,100,100,2,0,1,9,4,5,0,0,0,1
Style: Shape,Anton,10,{ORANGE},{ORANGE},{ORANGE},&H00000000,0,0,0,0,100,100,0,0,1,0,0,7,0,0,0,1
[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""


def rect(w, h):
    return f"m 0 0 l {w} 0 l {w} {h} l 0 {h}"


def wrap(text, max_chars=28):
    words, lines, cur = esc(text).split(), [], ""
    for w in words:
        if cur and len(cur) + 1 + len(w) > max_chars:
            lines.append(cur)
            cur = w
        else:
            cur = (cur + " " + w).strip()
    if cur:
        lines.append(cur)
    return "\\N".join(lines[:2])


# ------------------------------------------------------------------ Sounds (selbst erzeugt)
def whoosh(out, dur):
    """Rauschen mit Lautstaerke-Bogen + Tiefpass: ein kurzes Wusch fuer Uebergaenge, Rest Stille."""
    sh(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", f"anoisesrc=d=0.55:c=pink:a=0.6:r=48000",
        "-f", "lavfi", "-i", f"anullsrc=r=48000:cl=stereo:d={dur}",
        "-filter_complex", "[0:a]highpass=f=300,lowpass=f=3500,afade=t=in:d=0.28:curve=exp,afade=t=out:st=0.28:d=0.27,"
        "aformat=channel_layouts=stereo,volume=0.55[w];[w][1:a]amix=inputs=2:duration=longest:normalize=0[a]",
        "-map", "[a]", "-t", str(dur), "-c:a", "pcm_s16le", str(out)])


# ------------------------------------------------------------------ Karten (Intro, Countdown, Outro)
def card(out, work, big, mid="", small="", dur=1.8):
    """Graphit-Karte: oranger Balken faehrt durchs Bild, grosser Text springt rein, Wusch-Sound."""
    ev = [
        # Balken von links nach rechts (Wischeffekt), danach schmaler Akzent unten
        f"Dialogue: 0,{t_ass(0)},{t_ass(0.45)},Shape,,0,0,0,,{{\\p1\\move(-2200,0,{W + 50},0,0,450)}}{rect(2100, H)}",
        f"Dialogue: 0,{t_ass(0.35)},{t_ass(dur)},Shape,,0,0,0,,{{\\p1\\pos(0,{H - 22})\\fad(150,200)}}{rect(W, 22)}",
        f"Dialogue: 1,{t_ass(0.30)},{t_ass(dur)},Big,,0,0,0,,{{\\pos({W // 2},{430 if mid else 520})\\fad(0,200)"
        f"\\fscx40\\fscy40\\t(0,180,\\fscx110\\fscy110)\\t(180,300,\\fscx100\\fscy100)}}{esc(big)}",
    ]
    if mid:
        ev.append(f"Dialogue: 1,{t_ass(0.45)},{t_ass(dur)},Mid,,0,0,0,,{{\\move({W // 2},700,{W // 2},640,0,250)\\fad(200,200)}}"
                  f"{wrap(mid)}")
    if small:
        ev.append(f"Dialogue: 1,{t_ass(0.55)},{t_ass(dur)},Small,,0,0,0,,{{\\pos({W // 2},{860 if mid else 700})\\fad(250,200)}}"
                  f"{esc(small)}")
    ass = Path(work) / (Path(out).stem + ".ass")
    ass.write_text(ASS_HEAD + "\n".join(ev), encoding="utf-8")
    snd = Path(work) / (Path(out).stem + "_w.wav")
    whoosh(snd, dur)
    sh(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", f"color=c={BG}:s={W}x{H}:r={FPS}:d={dur}",
        "-i", snd.name, "-vf", f"ass={ass.name}:fontsdir=fonts", "-map", "0:v", "-map", "1:a", "-shortest", *ENC,
        Path(out).name], cwd=work)
    snd.unlink(missing_ok=True)
    return Path(out)


# ------------------------------------------------------------------ Analyse eines Clips
def peak_time(src, guard=1.2):
    """Zeitpunkt (s) der lautesten 0,5 s im Clip (Reaktion/Lacher) – dort Zoom + Popup."""
    import numpy as np
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(src), "-ac", "1", "-ar", "8000", "-f", "s16le", "-"],
                         capture_output=True).stdout
    a = np.frombuffer(raw, dtype=np.int16).astype(np.float32)
    if a.size < 8000 * 3:
        return None
    win = 4000
    rms = np.sqrt(np.convolve(a * a, np.ones(win) / win, mode="valid"))
    lo, hi = int(guard * 8000), max(int(guard * 8000) + 1, rms.size - int(2.0 * 8000))
    return float((lo + int(np.argmax(rms[lo:hi]))) / 8000)


def quality(path, blur_thr=None):
    """Prueft einen fertigen Clip: Schwarzbild >0,5 s, Standbild >4 s, ueberwiegend unscharf (z. B. Streamer-Sichtschutz).
    Gibt (problem|None, info) zurueck."""
    log = subprocess.run(["ffmpeg", "-hide_banner", "-i", str(path), "-vf",
                          "blackdetect=d=0.5:pix_th=0.08,freezedetect=n=0.002:d=4", "-an", "-f", "null", "-"],
                         capture_output=True, text=True).stderr
    if re.search(r"error while decoding|Invalid data found|corrupt", log, re.I):
        return "Decoder-Fehler", {}
    if "black_start" in log:
        return "Schwarzbild " + re.findall(r"black_start:[\d.]+", log)[0], {}
    if "freeze_start" in log:
        return "Standbild " + re.findall(r"freeze_start: ?[\d.]+", log)[0], {}
    # Schaerfe: Laplace-Varianz je Sekunde (640x360 Graustufen)
    try:
        import cv2
        import numpy as np
        raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-vf", "fps=1,scale=640:360,format=gray",
                              "-f", "rawvideo", "-"], capture_output=True).stdout
        frames = np.frombuffer(raw, dtype=np.uint8)
        n = frames.size // (640 * 360)
        if n:
            frames = frames[: n * 640 * 360].reshape(n, 360, 640)
            sharp = [float(cv2.Laplacian(f, cv2.CV_64F).var()) for f in frames]
            thr = blur_thr if blur_thr is not None else float(os.environ.get("BLUR_THR", "25"))
            low = sum(1 for s in sharp if s < thr) / n
            info = {"schaerfe_median": round(sorted(sharp)[n // 2], 1), "unscharf_anteil": round(low, 2)}
            print(f"  Schaerfe: Median {info['schaerfe_median']}, unscharf {low:.0%}", flush=True)
            if low > 0.35:
                return f"unscharf ({low:.0%} der Sekunden)", info
            return None, info
    except Exception as e:  # noqa: BLE001
        print("  Schaerfe-Pruefung uebersprungen:", e, flush=True)
    return None, {}


def popup_words(clips):
    """Ein Claude-Aufruf fuer alle Clips: je ein kurzes Reaktionswort (Meme-Stil, selbst geschrieben)."""
    try:
        import anthropic
        liste = "\n".join(f"{i}: Hook={c.get('hook')!r}; Beschreibung={c.get('caption')!r}" for i, c in enumerate(clips))
        msg = anthropic.Anthropic().messages.create(
            model=os.environ.get("ANTHROPIC_MODEL", "claude-sonnet-5"), max_tokens=800,
            messages=[{"role": "user", "content": (
                "Fuer deutsche Stream-Highlight-Clips: Schreib je Clip EIN kurzes Reaktions-Popup im Meme-Stil "
                "(1-2 Woerter, GROSSBUCHSTABEN, max. 12 Zeichen, z. B. 'NEIN!', 'DIGGA', 'AUA', 'GEHT LOS'), "
                "passend zur Situation, nicht beleidigend, keine Emojis.\n" + liste +
                '\nNur JSON: {"0":"...","1":"..."}')}])
        txt = "".join(getattr(x, "text", "") for x in msg.content if getattr(x, "type", "") == "text")
        d = json.loads(txt[txt.find("{"):txt.rfind("}") + 1])
        return [esc(str(d.get(str(i)) or POPUP_FALLBACK[i % len(POPUP_FALLBACK)]))[:14].upper() for i in range(len(clips))]
    except Exception as e:  # noqa: BLE001
        print("  Popup-Woerter: Fallback", e, flush=True)
        return [POPUP_FALLBACK[i % len(POPUP_FALLBACK)] for i in range(len(clips))]


# ------------------------------------------------------------------ Clip veredeln
def clip_ass(path, words, name_line, peak, popup):
    ev = []
    # Bauchbinde: Balken + Name faehrt rein (0,3-4 s)
    bw = int(len(esc(name_line)) * 19 + 70)
    ev.append(f"Dialogue: 1,{t_ass(0.3)},{t_ass(4.0)},Shape,,0,0,0,,{{\\p1\\c&H001A1716&\\1a&H20&\\move(-{bw},64,0,64,0,250)"
              f"\\fad(0,250)}}{rect(bw, 76)}")
    ev.append(f"Dialogue: 2,{t_ass(0.3)},{t_ass(4.0)},Shape,,0,0,0,,{{\\p1\\move(-{bw},64,0,64,0,250)\\fad(0,250)}}{rect(12, 76)}")
    ev.append(f"Dialogue: 2,{t_ass(0.3)},{t_ass(4.0)},Name,,0,0,0,,{{\\move(-{bw - 34},74,34,74,0,250)\\fad(0,250)}}"
              f"{esc(name_line)}")
    # Untertitel: 3 Woerter, aktives Wort orange
    for i in range(0, len(words), 3):
        grp = words[i:i + 3]
        end = grp[-1][1] + 0.15
        if i + 3 < len(words):
            end = min(end, words[i + 3][0])
        for k, (ws, we_, w) in enumerate(grp):
            nxt = grp[k + 1][0] if k + 1 < len(grp) else end
            txt = " ".join(("{\\c" + ORANGE + "}" + esc(g[2]).upper() + "{\\c" + WHITE + "}") if g is grp[k]
                           else esc(g[2]).upper() for g in grp)
            ev.append(f"Dialogue: 0,{t_ass(ws)},{t_ass(max(nxt, ws + 0.05))},Sub,,0,0,0,,{txt}")
    # Popup am lautesten Moment
    if peak is not None and popup:
        ev.append(f"Dialogue: 3,{t_ass(peak)},{t_ass(peak + 1.3)},Pop,,0,0,0,,{{\\pos(1480,300)\\frz8\\fad(0,180)"
                  f"\\fscx20\\fscy20\\t(0,140,\\fscx125\\fscy125)\\t(140,260,\\fscx100\\fscy100)}}{popup}")
    Path(path).write_text(ASS_HEAD + "\n".join(ev), encoding="utf-8")


def transcribe(src, lang="de"):
    try:
        from ggcuts import make as gg
        segs, _ = gg.whisper().transcribe(str(src), language=lang, word_timestamps=True, vad_filter=True)
        return [(w.start, w.end, w.word.strip()) for s in segs for w in s.words if w.word.strip()]
    except Exception as e:  # noqa: BLE001
        print("  Untertitel uebersprungen:", e, flush=True)
        return []


def polish(raw, out, work, name_line, popup):
    """Rohclip -> 1920x1080/30, Lautheit angeglichen, Bauchbinde, Untertitel, Zoom + Popup + Blip am lautesten Moment."""
    work = Path(work)
    peak = peak_time(raw)
    words = transcribe(raw)
    ass = work / (Path(out).stem + ".ass")
    clip_ass(ass, words, name_line, peak, popup)
    vf = (f"scale={W}:{H}:force_original_aspect_ratio=decrease,pad={W}:{H}:(ow-iw)/2:(oh-ih)/2:color={BG},"
          f"fps={FPS},setsar=1")
    if peak is not None:
        p = round(peak, 2)
        vf += (f",zoompan=z='if(between(it,{p},{p + 1.3}),min(pzoom+0.03,1.16),max(pzoom-0.04,1))'"
               f":x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=1:s={W}x{H}:fps={FPS}")
    vf += f",ass={ass.name}:fontsdir=fonts"
    af = "loudnorm=I=-16:TP=-1.5:LRA=11,aresample=48000,aformat=channel_layouts=stereo"
    inputs = ["-i", Path(raw).name]
    if peak is not None:
        # kurzer "Blip" (selbst erzeugter Sinus) unter dem Popup
        inputs += ["-f", "lavfi", "-i", "sine=f=880:d=0.09:r=48000"]
        fc = (f"[0:v]{vf}[v];[0:a]{af}[a0];[1:a]afade=t=out:st=0.03:d=0.06,volume=0.35,aformat=channel_layouts=stereo,"
              f"adelay={int(peak * 1000)}|{int(peak * 1000)}[b];[a0][b]amix=inputs=2:duration=first:normalize=0[a]")
    else:
        fc = f"[0:v]{vf}[v];[0:a]{af}[a]"
    sh(["ffmpeg", "-y", "-loglevel", "error", *inputs, "-filter_complex", fc, "-map", "[v]", "-map", "[a]", *ENC,
        Path(out).name], cwd=work)
    return Path(out)


def assemble(parts, out, work):
    """Alle Teile haben identisches Format; trotzdem neu kodieren (kein -c copy -> keine Stoerbilder an Uebergaengen)."""
    lst = Path(work) / "lang.txt"
    lst.write_text("".join(f"file '{Path(p).name}'\n" for p in parts), encoding="utf-8")
    sh(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", lst.name, *ENC,
        "-movflags", "+faststart", Path(out).name], cwd=work)
    return Path(out)

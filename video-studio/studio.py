"""Video-Studio, Cloud-Lauf. Holt den Auftrag beim HQ (Edge-Funktion studio) und führt ihn aus.
Stufe plan:   Recherche + Skript (HQ/Claude) -> Produkt ausschneiden -> 2 Startbilder
Stufe render: Stimme -> Clips -> Schnitt mit Handwackeln -> Beschriftung -> 2 bis 3 Fassungen
Dieses Repo ist öffentlich: im Protokoll stehen nur feste Schritt-Namen, nie Texte, Links oder Fehlerdetails.
Lokaler Test ohne HQ: python studio.py --probe clip0.mp4 clip1.mp4 stimme.mp3 zielordner [mia.mp4]
"""
import json, os, subprocess, sys, time, urllib.error, urllib.request
from io import BytesIO
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

API = "https://kfiiaqjzzwwacthzrcut.supabase.co/functions/v1/studio"
W, H, FPS = 1080, 1920, 30
KARTE = {}


class Stopp(Exception):
    """Fehler mit Text für Robin (geht nur ans HQ, nie ins Protokoll)."""


def hq(action, versuche=1, timeout=170, **felder):
    letzter = "Keine Antwort vom HQ"
    for v in range(versuche):
        if v:
            time.sleep(5 * v)
        req = urllib.request.Request(API, data=json.dumps({**KARTE, "action": action, **felder}).encode(),
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            try:
                letzter = json.loads(e.read()).get("error") or letzter
            except Exception:
                pass
            if e.code in (400, 401, 402, 403, 404, 409, 422):
                raise Stopp(letzter)
        except Exception:
            pass
    raise Stopp(letzter)


def laden(url):
    for v in range(3):
        try:
            with urllib.request.urlopen(url, timeout=120) as r:
                return r.read()
        except Exception:
            time.sleep(3)
    raise Stopp("Eine Datei ließ sich nicht laden.")


def ablegen(url, daten, typ):
    for v in range(3):
        try:
            urllib.request.urlopen(urllib.request.Request(url, data=daten, method="PUT",
                                   headers={"Content-Type": typ, "x-upsert": "true"}), timeout=180).read()
            return
        except Exception:
            time.sleep(3)
    raise Stopp("Eine Datei ließ sich nicht speichern.")


def aufnahmen(liste, text, max_min=22):
    """Alle Aufträge starten, dann reihum abfragen."""
    hq("schritt", text=text)
    offen = {}
    for art, szene in liste:
        r = hq("erzeugen", art=art, szene=szene)
        if not r.get("fertig"):
            offen[(art, szene)] = r["id"]
    ende = time.time() + max_min * 60
    while offen:
        if time.time() > ende:
            raise Stopp("Die Video-KI braucht zu lange. „Nochmal versuchen“ holt das Ergebnis ohne neue Kosten ab.")
        time.sleep(8)
        for k in list(offen):
            if hq("stand", versuche=4, id_kosten=offen[k])["fertig"]:
                del offen[k]
                print("Aufnahme fertig, offen:", len(offen), flush=True)


# ---------------------------------------------------------------- Stufe 1
def plan(job):
    if job.get("fertig_runde") != job["runde"]:
        hq("recherche", versuche=2)
        hq("plan", versuche=3)
        job = hq("job", versuche=3)
    print("Skript steht", flush=True)
    if not job.get("stopp") and job["umfang"] != "text":
        if not job["refs"]:
            for i, a in enumerate(job["ausschnitte"]):
                im = Image.open(BytesIO(laden(job["uploads"][a["bild"]]))).convert("RGB")
                r = 0.02  # etwas Luft
                box = (max(0, a["x0"] - r) * im.width, max(0, a["y0"] - r) * im.height,
                       min(1, a["x1"] + r) * im.width, min(1, a["y1"] + r) * im.height)
                im = im.crop(tuple(int(x) for x in box))
                if max(im.size) < 1000:
                    f = 1000 / max(im.size)
                    im = im.resize((int(im.width * f), int(im.height * f)), Image.LANCZOS)
                b = BytesIO()
                im.save(b, "JPEG", quality=93)
                ablegen(hq("ausschnitt_url", versuche=3, nr=i)["signed_url"], b.getvalue(), "image/jpeg")
            hq("ablegen", versuche=3, anzahl=len(job["ausschnitte"]))
        aufnahmen([("bild", 0), ("bild", 1)], "Startbilder machen", 8)
    hq("fertig", versuche=3)


# ---------------------------------------------------------------- Beschriftung
def schrift(name):
    L = "/usr/share/fonts/truetype/"
    win = "C:/Windows/Fonts/"
    return next(p for p in {"fett": [L + "liberation/LiberationSans-Bold.ttf", win + "arialbd.ttf"],
                            "titel": [L + "liberation/LiberationSerif-BoldItalic.ttf", win + "georgiaz.ttf"],
                            "emoji": [L + "noto/NotoColorEmoji.ttf", win + "seguiemj.ttf"]}[name] if os.path.exists(p))


def ist_emoji(c):
    o = ord(c)
    return o >= 0x1F000 or 0x2600 <= o <= 0x27BF or 0x2B00 <= o <= 0x2BFF or 0x2300 <= o <= 0x23FF


def emoji_bild(z, g):
    """Emoji als Bild (Noto kennt nur Größe 109)."""
    pfad = schrift("emoji")
    f = ImageFont.truetype(pfad, 109)
    im = Image.new("RGBA", (180, 180), (0, 0, 0, 0))
    ImageDraw.Draw(im).text((20, 20), z, font=f, embedded_color=True)
    box = im.getbbox()
    if not box:
        return None
    im = im.crop(box)
    h = int(g * 0.95)
    return im.resize((max(1, im.width * h // im.height), h), Image.LANCZOS)


def stuecke(t, font, g):
    out = []
    for c in t:
        if ord(c) in (0xFE0F, 0x200D) or 0x1F3FB <= ord(c) <= 0x1F3FF:
            continue
        if ist_emoji(c):
            e = emoji_bild(c, g)
            if e:
                out.append(("e", e, e.width + g * 0.08))
        elif out and out[-1][0] == "t":
            s = out[-1][1] + c
            out[-1] = ("t", s, font.getlength(s))
        else:
            out.append(("t", c, font.getlength(c)))
    return out


def zeile(im, y, t, art, g, max_b, rand):
    """Zeile mittig auf Höhe y, verkleinert bis sie passt. Gibt (Breite, Größe) zurück."""
    while True:
        f = ImageFont.truetype(schrift(art), g)
        s = stuecke(t, f, g)
        b = sum(x[2] for x in s)
        if b <= max_b or g < 30:
            break
        g -= 2
    d, x = ImageDraw.Draw(im), W / 2 - b / 2
    for typ, was, br in s:
        if typ == "e":
            im.alpha_composite(was, (int(x), int(y - was.height / 2)))
        else:
            d.text((x, y), was, font=f, anchor="lm", fill="white", stroke_width=rand, stroke_fill="black")
        x += br
    return b


def titel_bild(text, ziel, y=430):
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    L = [l.strip() for l in text.replace("\\n", "\n").split("\n") if l.strip()][:3]
    g = 88
    while g > 30 and any(ImageFont.truetype(schrift("titel"), g).getlength(l) > 930 for l in L):
        g -= 2
    for i, l in enumerate(L):
        zeile(im, y + (i - (len(L) - 1) / 2) * g * 1.25, l, "titel", g, 940, 8)
    im.save(ziel)


def balken_bild(durch, balken, ziel, y=430):
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    if durch.strip():
        b = zeile(im, y - 82, durch, "fett", 104, 860, 9)
        d.line((W / 2 - b / 2 - 45, y - 66, W / 2 + b / 2 + 45, y - 98), fill=(214, 24, 40, 255), width=9)
    d.rounded_rectangle((35, y, W - 35, y + 146), 20, fill=(234, 32, 52, 255))
    zeile(im, y + 74, balken, "fett", 92, 930, 0)
    im.save(ziel)


# ---------------------------------------------------------------- Schnitt
def ff(*a):
    r = subprocess.run(["ffmpeg", "-v", "error", "-y", *map(str, a)], capture_output=True)
    if r.returncode:
        if os.environ.get("STUDIO_PROBE"):
            print(r.stderr.decode(errors="replace")[-1500:])
        raise Stopp("Der Schnitt ist fehlgeschlagen.")


def dauer(p):
    return float(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p)]))


def hand(zoom, ph):
    """Leichtes Handwackeln, wie im Shark-Video."""
    b, h = int(2160 / zoom) // 2 * 2, int(3840 / zoom) // 2 * 2
    return (f"scale=2160:3840:force_original_aspect_ratio=increase:flags=lanczos,crop=2160:3840,"
            f"crop={b}:{h}:x='(iw-ow)/2+14*sin(1.9*t+{ph})+7*sin(4.3*t+1+{ph})+3*sin(9.1*t)'"
            f":y='(ih-oh)/2+16*sin(1.5*t+{ph})+8*sin(3.7*t+2)+3*sin(8.3*t)',"
            f"scale={W}:{H}:flags=lanczos,fps={FPS},setsar=1,format=yuv420p")


def schnittfolge(ansicht, gesamt, fassung):
    """Liste (Quelle, Start in Quelle, Länge). Quelle 0/1 = Clip, 2 = sprechende Mia (läuft mit dem Ton mit)."""
    if ansicht == "mia":
        a, b = ((0.36, 0.70), (0.55, 0.88), (0.30, 0.62))[fassung]
        a, b = a * gesamt, min(b * gesamt, a * gesamt + 3.8)
        return [(2, 0, a), (1, 0.1, b - a), (2, b, gesamt - b)]
    n = gesamt / 4
    erst, dann = ((0, 1), (1, 0), (1, 0))[fassung]
    return [(erst, 0, n), (dann, 0, n), (erst, n, n), (dann, n, n)]


def schneiden(quellen, ton, ansicht, overlays, ordner):
    ton_s = dauer(ton)
    if ansicht == "mia":
        gesamt = min(dauer(quellen[2]), ton_s + 0.3)
        tempo = 1.0
    else:
        gesamt = max(7.0, ton_s + 0.7)
        # zwei Clips je knapp 4 s: bei längerem Ton ruhiger abspielen statt wiederholen
        tempo = max(1.0, gesamt / 2 / (min(dauer(quellen[0]), dauer(quellen[1])) - 0.05))
    out = []
    for nr, png in overlays:
        folge = schnittfolge(ansicht, gesamt, nr)
        ein, fil = [], []
        for i, (q, start, lang) in enumerate(folge):
            t = 1.0 if q == 2 else tempo
            if ansicht == "mia" and q == 1:
                t = max(1.0, lang / (dauer(quellen[1]) - 0.2))
            ein += ["-i", quellen[q]]
            zoom = 1.03 if q == 2 else (1.06, 1.06, 1.24, 1.2)[i]
            fil.append(f"[{i}:v]trim=start={start / t:.3f}:duration={lang / t:.3f},setpts=(PTS-STARTPTS)*{t:.4f},{hand(zoom, i)},"
                       f"trim=duration={lang:.3f},setpts=PTS-STARTPTS[s{i}]")
        n = len(folge)
        ein += ["-i", ton, "-f", "lavfi", "-i", "anoisesrc=color=brown:amplitude=0.02:sample_rate=48000", "-i", png]
        vor = 0 if ansicht == "mia" else 150
        fil += ["".join(f"[s{i}]" for i in range(n)) + f"concat=n={n}:v=1[v0]",
                f"[v0][{n + 2}:v]overlay=0:0:format=auto,format=yuv420p[v]",
                f"[{n}:a]aresample=48000,aformat=channel_layouts=mono,adelay={vor}:all=1,apad,aecho=0.9:0.5:22|37:0.10|0.06[a1]",
                f"[{n + 1}:a]lowpass=f=500,volume=0.5,aformat=channel_layouts=mono[a2]",
                "[a1][a2]amix=inputs=2:normalize=0:duration=first,loudnorm=I=-16:TP=-1.5,aresample=48000[a]"]
        ziel = Path(ordner) / f"fassung{nr}.mp4"
        ff(*ein, "-filter_complex", ";".join(fil), "-map", "[v]", "-map", "[a]", "-t", f"{gesamt:.2f}", "-c:v", "libx264",
           "-preset", "medium", "-crf", "20", "-maxrate", "14M", "-bufsize", "28M", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", ziel)
        if abs(dauer(ziel) - gesamt) > 0.4:
            raise Stopp("Das fertige Video hat die falsche Länge.")
        out.append((nr, ziel))
        print("Fassung fertig", flush=True)
    return out, gesamt


def render(job, ordner):
    hq("schritt", text="Mias Stimme")
    st = hq("stimme", versuche=2)
    ton = ordner / "ton.mp3"
    ton.write_bytes(laden(st["url"]))
    print("Stimme steht", flush=True)
    mia = job["ansicht"] == "mia"
    aufnahmen([("mia", 0), ("clip", 1)] if mia else [("clip", 0), ("clip", 1)], "Aufnahmen machen")
    job = hq("job", versuche=3)
    q = {}
    for k, n in ({"mia0": 2, "clip1": 1} if mia else {"clip0": 0, "clip1": 1}).items():
        q[n] = ordner / f"{k}.mp4"
        q[n].write_bytes(laden(job["clips"][k]))
    hq("schritt", text="Schneiden und beschriften")
    ov = []
    for i, t in enumerate(job["titel"][:2]):
        titel_bild(t, ordner / f"o{i}.png")
        ov.append((i, ordner / f"o{i}.png"))
    if job.get("rabatt"):
        balken_bild(job["rabatt"]["durch"], job["rabatt"]["balken"], ordner / "o2.png")
        ov.append((2, ordner / "o2.png"))
    fertig, gesamt = schneiden(q, ton, job["ansicht"], ov, ordner)
    for nr, p in fertig:
        ablegen(hq("upload", versuche=3, nr=nr)["signed_url"], p.read_bytes(), "video/mp4")
    hq("fertig", versuche=3, sek=round(gesamt, 1))


def main():
    ordner = Path(os.environ.get("RUNNER_TEMP", ".")) / "studio"
    ordner.mkdir(exist_ok=True)
    e = json.load(open(os.environ["GITHUB_EVENT_PATH"], encoding="utf8"))["inputs"]
    KARTE.update(id=int(e["job_id"]), token=e["job_token"])
    try:
        job = hq("job", versuche=3)
        plan(job) if job["stufe"] == "plan" else render(job, ordner)
        print("Fertig")
    except Exception as x:
        print("Lauf abgebrochen:", type(x).__name__)
        try:
            hq("fehler", versuche=3, text=str(x) if isinstance(x, Stopp) else "Technischer Fehler im Cloud-Lauf.")
        except Stopp:
            pass
        sys.exit(1)


def probe(a):
    os.environ["STUDIO_PROBE"] = "1"
    ziel = Path(a[3])
    ziel.mkdir(exist_ok=True)
    titel_bild("Shark FacialPro Glow\nin Pink 😍", ziel / "o0.png")
    titel_bild("Kennst du das schon? 👀", ziel / "o1.png")
    balken_bild("VOLLER PREIS", "🚨 20 % REDUZIERT 🚨", ziel / "o2.png")
    q = {0: a[0], 1: a[1]}
    if len(a) > 4:
        q[2] = a[4]
    print(schneiden(q, a[2], "mia" if 2 in q else "pov", [(i, ziel / f"o{i}.png") for i in range(3)], ziel))


if __name__ == "__main__":
    probe(sys.argv[2:]) if "--probe" in sys.argv else main()

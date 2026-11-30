"""Günstigere Bildmodelle im direkten Vergleich: gleiche Szenen und gleiche fertige Tonspur wie die vorhandenen Beispiele.
Keine neue Stimme, kein neues Skript, keine Veröffentlichung. Aufruf: python -m video.test_flux <www|short>-<4b|9b>"""
import base64
import io
import json
import os
import re
import subprocess
import sys
import time
import wave
from pathlib import Path

import numpy as np
import requests
from PIL import Image

from tts import stimme as S
from video import looks
from video.look_beispiele import AUDIO, SZENEN, TITEL, hochladen

BILDER_URL = "https://kfiiaqjzzwwacthzrcut.supabase.co/functions/v1/site-bilder"
MODELLE = {"4b": "@cf/black-forest-labs/flux-2-klein-4b", "9b": "@cf/black-forest-labs/flux-2-klein-9b"}
zeiten, versuche = [], []      # versuche: je Abruf „Status Sekunden“, steht am Ende als Hinweis am Lauf


def hole(prompt, modell, w, h):
    for n in range(6):
        t = time.time()
        try:
            antwort = requests.post(BILDER_URL, json={"prompt": prompt[:1900], "model": MODELLE[modell], "width": w, "height": h},
                              headers={"x-pflege-token": os.environ["PFLEGE_UPLOAD_TOKEN"].strip()}, timeout=180)
            r = antwort.json()
            code = re.search(r'"code":\s*(\d+)', str(r.get("error", "")))
            versuche.append(f"{antwort.status_code}{'/' + code.group(1) if code else ''} {time.time() - t:.0f}s")
            if "b64" in r:
                zeiten.append(time.time() - t)
                return Image.open(io.BytesIO(base64.b64decode(r["b64"]))).convert("RGB")
            print("  Bild-Fehler:", str(r)[:250])
        except Exception as e:  # noqa: BLE001
            versuche.append(f"{type(e).__name__} {time.time() - t:.0f}s")
            print("  Bild-Fehler:", type(e).__name__)
        time.sleep(5 * (n + 1))
    raise SystemExit("Bild konnte nicht erstellt werden")


def ton(url, wd):
    quelle, wav = wd / "quelle.mp4", wd / "ton.wav"
    r = requests.get(url, timeout=120)
    r.raise_for_status()
    quelle.write_bytes(r.content)
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(quelle), "-vn", "-ac", "1", "-ar", str(S.RATE), str(wav)], check=True)
    with wave.open(str(wav), "rb") as w:
        return wav, np.frombuffer(w.readframes(w.getnframes()), np.int16)


def worte_zu(text, pcm):
    worte, quote = S.ordne(text, S._hoere(pcm, 0.0), 0.0, len(pcm) / S.RATE)
    if quote < 0.85:
        raise SystemExit(f"Untertitel passen nicht sicher zum Ton ({quote:.0%})")
    return worte


def www(modell, wd):
    from waswaerewenn import make
    ep = json.loads(next(Path("waswaerewenn/folgen").glob("009_*.json")).read_text(encoding="utf-8"))
    ep["szenen"] = ep["szenen"][:8]
    text = " ".join(s["say"].strip() for s in ep["szenen"])
    wav, pcm = ton(AUDIO.replace("stimmentest-psychologie", "stimmentest-waswaerewenn"), wd)
    worte, bilder = worte_zu(text, pcm), []

    def tts(t, mp3, profil=""):
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(wav), "-b:a", "128k", str(mp3)], check=True)
        return worte

    def fetch(prompt, cache, w=1536, h=864):
        im = hole(prompt, modell, w, h)
        bilder.append(im)
        return im

    make.tts, make.fetch = tts, fetch
    return make.render(ep, wd)[0], bilder


def short(modell, wd):
    from tts.test_videos import PSY
    wav, pcm = ton(AUDIO, wd)
    stil = looks.LOOKS["papierwelt"]["stil"]
    bilder = [(p, hole(f"{p}, {stil}", modell, 864, 1536)) for p in SZENEN["papierwelt"]]
    video = looks.rendere("papierwelt", bilder, worte_zu(PSY, pcm), len(pcm) / S.RATE + 0.5, wav, TITEL, wd / "short.mp4")
    return video, [b for _, b in bilder]


def main():
    art, modell = sys.argv[1].split("-")
    wd = (Path("output/flux") / sys.argv[1]).resolve()
    wd.mkdir(parents=True, exist_ok=True)
    video, bilder = {"www": www, "short": short}[art](modell, wd)
    print(f"{sys.argv[1]}: {len(bilder)} Bilder {sorted({b.size for b in bilder})}, je {np.mean(zeiten):.1f} s")
    h = 720
    klein = [b.resize((round(b.width * h / b.height), h), Image.LANCZOS) for b in bilder]
    spalten = 3 if art == "www" else 6
    b0 = klein[0].width // 2 * 2
    bogen = Image.new("RGB", (b0 * spalten, h * ((len(klein) + spalten - 1) // spalten)))
    for i, k in enumerate(klein):
        bogen.paste(k, ((i % spalten) * b0, (i // spalten) * h))
    bogen.save(wd / "bogen.png")
    mini = wd / "bogen.mp4"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-loop", "1", "-t", "1", "-i", str(wd / "bogen.png"), "-c:v", "libx264",
                    "-crf", "8", "-pix_fmt", "yuv420p", "-r", "5", str(mini)], check=True)
    lauf = os.getenv("GITHUB_RUN_ID", "lokal")
    hochladen(video, f"flux-{sys.argv[1]}-{lauf}.mp4", "video/mp4")
    hochladen(mini, f"flux-{sys.argv[1]}-bogen-{lauf}.mp4", "video/mp4")


if __name__ == "__main__":
    try:
        main()
    finally:
        print("::notice::Bildabrufe: " + ", ".join(versuche))

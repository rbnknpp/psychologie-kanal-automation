"""Baut die drei Look-Vorschläge mit demselben Text und derselben (schon fertigen) Tonspur. Keine Veröffentlichung, keine Google-Anfrage.
Aufruf: python -m video.look_beispiele <figurenkino|papierwelt|kopfkino>"""
import os
import subprocess
import sys
import time
import wave
from pathlib import Path

import numpy as np
import requests
from PIL import Image

import config  # noqa: F401
from tts import stimme as S
from tts.test_videos import PSY
from video import ai_scenes, looks

AUDIO = ("https://kfiiaqjzzwwacthzrcut.supabase.co/storage/v1/object/public/social/tiktok/gaming/"
         "2026-11-30_stimmentest-psychologie-46420672994.mp4")
UPLOAD = "https://kfiiaqjzzwwacthzrcut.supabase.co/functions/v1/gaming-upload"
TITEL = "Warum dir das nachts wieder einfällt"
NORA = "Nora, an original female character in her early thirties with curly copper hair in a loose bun, freckles, big green eyes and a mustard yellow sweater"

SZENEN = {
    "figurenkino": [
        f"close-up of {NORA}, lying awake in bed at night with wide open eyes, pulling the blanket up to her chin, cool moonlight from the window and a warm bedside lamp",
        f"{NORA}, at a birthday party ten years ago, frozen with an embarrassed cringing face and raised shoulders after dropping a cake on the floor, colorful balloons, surprised friends behind her",
        f"{NORA}, sitting upright in bed at night, one hand pressed on her chest, shocked face, breathing fast, tangled blanket, blue moonlight",
        f"{NORA}, walking alone through a huge glowing library of memories, looking up in awe at shelves full of floating glass spheres, one sphere glows bright red",
        f"{NORA}, laughing with relief with two friends in a cozy sunny cafe, relaxed open posture, the friends chat happily and pay no attention to the past",
        "cozy apartment building at night seen from outside, several lit windows, behind each window a different person lies awake in bed with a comically embarrassed face",
    ],
    "papierwelt": [
        "a paper woman lying awake in a paper bed under a large cream moon, huge open eyes, swirling layers of midnight blue paper night sky around her",
        "a paper woman at a party with raised shoulders and hands covering her red face, a fallen paper cake in front of her, surrounding paper guests turn their heads toward her",
        "side view of a paper woman sitting in bed with one hand on her chest, a large coral red layered paper heart with radiating rings beats behind her",
        "side profile of a human head made of many layered sheets of paper, inside the head a small staircase of drawers, one open drawer glows coral red",
        "three paper friends laughing together at a small cafe table, relaxed open gestures, behind them small paper clouds drift away and dissolve",
        "paper cut-out apartment house at night with many lit cream windows, in each window a different paper person lies awake in bed holding their face in their hands",
    ],
    "kopfkino": [
        "a woman lying awake in a bed that floats alone in a vast dark graphite room, a single glowing orange thread leads from her head up into the darkness",
        "a tiny woman stands alone on a huge empty theater stage in one harsh orange spotlight, her shoulders raised, surrounded by hundreds of faceless dark silhouettes in the seats",
        "close-up silhouette of a woman with one hand on her chest, a glowing orange heartbeat light shines through her ribcage, dark graphite background",
        "side profile silhouette of a human head opened like a door, inside is an endless dark archive with one single glowing orange drawer, a tiny person stands in front of it",
        "dark room with several relaxed people walking away through a tall bright doorway, behind them one small orange glowing memory light fades on the floor",
        "aerial view of a dark city at night made of many open bedrooms without roofs, in every bedroom one person lies awake, above each bed floats one small orange light",
    ],
}


def bild(prompt, look_id):
    ai_scenes.STYLE = looks.LOOKS[look_id]["stil"]
    im = ai_scenes._fetch(prompt)
    if im is None:
        raise SystemExit(f"Bild fehlt: {prompt[:60]}")
    return im


def hochladen(pfad, name, ctype):
    h = {"x-gaming-token": os.environ["PFLEGE_UPLOAD_TOKEN"].strip(), "Content-Type": "application/json"}
    r = requests.post(UPLOAD, json={"action": "upload_url", "name": name}, headers=h, timeout=60).json()
    if "signed_url" not in r:
        raise RuntimeError("kein Speicherplatz erhalten")
    with open(pfad, "rb") as f:
        requests.put(r["signed_url"], data=f, headers={"Content-Type": ctype, "x-upsert": "true"}, timeout=300).raise_for_status()
    print("Gespeichert:", r["path"], "(nicht eingereiht, nicht veröffentlicht)")


def main():
    look_id = sys.argv[1]
    wd = (Path("output/looks") / look_id).resolve()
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
    print(f"Ton {dauer:.1f}s, {len(worte)} Wörter, Treffer {quote:.0%}")
    if quote < 0.9:
        raise SystemExit("Untertitel passen nicht sicher zum Ton")
    t = time.time()
    bilder = [(p, bild(p, look_id)) for p in SZENEN[look_id]]
    print(f"{len(bilder)} Bilder in {time.time() - t:.0f}s")
    video = looks.rendere(look_id, bilder, worte, dauer + 0.5, ton, TITEL, wd / "video.mp4")
    looks.titelbild(look_id, bilder[0][1], TITEL, wd / "titelbild.jpg")
    # Titelbild als letztes Standbild anhängen: ein Upload genügt (die Upload-Funktion nimmt nur MP4)
    mini = wd / "titelbild.mp4"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-loop", "1", "-t", "1", "-i", str(wd / "titelbild.jpg"), "-c:v", "libx264",
                    "-crf", "12", "-pix_fmt", "yuv420p", "-r", "5", str(mini)], check=True)
    lauf = os.getenv("GITHUB_RUN_ID", "lokal")
    hochladen(video, f"look-{look_id}-{lauf}.mp4", "video/mp4")
    hochladen(mini, f"look-{look_id}-titelbild-{lauf}.mp4", "video/mp4")


if __name__ == "__main__":
    main()

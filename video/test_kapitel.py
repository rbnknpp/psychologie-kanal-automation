"""Intro + ein komplett neues Kapitel eines langen Videos genau wie im echten Lauf (Skript, Stimme, Bilder, Zusammenbau),
aber OHNE Veröffentlichung und ohne Eintrag in state/fact_history. Aufruf: python -m video.test_kapitel"""
import os
import subprocess
import time
from pathlib import Path

import config
import pipeline
from content.script_generator import generate_facts
from tts import stimme
from video import looks, looks_quer
from video.look_beispiele import hochladen
from video.render import concat_segments

THEMA = {"theme": "Erster Eindruck: woran wir in Sekunden entscheiden, ob uns jemand sympathisch ist",
         "title": "Warum du in Sekunden weißt, wen du magst", "thumbnail_text": "Sympathisch oder nicht?"}


def main():
    config.LONGFORM_LOOK = "papierwelt"
    wd = Path("output/test_kapitel").resolve()
    wd.mkdir(parents=True, exist_ok=True)
    fact = generate_facts(1, theme=THEMA["theme"])[0]
    print("Kapitel:", fact["title"], "| Wörter:", len(fact["script"].split()))
    for i, p in enumerate(fact.get("image_prompts") or [], 1):
        print(f"  Bild {i}: {p}")
    t = time.time()
    video, dauer, worte = pipeline._render_longform_segment(fact, wd, 2)      # Kapitel 2 = mit Kapitelkarte
    if pipeline._long_look_aus or stimme._gesperrt:
        raise SystemExit("Look oder neue Stimme ausgefallen, Test ungültig")
    bilder = pipeline._long_bilder
    print(f"Kapitel {dauer:.1f} s mit {len(bilder)} Bildern in {time.time() - t:.0f} s, Untertitel {worte[0]['start']:.1f} bis {worte[-1]['end']:.1f} s")
    intro = looks_quer.intro(THEMA["title"], bilder[0][1], wd / "intro.mp4")
    out = wd / "video.mp4"
    concat_segments([str(intro), str(video)], str(out))
    looks.vorschau_quer("papierwelt", bilder[0][1], THEMA["thumbnail_text"], wd / "vorschau.jpg")
    mini = wd / "vorschau.mp4"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-loop", "1", "-t", "1", "-i", str(wd / "vorschau.jpg"), "-c:v", "libx264",
                    "-crf", "12", "-pix_fmt", "yuv420p", "-r", "5", str(mini)], check=True)
    lauf = os.getenv("GITHUB_RUN_ID", "lokal")
    hochladen(out, f"kapiteltest-{lauf}.mp4", "video/mp4")
    hochladen(mini, f"kapiteltest-vorschau-{lauf}.mp4", "video/mp4")


if __name__ == "__main__":
    main()

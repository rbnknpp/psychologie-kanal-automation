"""Ein komplett neuer Psychologie-Short genau wie im Tageslauf (Skript, Stimme, Bilder, Look), aber OHNE Veröffentlichung,
ohne Warteschlange und ohne Eintrag in fact_history.json. Aufruf: python -m video.test_short"""
import os
import subprocess
from pathlib import Path

import config
import pipeline
from content.script_generator import generate_facts
from tts import stimme
from video.look_beispiele import hochladen


def main():
    wd = Path("output/test_short").resolve()
    wd.mkdir(parents=True, exist_ok=True)
    fact = generate_facts(1)[0]
    fact["optik_plan"] = pipeline._plan_optik(1, pipeline.datetime.date.today())
    print("Titel:", fact["title"], "| Titelbild:", fact["thumbnail_text"], "| Wörter:", len(fact["script"].split()))
    for i, p in enumerate(fact.get("image_prompts") or [], 1):
        print(f"  Bild {i}: {p}")
    video, vorschau, srt, dauer = pipeline._render_short(fact, wd)
    if fact["optik"] != config.SHORTS_LOOK:
        raise SystemExit(f"Falsche Optik: {fact['optik']}")
    if stimme._gesperrt:
        raise SystemExit("Neue Stimme ausgefallen")
    assert Path(srt).stat().st_size > 100 and config.OPTIK_TAGS[fact["optik"]]
    print(f"Fertig: {dauer:.1f} s, Tag: {config.OPTIK_TAGS[fact['optik']]}")
    lauf = os.getenv("GITHUB_RUN_ID", "lokal")
    hochladen(video, f"papiertest-{lauf}.mp4", "video/mp4")
    for name, bild in (("cover", wd / "cover.jpg"), ("quer", vorschau)):
        mini = wd / f"{name}.mp4"       # die Upload-Funktion nimmt nur MP4
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-loop", "1", "-t", "1", "-i", str(bild), "-c:v", "libx264", "-crf", "12",
                        "-pix_fmt", "yuv420p", "-r", "5", str(mini)], check=True)
        hochladen(mini, f"papiertest-{name}-{lauf}.mp4", "video/mp4")


if __name__ == "__main__":
    main()

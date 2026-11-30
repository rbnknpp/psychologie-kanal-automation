"""Komplett neuer Psychologie-Short mit dem Motion-Baukasten (neues Skript, neue Stimme, Regie, Animation), aber OHNE Veröffentlichung,
ohne Warteschlange und ohne Eintrag in fact_history.json. Aufruf: python -m video.test_motion"""
import json
import os
import subprocess
import time
from pathlib import Path

from content.script_generator import generate_facts
from tts import stimme
from tts.edge_tts_engine import synthesize
from video import motion_kit, motion_plan
from video.look_beispiele import hochladen


def main():
    wd = Path("output/test_motion").resolve()
    wd.mkdir(parents=True, exist_ok=True)
    fact = generate_facts(1)[0]
    print("Titel:", fact["title"], "| Titelbild:", fact["thumbnail_text"], "| Wörter:", len(fact["script"].split()))
    ton = wd / "audio.mp3"
    a = synthesize(fact["script"], str(ton))
    if stimme._gesperrt:
        raise SystemExit("Neue Stimme ausgefallen")
    plan, echt = [], motion_plan.plane

    def merke(*args, **kw):                                      # Plan für die Kontrolle mit ausgeben
        plan.append(echt(*args, **kw))
        return plan[-1]

    motion_plan.plane = merke
    t = time.time()
    fertig = motion_kit.baue_short(a["words"], a["duration"], ton, fact["thumbnail_text"], wd)
    if not fertig:
        raise SystemExit("Kein brauchbarer Szenenplan")
    print(f"Fertig: {a['duration']:.1f} s Video in {time.time() - t:.0f} s")
    for (start, text), _ in zip(motion_plan.saetze([(w["start"], w["end"], w["text"]) for w in a["words"]]), range(99)):
        print(f"  {start:5.1f} {text}")
    for p in plan[0]:
        print(" ", json.dumps(p, ensure_ascii=False))
    print("::notice::" + fact["title"] + " | " + ", ".join(f"{p['start']:.0f}s {p['typ']}" for p in plan[0]))
    lauf = f"{os.getenv('GITHUB_RUN_ID', 'lokal')}-{os.getenv('NR', '1')}"
    hochladen(fertig[0], f"motiontest-{lauf}.mp4", "video/mp4")
    mini = wd / "quer.mp4"                                       # die Upload-Funktion nimmt nur MP4
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-loop", "1", "-t", "1", "-i", str(fertig[1]), "-c:v", "libx264", "-crf", "12",
                    "-pix_fmt", "yuv420p", "-r", "5", str(mini)], check=True)
    hochladen(mini, f"motiontest-quer-{lauf}.mp4", "video/mp4")


if __name__ == "__main__":
    main()

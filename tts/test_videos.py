"""Testvideos mit den neuen Stimmen, gebaut mit dem echten Videocode. KEIN YouTube-/TikTok-Upload, KEINE Warteschlange.
Die Dateien landen nur im eigenen Speicher (upload_url ohne register). Aufruf: python -m tts.test_videos <bereich>"""
import json
import os
import sys
from pathlib import Path

import requests

from tts import stimme as S

UPLOAD = "https://kfiiaqjzzwwacthzrcut.supabase.co/functions/v1/gaming-upload"
OUT = Path("output/stimmen_test").resolve()   # wie im echten Lauf: vollständiger Pfad

PSY = ("Kennst du das? Du liegst nachts im Bett, und plötzlich fällt dir diese eine peinliche Situation wieder ein. Sie ist zehn Jahre her. "
       "Trotzdem schlägt dein Herz schneller, als wäre sie gerade erst passiert. Dein Gehirn merkt sich unangenehme Momente besonders gut. "
       "Die gute Nachricht: Die meisten anderen haben sie längst vergessen. Sie denken nachts nämlich an ihre eigenen peinlichen Momente.")
HYP = ["Mach es dir bequem, und lass deine Schultern langsam sinken. Atme ruhig ein. Und langsam wieder aus.",
       "Mit jedem Atemzug darf dein Körper ein kleines bisschen schwerer werden. Du musst jetzt nichts tun. Du darfst einfach ankommen."]
DIALOG = [
    ("hilde", "Ich brauche keine Hilfe. Ich schaffe das alles noch allein!", None),
    ("anja", "Mama, du bist gestern fast gestürzt. Ich mache mir wirklich Sorgen.", None),
    ("jana", "Keine Sorge, wir schauen uns das gemeinsam an. Sie entscheiden immer mit.", None),
    ("leon", "Und was mache ich, wenn jemand beim Aufstehen plötzlich schwindelig wird?", None),
    ("jana", "Dann bleibst du ruhig, lässt die Person sich wieder hinsetzen und holst sofort Hilfe.",
     {"typ": "liste", "titel": "Bei Schwindel:", "punkte": ["Ruhig bleiben", "Wieder hinsetzen", "Sofort Hilfe holen"]}),
    ("becker", "Notieren Sie solche Situationen. Das hilft später auch bei der Begutachtung.",
     {"typ": "hinweis", "text": "Notizen helfen später bei der Begutachtung."}),
    ("hilde", "Na gut. Aber meinen Kaffee koche ich weiterhin selbst!", {"typ": "weg"}),
]


def psychologie(wd):
    import config  # noqa: F401
    import pipeline
    f = {"script": PSY, "thumbnail_text": "NACHTS IM BETT", "search_keywords": ["woman awake bed night", "thinking person night", "people laughing friends"],
         "image_prompts": [], "optik_plan": "stock"}
    return pipeline._render_short(f, wd)[0]


def waswaerewenn(wd):
    from waswaerewenn import make
    quelle = next(Path("waswaerewenn/folgen").glob("009_*.json"))
    ep = json.loads(quelle.read_text(encoding="utf-8"))
    ep["szenen"] = ep["szenen"][:8]
    return make.render(ep, wd)[0]


def hypnose(wd):
    from video import hypnosis
    return hypnosis.build_voice_track([{"text": t, "phase": "Test", "pause_after_seconds": 3} for t in HYP], wd)[0]


def pflege(wd):
    from pflege import tiktok_dialog as D
    zeilen = [{"wer": w, "say": s, "text": s, "shot": D.CAST[w]["shot"], "karte": k} for w, s, k in DIALOG]
    return D.render({"titel": "NICHT ALLEIN", "unter": "HILFE IM ALLTAG", "thema": "Stimmen-Test", "zeilen": zeilen}, wd)[0]


BEREICHE = {"psychologie": psychologie, "waswaerewenn": waswaerewenn, "hypnose": hypnose, "pflege": pflege}


def hochladen(pfad, bereich):
    import subprocess
    mp4 = Path(pfad)
    if mp4.suffix != ".mp4":      # Hypnose: Tonspur als schlichtes MP4, damit derselbe Weg funktioniert
        mp4 = OUT / f"{bereich}.mp4"
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "color=c=0x080c1e:s=640x360:r=2", "-i", str(pfad),
                        "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k", "-shortest", str(mp4)], check=True)
    h = {"x-gaming-token": os.environ["PFLEGE_UPLOAD_TOKEN"].strip(), "Content-Type": "application/json"}
    name = f"stimmentest-{bereich}-{os.getenv('GITHUB_RUN_ID', 'lokal')}.mp4"
    r = requests.post(UPLOAD, json={"action": "upload_url", "name": name}, headers=h, timeout=60).json()
    if "signed_url" not in r:
        raise RuntimeError("kein Speicherplatz erhalten")
    with open(mp4, "rb") as f:
        requests.put(r["signed_url"], data=f, headers={"Content-Type": "video/mp4", "x-upsert": "true"}, timeout=300).raise_for_status()
    print(f"Gespeichert: {r['path']} ({mp4.stat().st_size / 1e6:.1f} MB), nicht eingereiht, nicht veröffentlicht")


def main():
    b = sys.argv[1]
    os.environ["STIMME_AN"] = b
    wd = OUT / b
    wd.mkdir(parents=True, exist_ok=True)
    pfad = BEREICHE[b](wd)
    if S._gesperrt:               # sonst würde der Test unbemerkt die alte Stimme zeigen
        raise SystemExit("Neue Stimme ausgefallen, Test ungültig")
    hochladen(pfad, b)


if __name__ == "__main__":
    main()

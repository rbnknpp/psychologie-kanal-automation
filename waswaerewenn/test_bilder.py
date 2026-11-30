"""Zwei Szenenbilder mit echter Vorgabe und echtem Bildmodell zur Kontrolle (kein Video, keine Veröffentlichung).
Aufruf: python -m waswaerewenn.test_bilder"""
import json
import os
import subprocess
from pathlib import Path

from PIL import Image

from video.look_beispiele import hochladen
from waswaerewenn import make

SZENEN = (1, 3)              # Folge 009: „Leo's curious face …“ und „Leo glowing with a magical shrinking light …“


def main():
    wd = Path("output/www_bilder").resolve()
    wd.mkdir(parents=True, exist_ok=True)
    ep = json.loads(next(Path("waswaerewenn/folgen").glob("009_*.json")).read_text(encoding="utf-8"))
    bogen = Image.new("RGB", (1536, 864 * len(SZENEN)))
    for i, n in enumerate(SZENEN):
        vorgabe = make.prompt_for(ep["szenen"][n]["bild"], ep["figur"])
        print(vorgabe)
        bild = make.fetch(vorgabe, wd / "img")
        if bild is None:
            raise SystemExit("Bild konnte nicht erstellt werden")
        bogen.paste(bild.resize((1536, 864)), (0, 864 * i))
    bogen.save(wd / "bogen.png")
    mini = wd / "bogen.mp4"                                       # die Upload-Funktion nimmt nur MP4
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-loop", "1", "-t", "1", "-i", str(wd / "bogen.png"), "-c:v", "libx264",
                    "-crf", "10", "-pix_fmt", "yuv420p", "-r", "5", str(mini)], check=True)
    hochladen(mini, f"wwwbilder-{os.getenv('GITHUB_RUN_ID', 'lokal')}.mp4", "video/mp4")


if __name__ == "__main__":
    main()

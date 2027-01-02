"""Ein einzelnes Dialog-Video aus einem festen Skript (pflege/skripte/<name>.json) bauen und nur ablegen.

Es wird NICHTS eingeplant oder veröffentlicht: Das Skript gibt nur die Speicherpfade aus. Eingeplant wird erst nach Freigabe.
Aufruf: python -m pflege.einzeln <name>
"""
import datetime as dt
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import requests
from PIL import Image

from pflege import tiktok_dialog as td
from pflege.tiktok_news import GAMING_UPLOAD


def hoch(url, kopf, name, datei, ctype):
    r = requests.post(url, json={"action": "upload_url", "name": name}, headers=kopf, timeout=60).json()
    if "signed_url" not in r:
        raise RuntimeError("upload_url fehlgeschlagen")
    with open(datei, "rb") as f:
        up = requests.put(r["signed_url"], data=f, headers={"Content-Type": ctype, "x-upsert": "true"}, timeout=300)
    up.raise_for_status()
    return r["path"]


def main():
    name = sys.argv[1]
    if not re.fullmatch(r"[a-z0-9-]+", name):
        sys.exit("ungültiger Name")
    data = json.loads((Path(__file__).parent / "skripte" / f"{name}.json").read_text(encoding="utf-8"))
    data["_reihe"], data["_cover_n"] = "angehoerige", 0
    jetzt = dt.datetime.now(td.TZ)
    wd = td.OUT / f"{jetzt:%Y-%m-%d}" / name
    path, secs = td.render(data, wd)
    tok = os.environ["PFLEGE_UPLOAD_TOKEN"].strip()
    from upload.tiktok_klein import klein
    voll = hoch(GAMING_UPLOAD, {"x-gaming-token": tok}, f"pflege-{jetzt:%H%M%S}-{name}.mp4", klein(path), "video/mp4")
    web, poster = wd / "web.mp4", wd / "poster.jpg"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(path), "-vf", "scale=540:960", "-c:v", "libx264", "-preset", "slow",
                    "-crf", "27", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "96k", "-movflags", "+faststart", str(web)], check=True)
    Image.open(wd / "cover.jpg").convert("RGB").resize((540, 960), Image.LANCZOS).save(poster, quality=82)
    stem, h = f"{jetzt:%Y/%m/%d-%H%M%S}-angehoerige-{name}", {"x-pflege-token": tok}
    print("ERGEBNIS", json.dumps({"voll": voll, "web": hoch(td.WEB_API, h, stem + ".mp4", web, "video/mp4"),
                                  "poster": hoch(td.WEB_API, h, stem + ".jpg", poster, "image/jpeg"), "sekunden": round(secs, 1)}))


if __name__ == "__main__":
    main()

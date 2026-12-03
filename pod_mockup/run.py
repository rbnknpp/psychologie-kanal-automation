"""Raum-Mockups für Schritt4Schritt-Poster (Robin 03.12.2026).

Holt Poster ohne Mockup von der Supabase-Funktion pod-mockup, setzt das echte Motiv
in 2 passende Räume (compose.py) und schickt die Bilder zurück; die Funktion lädt
sie bei Etsy als Bild 1 und 2 hoch. Läuft stündlich als GitHub-Action.
Env: MOCKUP_TOKEN
"""
import base64
import io
import os
import sys
import tempfile
from pathlib import Path

import requests
from PIL import Image

sys.path.insert(0, str(Path(__file__).parent))
from compose import compose  # noqa: E402

URL = "https://kfiiaqjzzwwacthzrcut.supabase.co/functions/v1/pod-mockup"
H = {"x-mockup-token": os.environ["MOCKUP_TOKEN"]}

WINTER = ("weihnacht", "advent", "winter", "schnee", "nikolaus", "lebkuchen", "nussknacker", "christmas", "rentier", "silvester")
KIDS = ("kinderzimmer", "kinder", "baby", "tier", "bär", "hase", "fuchs", "eule", "pinguin", "katze", "hund")


def rooms_for(title: str):
    t = title.lower()
    if any(w in t for w in WINTER):
        return ["xmas", "kinder" if any(w in t for w in KIDS) else "boho"]
    if any(w in t for w in KIDS):
        return ["kinder", "skandi"]
    return ["skandi", "boho"]


def main(limit=int(os.environ.get("LIMIT", "6"))):
    todo = requests.get(URL, params={"limit": limit}, headers=H, timeout=60).json()
    print(f"{len(todo)} Poster ohne Raumbild")
    for p in todo:
        try:
            r = requests.get(p["motif"], timeout=120)
            r.raise_for_status()
            with tempfile.TemporaryDirectory() as d:
                motif = Path(d) / "motif.png"
                Image.open(io.BytesIO(r.content)).convert("RGB").save(motif)
                imgs = []
                for room in rooms_for(p["title"] or ""):
                    out = Path(d) / f"{room}.jpg"
                    compose(room, str(motif), str(out))
                    imgs.append(base64.b64encode(out.read_bytes()).decode())
            res = requests.post(URL, json={"pod_id": p["id"], "images": imgs}, headers=H, timeout=300)
            print(p["id"], p["title"][:50], res.status_code, res.text[:200])
        except Exception as e:  # noqa: BLE001
            print(p["id"], "FEHLER", e)
            requests.post(URL, json={"pod_id": p["id"], "error": str(e)[:300]}, headers=H, timeout=60)


if __name__ == "__main__":
    main()

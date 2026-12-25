"""Einmal-Upload fertiger Videos (25.12.2026, Jahresvideo mit Robins Ja). Links kommen nur aus dem Startereignis
und werden im Log verdeckt. Schreibt state.json nicht.   laden | hoch"""
import datetime as dt
import json
import os
import subprocess
import sys
from pathlib import Path

W = Path("streamschnitt/work")
VIDEO, BILD = W / "datei.mp4", W / "datei.jpg"
TITEL = "Rewis Jahr 2026: Die 12 besten Momente | Rewinside"
TERMIN = "2026-12-31T16:00:00Z"  # 17:00 Berlin
GROESSE = 304728672


def laden():
    links = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text())["inputs"]["links"].split()
    for u in links:
        print(f"::add-mask::{u}", flush=True)
    W.mkdir(parents=True, exist_ok=True)
    for u, ziel in zip(links, (VIDEO, BILD)):
        if subprocess.run(["curl", "-sSfL", "-o", str(ziel), u], capture_output=True).returncode:
            raise SystemExit("Download fehlgeschlagen")
    print("Groesse", VIDEO.stat().st_size)
    if VIDEO.stat().st_size != GROESSE:
        raise SystemExit("Video unvollstaendig")


def hoch():
    from streamschnitt.kanal import in_playlist, yt
    from upload.upload_video import upload
    y = yt()
    ch = y.channels().list(part="snippet,contentDetails", mine=True).execute()["items"][0]
    if ch["snippet"]["title"].lower().replace(" ", "") != "streamschnitt":
        raise SystemExit("Falscher Kanal")
    pl = ch["contentDetails"]["relatedPlaylists"]["uploads"]
    da = y.playlistItems().list(part="snippet", playlistId=pl, maxResults=50).execute()["items"]
    if any(i["snippet"]["title"] == TITEL for i in da):
        raise SystemExit("Schon hochgeladen")
    kapitel = Path("streamschnitt/jahr2026_kapitel.txt").read_text(encoding="utf8").strip()
    text = ("Zwölf Momente aus Rewis Streams 2026, von uns ausgesucht und als Countdown sortiert.\n"
            "Was ist dein Platz 1? Schreib es in die Kommentare.\n\nKapitel:\n" + kapitel +
            "\n\n🎥 Streamer: Rewinside – https://www.twitch.tv/rewinside\nSchaut live vorbei und lasst einen Follow da!\n"
            "🔔 Mehr Momente: https://www.youtube.com/@streamschnitt?sub_confirmation=1\n\n"
            "Clips mit Erlaubnis von Rewinside.\n"
            "Du bist im Video zu sehen und willst einen Clip entfernt haben? Kurz schreiben – wird sofort erledigt.\n\n"
            "#rewinside #streamschnitt #twitchclips")
    vid = upload(str(VIDEO), TITEL, text,
                 ["rewinside", "rewi", "rewinside best of", "rewinside 2026", "jahresrückblick 2026",
                  "twitch clips deutsch", "stream highlights"], publish_at=TERMIN, thumbnail_path=str(BILD))
    try:
        in_playlist(vid, "lang")
    except Exception as e:
        print("Playlist:", str(e)[:200])
    v = y.videos().list(part="snippet,status", id=vid).execute()["items"][0]
    print("GEPRUEFT", vid, v["snippet"]["title"], v["status"], dt.datetime.now(dt.timezone.utc).isoformat())


if __name__ == "__main__":
    {"laden": laden, "hoch": hoch}[sys.argv[1]]()

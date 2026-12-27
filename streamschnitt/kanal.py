"""Streamschnitt: Kanal-Auftritt (Banner, Beschreibung, Playlists).

python -m streamschnitt.kanal banner out.png   -> nur Banner bauen (lokal)
python -m streamschnitt.kanal pflegen          -> Banner + Beschreibung + Playlists per YouTube-API (Cloud, token.json)
python -m streamschnitt.kanal pflegen --trocken -> nur anzeigen, was passieren wuerde
"""
import json
import sys
from pathlib import Path

from PIL import Image, ImageDraw

from streamschnitt import serien
from streamschnitt.look import BG, ORANGE, TEXT, ANTON, font

HERE = Path(__file__).parent
STATE = HERE / "state.json"

BESCHREIBUNG = """Die besten Twitch-Momente als Shorts – jeden Tag frisch geschnitten.

Wir schauen die Streams, du bekommst die Highlights: die lautesten Ausraster, die besten Sprüche und die Momente, die der Chat selbst geclippt hat. Kurz, untertitelt, auf den Punkt.

🎬 Jeden Tag neue Shorts
📺 Jede Woche die Top-Momente als Zusammenschnitt
🎥 Alle Clips mit Erlaubnis der Streamer – Link zum Kanal steht immer in der Beschreibung

Du bist Streamer und willst dabei sein, oder ein Clip soll weg? Schreib uns – wird sofort erledigt.

🔔 Abonnieren und nichts verpassen."""

STICHWOERTER = ("streamschnitt \"twitch clips\" \"twitch highlights\" \"deutsche streamer\" rewinside "
                "\"stream highlights\" \"twitch deutsch\" shorts \"lustige momente\"")

# Playlists: Schluessel -> (Titel, Beschreibung, Filter auf state.json-Uploads)
PLAYLISTS = {
    "shorts_rewinside": ("Rewinside – die besten Momente",
                         "Die besten Momente aus den Streams von Rewinside, täglich neu. Clips mit Erlaubnis.",
                         lambda u: u.get("art") != "lang"),
    "lang": ("Top-Momente der Woche",
             "Jede Woche die stärksten Stream-Momente als Zusammenschnitt.",
             lambda u: u.get("art") == "lang"),
    **{k: (v[2], v[3], lambda u, k=k: u.get("serie") == k) for k, v in serien.SERIEN.items()},   # 27.12.2026
}


def banner(out):
    """YouTube-Banner 2560x1440; alles Wichtige in der Mitte (1546x423 sicher auf allen Geraeten)."""
    W, H = 2560, 1440
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    # ruhige Schnittkanten links/rechts (nur auf TV/Desktop sichtbar)
    for i, x in enumerate(range(-200, W, 260)):
        d.polygon([(x, 0), (x + 90, 0), (x - 330, H), (x - 420, H)], fill=(24, 25, 28) if i % 2 else (20, 21, 24))
    # Mittelband
    cy = H // 2
    d.rectangle([0, cy - 250, W, cy + 250], fill=BG)
    d.rectangle([0, cy - 250, W, cy - 242], fill=ORANGE)
    d.rectangle([0, cy + 242, W, cy + 250], fill=ORANGE)
    logo = Image.open(HERE / "assets" / "logo.png").convert("RGBA")
    lh = 150
    logo = logo.resize((int(logo.width * lh / logo.height), lh), Image.LANCZOS)
    fw = font(128, 900)
    tw = d.textlength("STREAM", font=fw) + d.textlength("SCHNITT", font=fw)
    total = logo.width + 40 + tw
    x0 = int((W - total) / 2)
    img.paste(logo, (x0, cy - 60 - lh // 2), logo)
    tx = x0 + logo.width + 40
    d.text((tx, cy - 60), "STREAM", font=fw, fill=TEXT, anchor="lm")
    d.text((tx + d.textlength("STREAM", font=fw), cy - 60), "SCHNITT", font=fw, fill=ORANGE, anchor="lm")
    sub = "DIE BESTEN TWITCH-MOMENTE  ·  JEDEN TAG NEU"
    d.text((W // 2, cy + 100), sub, font=font(56, path=ANTON), fill=TEXT, anchor="mm")
    img.save(out, quality=95)
    return out


def yt():
    from googleapiclient.discovery import build
    from upload.youtube_auth import get_credentials
    return build("youtube", "v3", credentials=get_credentials())


def pflegen(trocken=False):
    st = json.loads(STATE.read_text(encoding="utf8"))
    zu = serien.zuordnung(st)
    ups = [{**u, "serie": zu.get(u["id"])} for u in st.get("uploads", []) if u.get("id")]
    y = yt()
    ch = y.channels().list(part="snippet,brandingSettings", mine=True).execute()["items"][0]
    print("Kanal:", ch["snippet"]["title"], ch["id"])
    if ch["snippet"]["title"].lower().replace(" ", "") != "streamschnitt":
        raise SystemExit("Falscher Kanal im Token – Abbruch")
    # 1) Beschreibung + Stichwoerter
    bs = ch.get("brandingSettings", {})
    bs.setdefault("channel", {})
    bs["channel"]["description"] = BESCHREIBUNG
    bs["channel"]["keywords"] = STICHWOERTER
    bs["channel"]["defaultLanguage"] = "de"
    bs["channel"]["country"] = "DE"
    # 2) Banner
    b = banner(HERE / "work_banner.jpg")
    if "--ohne-banner" in sys.argv:
        print("Banner/Beschreibung uebersprungen")
    elif trocken:
        print("[trocken] Beschreibung/Banner wuerden gesetzt")
    else:
        from googleapiclient.http import MediaFileUpload
        url = y.channelBanners().insert(media_body=MediaFileUpload(str(b), mimetype="image/jpeg")).execute()["url"]
        bs.setdefault("image", {})["bannerExternalUrl"] = url
        y.channels().update(part="brandingSettings", body={"id": ch["id"], "brandingSettings": {
            "channel": bs["channel"], "image": {"bannerExternalUrl": url}}}).execute()
        print("Beschreibung + Banner gesetzt")
    # 3) Playlists anlegen und fuellen
    pls = st.setdefault("playlists", {})
    vorhanden = {}
    tok = None
    while True:  # schon angelegte Playlists ueber den Titel wiederfinden (kein Doppel)
        r = y.playlists().list(part="snippet", mine=True, maxResults=50, pageToken=tok).execute()
        vorhanden.update({i["snippet"]["title"]: i["id"] for i in r.get("items", [])})
        tok = r.get("nextPageToken")
        if not tok:
            break
    for key, (titel, beschr, flt) in PLAYLISTS.items():
        pid = pls.get(key) or vorhanden.get(titel)
        pls[key] = pid
        if not pid:
            if trocken:
                print("[trocken] Playlist anlegen:", titel)
                continue
            pid = y.playlists().insert(part="snippet,status", body={
                "snippet": {"title": titel, "description": beschr, "defaultLanguage": "de"},
                "status": {"privacyStatus": "public"}}).execute()["id"]
            pls[key] = pid
            print("Playlist angelegt:", titel, pid)
            STATE.write_text(json.dumps(st, ensure_ascii=False, indent=2), encoding="utf8")
        drin = set()
        tok = None
        while True:
            try:
                r = y.playlistItems().list(part="contentDetails", playlistId=pid, maxResults=50, pageToken=tok).execute()
            except Exception as e:  # frisch angelegte Playlist ist kurz noch nicht abrufbar -> gilt als leer
                print("  Playlist noch leer/nicht abrufbar:", str(e)[:80])
                break
            drin |= {i["contentDetails"]["videoId"] for i in r.get("items", [])}
            tok = r.get("nextPageToken")
            if not tok:
                break
        neu = [u["id"] for u in reversed(ups) if flt(u) and u["id"] not in drin]
        print(f"{titel}: {len(drin)} drin, {len(neu)} neu")
        for vid in neu:
            if trocken:
                continue
            try:
                y.playlistItems().insert(part="snippet", body={"snippet": {
                    "playlistId": pid, "resourceId": {"kind": "youtube#video", "videoId": vid}}}).execute()
            except Exception as e:  # geloeschte/private Videos ueberspringen
                print("  uebersprungen", vid, str(e)[:120])
    if not trocken:
        STATE.write_text(json.dumps(st, ensure_ascii=False, indent=2), encoding="utf8")


def vorschaubilder():
    """streamschnitt/vorschau/<video-id>.jpg auf das jeweilige eigene Langvideo setzen."""
    from googleapiclient.http import MediaFileUpload
    lang = {u["id"] for u in json.loads(STATE.read_text(encoding="utf8"))["uploads"] if u.get("art") == "lang"}
    y = yt()
    if y.channels().list(part="snippet", mine=True).execute()["items"][0]["snippet"]["title"].lower().replace(" ", "") != "streamschnitt":
        raise SystemExit("Falscher Kanal im Token – Abbruch")
    fehler = 0
    for f in sorted((HERE / "vorschau").glob("*.jpg")):
        if f.stem not in lang:
            print("uebersprungen (kein eigenes Langvideo):", f.stem)
            continue
        try:
            y.thumbnails().set(videoId=f.stem, media_body=MediaFileUpload(str(f), mimetype="image/jpeg")).execute()
            print("Vorschaubild gesetzt:", f.stem)
        except Exception as e:  # noqa: BLE001
            fehler += 1
            print("FEHLER", f.stem, str(e)[:200])
    if fehler:
        raise SystemExit(f"{fehler} Vorschaubilder nicht gesetzt")


def in_playlist(video_id, art, serie=None):
    """Nach dem Upload: neues Video gleich in die passende Playlist (still, wenn noch keine angelegt)."""
    try:
        st = json.loads(STATE.read_text(encoding="utf8"))
        pls = st.get("playlists", {})
        for pid in filter(None, [pls.get("lang" if art == "lang" else "shorts_rewinside"), pls.get(serie)]):
            yt().playlistItems().insert(part="snippet", body={"snippet": {
                "playlistId": pid, "resourceId": {"kind": "youtube#video", "videoId": video_id}}}).execute()
    except Exception as e:
        print("  Playlist-Eintrag fehlgeschlagen:", str(e)[:150])


if __name__ == "__main__":
    if sys.argv[1] == "banner":
        print(banner(sys.argv[2]))
    elif sys.argv[1] == "pflegen":
        pflegen("--trocken" in sys.argv)
    elif sys.argv[1] == "vorschau":
        vorschaubilder()

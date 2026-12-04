"""Kanal-Umbau Psychologie (Robin 04.12.2026, Punkt D): Kanalbeschreibung und Themen-Playlists (Startseite nur anzeigen).

  python kanal_umbau.py plan   -> zeigt nur, was geaendert wuerde (aendert nichts)
  python kanal_umbau.py los    -> fuehrt es aus

Wiederholbar: Videos, die schon in einer Playlist sind, werden uebersprungen. Bricht das Tageskontingent
der YouTube-API ab, einfach am naechsten Tag noch einmal starten.
"""
import re
import sys
import time

from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

from upload.youtube_auth import get_credentials

BESCHREIBUNG = (
    "Psychologie, die du ab morgen im Alltag bemerkst: Körpersprache, Mimik, erste Eindrücke und die kleinen "
    "Tricks deines Gehirns – kurz erklärt und wissenschaftlich fundiert.\n\n"
    "📱 Jeden Tag neue Shorts\n"
    "🎬 Jeden Samstag ein ausführliches Video zu einem Thema\n\n"
    "Abonnier, wenn du Menschen besser verstehen willst – und dich selbst."
)
STICHWORTE = 'Psychologie Körpersprache Mimik "Lügen erkennen" "erster Eindruck" Alltagspsychologie Gehirn Fakten'

# Ein Video kommt in genau EINE Playlist: die erste, deren Muster passt (Lügen vor Körpersprache vor Nähe vor Gehirn).
# Ausnahmen, die nur zufällig ein Körpersprache-Wort enthalten, landen über AUSNAHMEN im Gehirn-Alltag.
PLAYLISTS = [
    ("Lügen erkennen", "Woran man Lügen wirklich erkennt – und welche Signale nur Mythen sind.",
     r"l[üu]g|ehrlich|t[äa]usch|unehrlich"),
    ("Körpersprache & Mimik", "Hände, Haltung, Blick, Lächeln: was dein Körper sagt, bevor du sprichst.",
     r"k[öo]rpersprache|h[äa]nd|arm|fu[ßs]|f[üu][ßs]|haltung|schulter|blick|augen|l[äa]cheln|mimik|nick|kopf|kinn|"
     r"augenbrau|finger|lippe|gesicht|stimme|blinzel|lach|pupille|stirn"),
    ("Nähe, Beziehungen & erster Eindruck", "Abstand, Berührung, Sympathie und die ersten Sekunden mit einem Menschen.",
     r"abstand|n[äa]he|ber[üu]hr|umarm|handschlag|flirt|vertrau|sympath|m[öo]gen|eindruck|fremde[rmn]? (hand|person|mensch)|"
     r"freund|beziehung|partner|k[üu]ss|lob"),
    ("Dein Gehirn im Alltag", "Warum du Dinge tust, ohne es zu merken – Alltagspsychologie kurz erklärt.",
     r"gehirn|warum du|warum dein|warum dir|dein kopf|ged[äa]chtnis|vergiss|musik|gewohnheit"),
]
AUSNAHMEN = re.compile(r"zugfahren|traum|treppe|u-bahn|musik|melodie|aufr[äa]um", re.I)
PRO_PLAYLIST = 15            # meistgesehene Videos je Playlist (jede Einfuegung kostet 50 Kontingent-Einheiten)
SCHLAF = re.compile(r"einschlaf|hypnose|regen|schlafmusik|entspannung|meditation", re.I)


def _alle_videos(yt):
    ch = yt.channels().list(part="contentDetails,brandingSettings,snippet", mine=True).execute()["items"][0]
    uploads = ch["contentDetails"]["relatedPlaylists"]["uploads"]
    ids, token = [], None
    while True:
        r = yt.playlistItems().list(part="contentDetails", playlistId=uploads, maxResults=50, pageToken=token).execute()
        ids += [i["contentDetails"]["videoId"] for i in r["items"]]
        token = r.get("nextPageToken")
        if not token:
            break
    videos = []
    for i in range(0, len(ids), 50):
        r = yt.videos().list(part="snippet,statistics,contentDetails,status", id=",".join(ids[i:i + 50])).execute()
        videos += r["items"]
    return ch, videos


def _sekunden(iso):
    m = re.match(r"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", iso or "")
    return sum(int(x or 0) * f for x, f in zip(m.groups(), (3600, 60, 1))) if m else 0


def _playlist_id(yt, titel, beschr, bestehend, los):
    if titel in bestehend:
        return bestehend[titel]
    print(f"  Neue Playlist: {titel}")
    if not los:
        return None
    r = yt.playlists().insert(part="snippet,status", body={
        "snippet": {"title": titel, "description": beschr, "defaultLanguage": "de"},
        "status": {"privacyStatus": "public"}}).execute()
    bestehend[titel] = r["id"]
    return r["id"]


def _items(yt, pid):
    vids, token = set(), None
    while pid:
        try:
            r = yt.playlistItems().list(part="contentDetails", playlistId=pid, maxResults=50, pageToken=token).execute()
        except HttpError as e:
            if e.resp.status == 404:      # frisch angelegte Playlist ist bei YouTube noch nicht abrufbar -> leer
                return vids
            raise
        vids |= {i["contentDetails"]["videoId"] for i in r["items"]}
        token = r.get("nextPageToken")
        if not token:
            break
    return vids


def main(los, limit=PRO_PLAYLIST, abschnitte=False):
    yt = build("youtube", "v3", credentials=get_credentials())
    ch, videos = _alle_videos(yt)
    print(f"Kanal: {ch['snippet']['title']} | {len(videos)} Videos")

    # 1) Beschreibung
    bs = ch["brandingSettings"]
    alt = bs.get("channel", {}).get("description", "")
    print("\n[1] Kanalbeschreibung\n--- bisher ---\n" + alt + "\n--- neu ---\n" + BESCHREIBUNG)
    if los and alt.strip() != BESCHREIBUNG.strip():
        bs.setdefault("channel", {})["description"] = BESCHREIBUNG
        bs["channel"]["keywords"] = STICHWORTE
        bs["channel"].setdefault("defaultLanguage", "de")
        yt.channels().update(part="brandingSettings", body={"id": ch["id"], "brandingSettings": {"channel": bs["channel"]}}).execute()
        print("  -> gespeichert")

    # 2) Themen-Playlists
    oeffentlich = [v for v in videos if v["status"].get("privacyStatus") == "public"]
    psycho = [v for v in oeffentlich if not SCHLAF.search(v["snippet"]["title"]) and _sekunden(v["contentDetails"]["duration"]) < 3600]
    print(f"\n[2] Themen-Playlists ({len(psycho)} öffentliche Psychologie-Videos, Schlafvideos ausgenommen)")
    bestehend, token = {}, None
    while True:
        r = yt.playlists().list(part="snippet", mine=True, maxResults=50, pageToken=token).execute()
        bestehend.update({p["snippet"]["title"]: p["id"] for p in r["items"]})
        token = r.get("nextPageToken")
        if not token:
            break
    print("  Bestehende Playlists: " + ", ".join(bestehend))
    zuordnung = {t: [] for t, _, _ in PLAYLISTS}
    titel_gesehen = set()
    for v in sorted(psycho, key=lambda v: int(v["statistics"].get("viewCount", 0)), reverse=True):
        t = v["snippet"]["title"].strip()
        if t.lower() in titel_gesehen:      # doppelt hochgeladene Videos nur einmal
            continue
        titel_gesehen.add(t.lower())
        kandidaten = PLAYLISTS[-1:] if AUSNAHMEN.search(t) else PLAYLISTS
        for titel, _, muster in kandidaten:
            if re.search(muster, t, re.I):
                zuordnung[titel].append(v)
                break
    for titel in zuordnung:
        zuordnung[titel] = zuordnung[titel][:limit]
    kontingent = 0
    try:
        for titel, beschr, _ in PLAYLISTS:
            pid = _playlist_id(yt, titel, beschr, bestehend, los)
            drin = _items(yt, pid)
            neu = [v for v in zuordnung[titel] if v["id"] not in drin]
            print(f"  {titel}: {len(zuordnung[titel])} Videos, davon neu {len(neu)}")
            for v in zuordnung[titel]:
                print(f"     {int(v['statistics'].get('viewCount', 0)):>5}  {v['snippet']['title'][:80]}")
            if los:
                for v in neu:
                    for versuch in range(6):   # frische Playlist / 409 SERVICE_UNAVAILABLE: YouTube braucht Pausen
                        try:
                            yt.playlistItems().insert(part="snippet", body={"snippet": {
                                "playlistId": pid, "resourceId": {"kind": "youtube#video", "videoId": v["id"]}}}).execute()
                            break
                        except HttpError as e:
                            if e.resp.status not in (404, 409, 500, 503) or versuch == 5:
                                raise
                            time.sleep(5 * (versuch + 1))
                    kontingent += 50
                    time.sleep(1.5)
    except HttpError as e:
        if "quota" in str(e).lower():
            print(f"  ABBRUCH: YouTube-Tageskontingent erreicht ({kontingent} Einheiten verbraucht). Morgen erneut starten.")
            return 2
        raise

    # 3) Startseite: Themen-Playlists nach oben, Schlaf-Playlists nicht mehr auf der Startseite
    print("\n[3] Startseite (Kanal-Abschnitte)")
    try:
        secs = yt.channelSections().list(part="snippet,contentDetails", mine=True).execute().get("items", [])
    except HttpError as e:
        print(f"  Abschnitte nicht lesbar: {str(e)[:200]}")
        return 0
    namen = {v: k for k, v in bestehend.items()}
    for s in sorted(secs, key=lambda s: s["snippet"].get("position", 0)):
        pls = s.get("contentDetails", {}).get("playlists", [])
        print(f"  #{s['snippet'].get('position')} {s['snippet']['type']} {s['snippet'].get('title', '')} "
              f"{[namen.get(p, p) for p in pls]}")
    if not abschnitte:
        print("  (unverändert - Abschnitte nur mit Modus 'abschnitte'; der fügt nur hinzu und löscht nichts)")
        return 0
    vorhanden = {p for s in secs for p in s.get("contentDetails", {}).get("playlists", [])}
    for t, _, _ in reversed(PLAYLISTS):          # rückwärts an Position 0 -> erste Playlist steht ganz oben
        pid = bestehend.get(t)
        if not pid or pid in vorhanden:
            print(f"  {t}: {'schon auf der Startseite' if pid else 'Playlist fehlt'}")
            continue
        try:
            yt.channelSections().insert(part="snippet,contentDetails", body={
                "snippet": {"type": "singlePlaylist", "position": 0},
                "contentDetails": {"playlists": [pid]}}).execute()
            print(f"  {t}: Abschnitt oben eingefügt")
        except HttpError as e:
            print(f"  {t}: Abschnitt NICHT angelegt: {str(e)[:300]}")
    return 0


if __name__ == "__main__":
    args = sys.argv[1:] or ["plan"]
    modus = args[0]
    if modus not in ("plan", "los", "abschnitte"):
        sys.exit("Aufruf: python kanal_umbau.py plan|los|abschnitte [anzahl_pro_playlist]")
    anzahl = int(args[1]) if len(args) > 1 and args[1].isdigit() else PRO_PLAYLIST
    sys.exit(main(modus in ("los", "abschnitte"), anzahl, modus == "abschnitte"))

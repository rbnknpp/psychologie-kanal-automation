"""Aus den echten Aufrufzahlen lernen (Robin 24.12.2026), kostenlos ueber die YouTube-Data-API (1 Einheit je 50 Videos).

Auswertung 24.12. (98.000 Aufrufe in 28 Tagen):
  * Jeder Short bekommt rund 1.000 Test-Aufrufe. Weiter geht es nur, wenn die meisten dranbleiben: die zwei groessten Shorts
    (7.600 / 4.900 Aufrufe) hatten 82 % / 69 % "nicht weggewischt" (Kanal: 46 %) und je 81 % Wiedergabedauer.
  * Beide sind Kamera-Szenen (Villa, Gesicht gross im Bild). Quiz-Tafeln mit kleinen Gesichtern liegen bei Median ~400.
  * Zitate als Hook: Median ~160. Konkrete absurde Situation oder "wer gewinnt?": 800-1.300.
"""
import datetime as dt
import statistics
from pathlib import Path


def _yid(c):
    y = c.get("youtube")
    return y if isinstance(y, str) else (y or {}).get("id", "")


def zahlen_holen(st):
    """Aktuelle Aufrufe in state.json schreiben (c['aufrufe']). Fehler sind egal: dann gelten die letzten Zahlen."""
    clips = {_yid(c): c for i in st["vods"].values() for c in i["clips"] if _yid(c)}
    try:
        from streamschnitt.kanal import yt
        y, ids = yt(), list(clips)
        for k in range(0, len(ids), 50):
            for it in y.videos().list(part="statistics", id=",".join(ids[k:k + 50])).execute().get("items", []):
                clips[it["id"]]["aufrufe"] = int(it["statistics"].get("viewCount", 0))
        print(f"  Aufrufzahlen aktualisiert: {len(ids)} Shorts", flush=True)
    except Exception as e:  # noqa: BLE001
        print("  Aufrufzahlen nicht lesbar:", str(e)[:150], flush=True)


def reif(c, stunden=36):
    """Zaehlt nur, wenn der Short lange genug online ist."""
    if c.get("aufrufe") is None or not c.get("publish_at"):
        return False
    at = dt.datetime.strptime(c["publish_at"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.timezone.utc)
    return dt.datetime.now(dt.timezone.utc) - at > dt.timedelta(hours=stunden)


def beispiele(st, key, n=8):
    """Textblock mit den besten und schwaechsten Hooks der letzten 30 Tage fuer die Claude-Schritte."""
    seit = (dt.date.today() - dt.timedelta(days=30)).isoformat()
    cs = [c for i in st["vods"].values() if i.get("streamer") == key for c in i["clips"] if reif(c) and c.get("date", "") >= seit]
    if len(cs) < 2 * n:
        return ""
    cs.sort(key=lambda c: -c["aufrufe"])
    zeile = lambda c: f"- {c['aufrufe']} Aufrufe: {c['hook']}"
    return ("Echte Zahlen unseres Kanals (Muster erkennen, nicht kopieren):\nLief am besten:\n" + "\n".join(map(zeile, cs[:n])) +
            "\nLief schlecht:\n" + "\n".join(map(zeile, cs[-n:])))


def vods_sortieren(st, liste):
    """Streams mit den staerksten Clips zuerst. Neue Streams bekommen einen Vorschuss, abgegraste rutschen nach hinten."""
    gruppe = lambda t: (t or "")[:9].lower()          # "ARK VILLA TAG 2" und "ARK VILLA TAG 4" gehoeren zusammen
    eigene, gruppen, alle = {}, {}, []
    for vid, i in st["vods"].items():
        for c in i["clips"]:
            if reif(c):
                eigene.setdefault(vid, []).append(c["aufrufe"])
                gruppen.setdefault(gruppe(i.get("title")), []).append(c["aufrufe"])
                alle.append(c["aufrufe"])
    if not alle:
        return liste
    basis = statistics.median(alle)

    def wert(v):
        vid, titel, dauer = str(v[0]), v[1], v[2] or 0
        info = st["vods"].get(vid, {})
        g = statistics.median(gruppen.get(gruppe(titel), [basis]))
        w = (g + statistics.median(eigene[vid])) / 2 if vid in eigene else g * 1.3
        if dauer <= 6 * 3600:                          # lange Streams liefern je Lauf einen neuen Abschnitt, kurze nicht
            w *= 0.7 ** (len(info.get("rejected", [])) / 14)
        return w

    res = sorted(liste, key=lambda v: -wert(v))
    print("  Reihenfolge Streams:", [(v[1][:28], round(wert(v))) for v in res], flush=True)
    return res


def szene(url, t, work):
    """Blick ins Bild (2 Einzelbilder): 'kamera' = grosses Gesicht, 'tafel' = viele kleine Gesichter (Quiz/Call), sonst 'spiel'."""
    import subprocess
    import numpy as np
    from PIL import Image
    from streamschnitt import look
    gross, viele = 0, 0
    for k, dt_ in enumerate((0, 6)):
        jpg = Path(work) / f"szene_{k}.jpg"
        jpg.unlink(missing_ok=True)
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{max(0, t + dt_):.1f}", "-i", url, "-frames:v", "1",
                        "-vf", "scale=1920:1080", str(jpg)], timeout=60, check=True)
        fs = look.faces(np.asarray(Image.open(jpg).convert("RGB")))
        jpg.unlink(missing_ok=True)
        ecke = lambda f: f[1] + f[3] / 2 < 420 and not 480 <= f[0] + f[2] / 2 <= 1440 and f[3] < 190
        gross += any(f[3] >= 110 and not ecke(f) for f in fs)
        viele += sum(1 for f in fs if f[3] < 110) >= 4
    return "tafel" if viele else "kamera" if gross else "spiel"


def stream_url(vod_url):
    import subprocess
    return subprocess.run(["yt-dlp", "-q", "-g", "-f", "b[height<=720][vcodec!=none]/b[vcodec!=none]", vod_url],
                          capture_output=True, text=True, check=True).stdout.strip().splitlines()[0]

"""Serien fuer Streamschnitt (Robin 27.12.2026): feste Reihen mit Folgennummer, damit Zuschauer wiederkommen und abonnieren.

Jede Serie hat eine eigene Playlist (kanal.PLAYLISTS), im Bild ein Schild ("ARK VILLA #53") und im Titel "ARK Villa Folge 53".
Die Nummer zaehlt alle bisher hochgeladenen Clips der Serie mit, auch die von vor dem 27.12.2026.
"""
import re

# Schluessel -> (Name, passt(vod_id, Streamtitel), Playlist-Titel, Playlist-Beschreibung)
SERIEN = {
    "ark_villa": ("ARK Villa", lambda vid, titel: bool(re.match(r"ark villa", titel or "", re.I)),
                  "ARK Villa mit Rewinside – alle Folgen",
                  "Rewinside in der ARK Villa: alle Shorts der Reihe. Clips mit Erlaubnis."),
    "throwback": ("Rewi Throwback", lambda vid, titel: str(vid).startswith("clip:"),
                  "Rewi Throwback – Klassiker aus dem Archiv",
                  "Rewinsides Klassiker aus früheren Streams, ausgegraben und neu geschnitten. Clips mit Erlaubnis."),
}


def _yid(c):
    y = c.get("youtube")
    return y if isinstance(y, str) else (y or {}).get("id", "")


def finde(vid, titel):
    """Schluessel der Serie oder None."""
    return next((k for k, v in SERIEN.items() if v[1](vid, titel)), None)


def zuordnung(st):
    """YouTube-ID -> Serie, fuer alle hochgeladenen Shorts."""
    return {_yid(c): k for vid, i in st.get("vods", {}).items() for k in [finde(vid, i.get("title"))] if k
            for c in i.get("clips", []) if _yid(c)}


def naechste(st, vid, titel):
    """(Schluessel, Name, Folgennummer) fuer einen neuen Short oder None."""
    k = finde(vid, titel)
    if not k:
        return None
    return k, SERIEN[k][0], sum(1 for v in zuordnung(st).values() if v == k) + 1


def titel(basis, serie):
    """YouTube-Titel, hoechstens 100 Zeichen."""
    ende = (f" | {serie[1]} Folge {serie[2]}" if serie else "") + " #shorts"
    basis = basis.replace("*", "").strip()
    if len(basis) + len(ende) > 100:
        basis = basis[:99 - len(ende)].rsplit(" ", 1)[0] + "…"
    return basis + ende


def zeile(st, serie):
    """Zeile fuer die Videobeschreibung mit Link auf die Playlist (leer, solange es keine gibt)."""
    pid = st.get("playlists", {}).get(serie[0]) if serie else None
    return f"▶ Alle Folgen {serie[1]}: https://www.youtube.com/playlist?list={pid}\n" if pid else ""

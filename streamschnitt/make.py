"""Streamschnitt – Clips deutscher Streamer fuer YouTube (Shorts + Wochen-Zusammenschnitte), komplett in der Cloud.

Nutzt die erprobten Bausteine von gg.cuts (Lautstaerke-Spitzen, faster-whisper, Claude-Auswahl, Untertitel, QA),
aber ein streamer-unabhaengiges Layout: ganzes 16:9-Bild mittig, unscharfer Hintergrund, Hook oben, Untertitel unten.

  python -m streamschnitt.make shorts --count 3 [--test]
  python -m streamschnitt.make lang [--test]      # Zusammenschnitt der besten Clips der letzten Tage (16:9)

Nur Streamer mit hinterlegter Erlaubnis (streamers.json -> erlaubnis.quelle + erlaubnis.youtube) werden verwendet.
"""
import argparse
import datetime as dt
import json
import os
import re
import sys

import requests
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from ggcuts import make as gg  # noqa: E402
from streamschnitt import lernen, look, serien  # noqa: E402

HERE = Path(__file__).parent
STATE = HERE / "state.json"
BERLIN = ZoneInfo("Europe/Berlin")
SLOTS = [18, 20, 17, 19, 12, 15, 21, 14, 16, 13, 11, 10]   # Berlin. Auswertung 20.12.: 18 + 20 Uhr laufen am besten
LONG_WEEKDAYS = {2, 6}   # Mi + So. 24.12.: 12er-Folgen (7 min) Median 422 Aufrufe, 6er-Folgen (3 min) nur ~200 -> seltener, dafuer voll
ARCHIV_JE_LAUF = 2       # Shorts aus den besten Rewi-Clips aller Jahre (Streampause bis Februar 2027); fuellt auch Luecken
HITS_JE_LAUF = 2         # so viele Shorts je Lauf duerfen aus den meistgesehenen Zuschauer-Clips des Monats kommen
HIT_MIN = 300            # ab so vielen Twitch-Aufrufen
MAX_JE_STREAM = 3        # hoechstens so viele Shorts je Stream und Lauf (Abwechslung)
gg.WORK = HERE / "work"


def streamers():
    out = []
    for s in json.loads((HERE / "streamers.json").read_text(encoding="utf-8")):
        e = s.get("erlaubnis") or {}
        if s.get("active", True) and e.get("quelle") and e.get("youtube"):
            out.append(s)
        else:
            print(f"[{s.get('key')}] ohne belegte YouTube-Erlaubnis - uebersprungen", flush=True)
    return out


def load_state():
    return json.loads(STATE.read_text(encoding="utf-8")) if STATE.exists() else {"vods": {}, "uploads": []}


def save_state(st):
    STATE.write_text(json.dumps(st, indent=1, ensure_ascii=False), encoding="utf-8")


def credit(s):
    base = {"twitch": "https://twitch.tv/", "kick": "https://kick.com/", "youtube": "https://youtube.com/@"}[s.get("platform", "twitch")]
    return base + s["channel"]


def vod_url(s, vod):
    if str(vod).startswith("clip:"):                     # Archiv-Clip (bleibt auf Twitch, auch wenn der Stream geloescht ist)
        return f"https://clips.twitch.tv/{vod[5:]}"
    if s.get("platform") == "youtube":
        return f"https://www.youtube.com/watch?v={vod}"
    if s.get("platform") == "kick":
        return vod
    return f"https://www.twitch.tv/videos/{vod}"


def vods(s):
    if s.get("platform", "twitch") == "twitch":
        return gg.vods(s)
    url = {"kick": f"https://kick.com/{s['channel']}/videos", "youtube": f"https://www.youtube.com/@{s['channel']}/streams"}[s["platform"]]
    out = gg.subprocess.run(["yt-dlp", "--flat-playlist", "-J", "--playlist-end", "6", url], capture_output=True, text=True,
                            encoding="utf-8").stdout
    ent = (json.loads(out or "{}").get("entries") or [])
    return [(e.get("url") if s["platform"] == "kick" else e["id"], e.get("title", ""), e.get("duration") or 0) for e in ent]



HOOK_REGELN = """Du schreibst Hooks fuer deutsche YouTube-Shorts mit Stream-Clips. Der Hook steht die ganze Zeit oben im Bild
und entscheidet in der ersten Sekunde, ob jemand weiterschaut.

Gute Hooks:
- erzeugen eine Frage im Kopf (Neugier-Luecke), verraten aber NICHT die Pointe
- sind konkret (wer, was, wie hoch steht es) statt allgemein ("Chaos", "krass", "versagt", "eskaliert" sind verboten)
- klingen gesprochen, wie ein Kumpel der dir das Handy hinhaelt
- max. 7 Woerter, kein Emoji, keine Hashtags, korrekte Umlaute
- sind wahr: nichts versprechen, was im Clip nicht passiert. Keine Zahlen, Zeiten, Tode oder Ereignisse, die nicht
  eindeutig im Transkript stehen
- sind OHNE Vorwissen sofort verstaendlich: ein Fremder versteht in 1 Sekunde die Situation. Insider, Spielstaende
  oder Zitate, die allein keinen Sinn ergeben, sind verboten
- Bauplan: klare Situation + offene Frage, z. B. "NPC trinkt Benzin – Rewi kann nicht mehr"

Muster (abwandeln, nicht kopieren):
- Spannung/Einsatz: "Er hatte 3 Sekunden fuer diese Entscheidung"
- Erwartungsbruch: "Niemand im Chat hat damit gerechnet"
- Wer gegen wen: "Rewis Drache gegen eine Manta – wer gewinnt?"
- Direkte Ansprache: "Warte, bis du sein Gesicht siehst"
- Konflikt: "Der Chat gegen Rewi – wer gewinnt?"
- Absurde Situation mit Namen: "Trymacs liegt im Bett mit Kettensäge" (4.900 Aufrufe)

Verboten: ein reines Zitat als Hook (lief bei uns 5x schlechter), Quizfragen nacherzaehlen.
Ist ein bekannter Mitspieler im Clip zu hoeren oder gemeint, nenne ihn beim Namen (nur wenn es im Transkript eindeutig ist).

Niemals in Hook oder Titel: Sucht, Alkoholproblem, Krankheit, Straftat, Trennung oder andere private Behauptungen ueber echte
Personen oder ihre Familie, auch nicht als Witz oder Frage.

Markiere im Hook das eine wichtigste Wort (oder 2 zusammengehoerige) mit *Sternchen*, z. B. "Rewi gegen den *Salat* – wer gewinnt?".
Es wird orange hervorgehoben. Genau eine Markierung.
Schreib IMMER echte Umlaute und ß (ä, ö, ü, ß) - nie ae/oe/ue/ss als Ersatz, auch wenn dieser Text sie so schreibt.
"""


def better_hook(s, clip, segs, title="", lernblock=""):
    """Zweiter Claude-Schritt: 6 Hook-Ideen + YouTube-Titel, beste auswaehlen. Faellt bei Fehlern auf den alten Hook zurueck."""
    import anthropic
    a, b = float(clip["start"]), float(clip["end"])
    text = " ".join(t for x, y, t in segs if y >= a - 1 and x <= b + 1) or "(kaum Sprache)"
    prompt = f"""{HOOK_REGELN}
{lernblock}
Streamer: {s['name']}. Streamtitel (Namen der Mitspieler genau so schreiben): {title!r}. Bisheriger Hook (zu schwach): {clip.get('hook')!r}. Beschreibung: {clip.get('caption')!r}
Transkript des Clips ({b - a:.0f} s):
{text}

Schreib 6 verschiedene Hooks nach unterschiedlichen Mustern, bewerte jeden ehrlich 1-10 (Verständlich ohne Vorwissen? Neugier? Wahr laut Transkript? Ein Punkt Abzug pro Rechtschreibfehler)
und waehle den besten. Schreib ausserdem einen YouTube-Titel (max. 60 Zeichen, Neugier + Streamername, ohne Hashtag).
Nur JSON: {{"ideen":[{{"hook":"...","score":8}}],"bester":"...","titel":"..."}}"""
    try:
        msg = anthropic.Anthropic().messages.create(model=os.environ.get("ANTHROPIC_MODEL", "claude-sonnet-5"),
                                                    max_tokens=3000, messages=[{"role": "user", "content": prompt}])
        txt = "".join(getattr(x, "text", "") for x in msg.content if getattr(x, "type", "") == "text")
        d = json.loads(txt[txt.find("{"):txt.rfind("}") + 1])
        print("  Hook-Ideen:", [(i["hook"], i["score"]) for i in d.get("ideen", [])], flush=True)
        hook = (d.get("bester") or "").strip()
        if hook and len(hook.split()) <= 8:
            clip["hook_alt"], clip["hook"] = clip.get("hook"), hook
        if d.get("titel"):
            clip["titel"] = d["titel"].strip()[:70]
    except Exception as e:  # noqa: BLE001
        print("  Hook-Schritt fehlgeschlagen:", e, flush=True)
    return clip


def hook_ganze_zeit(ass):
    """Hook nicht nur 3,2 s, sondern den ganzen Clip oben stehen lassen (Zuschauer steigen auch spaeter ein)."""
    t = ass.read_text(encoding="utf-8").replace("Dialogue: 1,0:00:00.00,0:00:03.20,H,", "Dialogue: 1,0:00:00.00,9:00:00.00,H,")
    ass.write_text(t, encoding="utf-8")

# ---------------------------------------------------------------- Auswahl (Robin 20.12.2026)
# Auswertung 20.12. (107 Shorts): Claude-Bewertung sagte NICHTS ueber den Erfolg voraus (Score 6 lief besser als 8/9),
# Laenge sehr wohl: bis 29 s Median ~780 Aufrufe, 30-39 s ~340, ab 40 s ~110. Der meistgeklickte Zuschauer-Clip des
# Streams ("Der arme", 12.000 Aufrufe) war gar nicht dabei, weil nur nach Lautstaerke gesucht wurde. Neu: zuerst die
# Momente, die Twitch-Zuschauer selbst geclippt haben, dann Chat-Ausschlaege, Lautstaerke nur noch als Ergaenzung.
TW_CID = "kd1unb4b3q4t58fwlpcbzcbnm76a8fp"   # oeffentliche Client-ID der Twitch-Webseite (nur Lesen)
MAX_LEN = 30


def twitch_gql(body):
    r = requests.post("https://gql.twitch.tv/gql", json=body, headers={"Client-ID": TW_CID}, timeout=20)
    r.raise_for_status()
    return r.json()


def community_clips(s, vod):
    """Von Zuschauern erstellte Twitch-Clips dieses Streams: [(start_s, dauer_s, aufrufe, titel)], meistgesehene zuerst."""
    if s.get("platform", "twitch") != "twitch":
        return []
    try:
        q = ('query{user(login:"%s"){clips(first:100,criteria:{period:LAST_MONTH,sort:VIEWS_DESC})'
             '{edges{node{title viewCount durationSeconds videoOffsetSeconds video{id}}}}}}' % s["channel"])
        edges = (((twitch_gql({"query": q}).get("data") or {}).get("user") or {}).get("clips") or {}).get("edges") or []
        res = [(float(n["videoOffsetSeconds"]), float(n["durationSeconds"]), int(n["viewCount"]), n.get("title") or "")
               for n in (e["node"] for e in edges)
               if (n.get("video") or {}).get("id") == str(vod) and n.get("videoOffsetSeconds") is not None and n["viewCount"] >= 30]
        print(f"  Zuschauer-Clips in diesem Stream: {len(res)} (Top: {[(int(a), v, t) for a, _, v, t in res[:5]]})", flush=True)
        return res
    except Exception as e:  # noqa: BLE001
        print("  Zuschauer-Clips nicht lesbar:", e, flush=True)
        return []


def chat_rate(vod, t, span=40, pages=15):
    """Chat-Nachrichten pro Sekunde im Fenster [t-10, t+span-10] (Twitch-Chatwiederholung)."""
    a, b = t - 10, t + span - 10
    n, cursor = 0, None
    try:
        for _ in range(pages):
            var = {"videoID": str(vod)}
            var.update({"cursor": cursor} if cursor else {"contentOffsetSeconds": int(max(0, a))})
            d = twitch_gql({"operationName": "VideoCommentsByOffsetOrCursor", "variables": var, "extensions": {
                "persistedQuery": {"version": 1, "sha256Hash": "b70a3591ff0f4e0313d126c6a1502d79a1c02baebb288227c582044aa76adf6a"}}})
            c = ((d.get("data") or {}).get("video") or {}).get("comments") or {}
            edges = c.get("edges") or []
            if not edges:
                break
            last = 0
            for e in edges:
                o = e["node"]["contentOffsetSeconds"]
                last = o
                if a <= o <= b:
                    n += 1
            if last > b or not (c.get("pageInfo") or {}).get("hasNextPage"):
                break
            cursor = edges[-1]["cursor"]
    except Exception as e:  # noqa: BLE001
        print("  Chat nicht lesbar:", e, flush=True)
        return None
    return n / span


def choose(cands, n, title, s, lernblock=""):
    """cands: [(t, segs, info)]. Claude schneidet; Reihenfolge danach nach echten Signalen (Zuschauer-Clips, Chat)."""
    import anthropic
    lines = []
    for i, (t, segs, info) in enumerate(cands):
        lines.append(f"### Kandidat {i} ({info['label']})")
        lines += [f"[{a:.1f}-{b:.1f}] {txt}" for a, b, txt in segs] or ["(kaum Sprache)"]
    prompt = f"""Du schneidest YouTube-Shorts aus einem Twitch-Stream von {s['name']} (Titel: {title!r}).
Was funktioniert: {s.get('formats', 'lustige Momente, echte Reaktionen, Chat-Interaktionen')}.
Unsere Zahlen: Clips bis 30 s laufen 2-7x besser als laengere. Ein Fremder muss die Situation in 2 Sekunden verstehen.
Kandidaten mit "Zuschauer-Clip" wurden von Twitch-Zuschauern selbst geclippt (Aufrufe in Klammern) - das sind fast immer
die besten Momente, nimm sie bevorzugt. "Chat x2.5" = Chat war 2,5-mal so aktiv wie sonst.
"Bild: kamera" = Gesichter gross im Bild (laeuft mit Abstand am besten), "Bild: tafel" = Quiz/Call mit kleinen Gesichtern
(laeuft schwach, nur nehmen, wenn der Moment wirklich herausragt), "Bild: spiel" = normales Spielbild.
{lernblock}
Meiden: Werbung/Sponsoren, Glücksspiel, Gewalt-Hooks, Toilettenpausen, Menues/Ladebildschirme, leises Gerede, alles was
langen Kontext braucht oder den Streamer schlecht dastehen laesst. Niemals: Rassismus/Schimpfwoerter gegen Gruppen, Sexuelles,
Kinder oder Jugendliche, geleakte Daten (Codes, Adressen, Nummern), Krankheit/Verletzung, Streit um echte Personen, laufende Musik.

Waehle die {n} besten, nicht ueberlappenden Clips. Jeder Clip: 12-{MAX_LEN} Sekunden. Start direkt vor dem Ausloeser
(keine lange Einleitung, das Wichtige passiert in den ersten 3 Sekunden), Ende kurz nach der Reaktion/Pointe.
Nutze die Zeitstempel. Nur JSON:
{{"clips":[{{"kandidat":0,"start":float,"end":float,"hook":"max 7 Woerter, deutsch, kein Emoji",
"caption":"kurze deutsche Beschreibung mit 1 Emoji, max 90 Zeichen, ohne Hashtags, ohne Woerter wie Zuschauer-Clip/Kandidat","score":1-10}}]}}
Schwache Kandidaten weglassen.

{chr(10).join(lines)}"""
    msg = anthropic.Anthropic().messages.create(model=os.environ.get("ANTHROPIC_MODEL", "claude-sonnet-5"),
                                                max_tokens=8000, messages=[{"role": "user", "content": prompt}])
    txt = "".join(getattr(b, "text", "") for b in msg.content if getattr(b, "type", "") == "text")
    print("Claude:", txt[:600], flush=True)
    data = json.loads(txt[txt.find("{"):txt.rfind("}") + 1])
    out = []
    for c in data.get("clips", []):
        a, b = float(c["start"]), float(c["end"])
        if b - a > MAX_LEN + 2:          # zu lang -> auf MAX_LEN kuerzen (Anfang behalten, da steht der Ausloeser)
            b = a + MAX_LEN
        if b - a < 8:
            continue
        k = int(c.get("kandidat", -1))
        info = cands[k][2] if 0 <= k < len(cands) else {}
        c.update(start=a, end=b, views=info.get("views", 0), chat=info.get("chat") or 0, bild=info.get("bild", ""), quelle=info.get("label", ""))
        out.append(c)
    out.sort(key=lambda c: (-min(c["views"], 5000) / 1000 - c["chat"] - float(c.get("score", 0)) / 10
                            - {"kamera": 1.5, "tafel": -1.5}.get(c["bild"], 0)))
    return out[:n]


def zuschauer_hits(s, st, liste):
    """Meistgesehene, noch nicht genutzte Zuschauer-Clips des Monats ueber ALLE Streams (24.12.2026). Vorher sah die Suche nur
    die letzten 7 Tage und nur den gerade geladenen Abschnitt: Clips mit 5.000-26.000 Twitch-Aufrufen blieben liegen."""
    res = []
    if s.get("platform", "twitch") != "twitch":
        return res
    for vod, title, dur in liste:
        info = st["vods"].get(str(vod), {})
        weg = [(c["start"], c["end"]) for c in info.get("clips", [])] + [tuple(x) for x in info.get("hits", [])]
        for o, d, v, ti in community_clips(s, vod):
            if v >= HIT_MIN and not any(a - 5 <= o + d / 2 <= b + 5 for a, b in weg):
                res.append((v, str(vod), title, o, d, ti))
    return sorted(res, key=lambda x: -x[0])


def hit_kandidat(s, vod, o, d, v, ti):
    """Nur den kurzen Abschnitt um den Zuschauer-Clip laden und als Kandidat aufbereiten."""
    a, b = max(0, o - 25), o + d + 20
    audio = gg.WORK / f"hit_{vod}_{int(o)}.m4a"
    gg.sh(["yt-dlp", "-q", "-f", "Audio_Only/worstaudio/ba", "--download-sections", f"*{a:.0f}-{b:.0f}", "-o", str(audio), vod_url(s, vod)])
    segs = [(x + a, y + a, t) for x, y, t in gg.transcribe_window(audio, (b - a) / 2, pre=(b - a) / 2, post=(b - a) / 2)]
    audio.unlink(missing_ok=True)
    info = {"views": v, "chat": None, "label": f"Zuschauer-Clip ({v} Aufrufe) von {o:.0f} bis {o + d:.0f}: {ti}"}
    try:
        info["bild"] = lernen.szene(lernen.stream_url(vod_url(s, vod)), o + d / 2, gg.WORK)
        info["label"] += f", Bild: {info['bild']}"
    except Exception as e:  # noqa: BLE001
        print("  Bild nicht lesbar:", str(e)[:120], flush=True)
    return o + d / 2, segs, info


ARCHIV_NEIN = re.compile(r"n-?word|nigg|sex|nackt|porn|leak|hitler|nazi|dildo|kiss|goon|trennung|geständnis|drama|psychose|wichs|fick|penis|adresse|sachlage|statement|unge\b|krebs|tot\b|suizid|kind(er)?\b|"
                         r"schüler|song|musik|dj\b", re.I)


def archiv_clips(s, st, seiten=8):
    """Die meistgesehenen Zuschauer-Clips aller Jahre, noch nicht genutzt (24.12.2026: rund 800 Clips, 2021-2026)."""
    if s.get("platform", "twitch") != "twitch":
        return []
    weg, res, cur = set(st.get("archiv", [])), [], ""
    try:
        for _ in range(seiten):
            q = ('query{user(login:"%s"){clips(first:100,%scriteria:{period:ALL_TIME,sort:VIEWS_DESC}){edges{cursor node{slug title '
                 'viewCount durationSeconds createdAt game{name} video{id}}} pageInfo{hasNextPage}}}}'
                 % (s["channel"], f'after:"{cur}",' if cur else ""))
            d = (((twitch_gql({"query": q}).get("data") or {}).get("user") or {}).get("clips") or {})
            edges = d.get("edges") or []
            res += [e["node"] for e in edges]
            if not edges or not (d.get("pageInfo") or {}).get("hasNextPage"):
                break
            cur = edges[-1]["cursor"]
    except Exception as e:  # noqa: BLE001
        print("  Archiv nicht lesbar:", str(e)[:150], flush=True)
    alt = (dt.date.today() - dt.timedelta(days=31)).isoformat()      # juengere laufen ueber zuschauer_hits
    return [n for n in res if n["slug"] not in weg and 9 <= n["durationSeconds"] <= 45 and n["createdAt"][:10] < alt
            and not ARCHIV_NEIN.search(n.get("title") or "")]


def archiv_shorts(s, st, liste, n, lernblock, test, slots, done, sofort):
    """Bis zu n Shorts aus dem Archiv. Nie zweimal dasselbe Spiel direkt hintereinander, solange es Auswahl gibt."""
    fertig, letztes = 0, st.get("archiv_spiel", "")
    for _ in range(n * 3 + 2):
        if fertig >= n or not liste:
            break
        k = next((i for i, x in enumerate(liste[:40]) if (x.get("game") or {}).get("name") != letztes), 0)
        x = liste.pop(k)
        spiel, datum = (x.get("game") or {}).get("name") or "Stream", x["createdAt"][:10]
        vid, dauer = f"clip:{x['slug']}", float(x["durationSeconds"])
        st.setdefault("archiv", []).append(x["slug"])                # nur einmal versuchen
        roh = gg.WORK / "archiv.mp4"
        try:
            gg.sh(["yt-dlp", "-q", "--force-overwrites", "-f", "b", "-S", "res:720", "-o", str(roh), vod_url(s, vid)])
            segs = gg.transcribe_window(roh, dauer / 2, pre=dauer / 2, post=dauer / 2)
            info = {"views": x["viewCount"], "chat": None, "bild": lernen.szene(str(roh), dauer / 3, gg.WORK),
                    "label": f"Zuschauer-Clip ({x['viewCount']} Aufrufe) von 0 bis {dauer:.0f}: {x['title']}"}
            info["label"] += f", Bild: {info['bild']}"
            kand = (dauer / 2, segs, info)
            titel = f"{spiel} (Stream von {datum[:4]})"
            c = (choose([kand], 1, titel, s, lernblock) or [None])[0]
            if not c:
                print(f"  Archiv-Clip {x['title']!r} abgelehnt", flush=True)
                continue
            if dauer <= MAX_LEN:                                     # Zuschauer haben ihn schon passend geschnitten
                c.update(start=0.0, end=dauer)
            else:
                c.update(start=max(0.0, c["start"]), end=min(dauer, c["end"]))
            c.update(datum=datum, quelle="Archiv: " + c["quelle"])
            eintrag = st["vods"].setdefault(vid, {"streamer": s["key"], "title": titel, "clips": [], "rejected": []})
            if short_fertig(s, st, vid, vid, titel, eintrag, c, [kand], lernblock, test, slots, done + fertig, sofort):
                fertig, letztes = fertig + 1, spiel
                st["archiv_spiel"] = spiel
                save_state(st)
        except Exception as e:  # noqa: BLE001
            print(f"  Archiv-Clip {x['title']!r} fehlgeschlagen: {str(e)[:200]}", flush=True)
        finally:
            roh.unlink(missing_ok=True)
    return fertig


def candidates(s, vod, audio, off, used):
    """Zuschauer-Clips + Lautstaerke-Spitzen, transkribiert, mit Chat-Aktivitaet."""
    import subprocess
    alen = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(audio)],
                                capture_output=True, text=True).stdout.strip() or 0)
    raw = []
    for o, d, v, ti in community_clips(s, vod)[:10]:
        mid = o + d / 2 - off
        if 40 < mid < alen - 40 and not any(us - 5 <= o + d / 2 <= ue + 5 for us, ue in used):
            if all(abs(mid - r[0]) > 45 for r in raw):
                raw.append((mid, d / 2 + 12, d / 2 + 12, {"views": v, "label": f"Zuschauer-Clip ({v} Aufrufe): {ti}"}))
    for t in gg.peaks(audio, skip=[(a - off, b - off) for a, b in used]):
        if len(raw) >= 14:
            break
        if all(abs(t - r[0]) > 45 for r in raw):
            raw.append((t, 30, 25, {"views": 0, "label": f"Lautstaerke-Spitze bei {t + off:.0f}s"}))
    rates = []
    for r in raw:
        r[3]["chat"] = chat_rate(vod, r[0] + off) if s.get("platform", "twitch") == "twitch" else None
        if r[3]["chat"] is not None:
            rates.append(r[3]["chat"])
    base = sorted(rates)[len(rates) // 2] if rates else 0
    try:                                      # kurzer Blick ins Bild je Kandidat (Kamera-Szene, Spiel oder Quiz-Tafel)
        url = lernen.stream_url(vod_url(s, vod))
    except Exception as e:  # noqa: BLE001
        print("  Bild-Pruefung uebersprungen:", e, flush=True)
        url = ""
    out = []
    for t, pre, post, info in raw:
        if base and info.get("chat") is not None:
            info["chat"] = round(info["chat"] / base, 1)
            info["label"] += f", Chat x{info['chat']}"
        if url:
            try:
                info["bild"] = lernen.szene(url, t + off, gg.WORK)
                info["label"] += f", Bild: {info['bild']}"
            except Exception as e:  # noqa: BLE001
                print("  Bild nicht lesbar:", str(e)[:120], flush=True)
        segs = [(a + off, b + off, x) for a, b, x in gg.transcribe_window(audio, t, pre=pre, post=post)]
        out.append((t + off, segs, info))
    return out


# ---------------------------------------------------------------- Rendern (9:16, streamer-unabhaengig)
def render_short(s, vod, start, end, name, hook, title="", serie=None):
    """Look v2 (streamschnitt/look.py): Layout je Szene, Markenkopf, grosse Untertitel, Abspann."""
    W = gg.WORK
    raw, out = W / f"{name}_raw.mp4", W / f"{name}.mp4"
    gg.sh(["yt-dlp", "--no-progress", "-f", "b[vcodec!=?none][height<=?1080][format_id!*=portrait]/b[vcodec!=?none]", "-S", "res:1080,fps",
           "--download-sections", f"*{max(0, start):.1f}-{end:.1f}", "--force-keyframes-at-cuts", "-o", str(raw), vod_url(s, vod)])
    names = [w.strip(",.!") for w in re.split(r"[ ,&]+", title) if w[:1].isupper() and len(w) > 2][:12]
    text, mode = look.render(raw, out, W, hook or "", s["name"], context=f"Stream: {title}", names=names, serie=serie)
    raw.unlink(missing_ok=True)
    problem = gg.qa_check(out)
    if problem:
        print(f"  QA-Pruefung fehlgeschlagen ({problem}) - verworfen", flush=True)
        out.unlink(missing_ok=True)
        return None, "", ""
    return out, text, mode


def tiktok_aktiv():
    """Robin 07.12.2026: dieselben Shorts zusaetzlich als Entwurf ins TikTok-Postfach von @gg.cuts.tv.
    Aus, wenn TIKTOK_MIT nicht 'true' ist, kein GGCUTS_UPLOAD_TOKEN da ist oder der Kanal tt-ggcuts im Agent-HQ ruht."""
    if os.environ.get("TIKTOK_MIT", "").lower() != "true" or not os.environ.get("GGCUTS_UPLOAD_TOKEN", "").strip():
        return False
    try:
        k = "sb_publishable_TvKHtP7D400zXCBFj4icPA_c7T6Hosp"
        st = requests.post("https://kfiiaqjzzwwacthzrcut.supabase.co/rest/v1/rpc/project_status_all", json={},
                           headers={"apikey": k, "Authorization": f"Bearer {k}"}, timeout=15).json()
        return (st.get("tt-ggcuts") or "aktiv") == "aktiv"
    except Exception:  # noqa: BLE001  Status nicht lesbar -> wie bisher: aktiv
        return True


def tiktok_caption(s, caption):
    try:
        camp = next(c for c in json.loads((gg.HERE / "campaigns.json").read_text(encoding="utf-8")) if c["key"] == s["key"])
        suffix = camp["caption_suffix"]
    except (StopIteration, KeyError, OSError, ValueError):
        suffix = f"twitch.tv/{s['channel']} #{s['key']} #twitchclips #gaming"
    return f"{caption.strip()} {suffix}".strip()


def publish_slots(n, st=None):
    """Naechste freie Uhrzeiten ab jetzt + 45 min, schon belegte (state uploads) ausgelassen."""
    now = dt.datetime.now(BERLIN)
    belegt = {u.get("at") for u in (st or {}).get("uploads", [])}
    res, day = [], now.date()
    while len(res) < n:
        for h in SLOTS:
            t = dt.datetime.combine(day, dt.time(h, 0), BERLIN)
            utc = t.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            if t > now + dt.timedelta(minutes=45) and t not in res and utc not in belegt:
                res.append(t)
                if len(res) >= n:
                    break
        day += dt.timedelta(days=1)
    return sorted(res)


def yt_upload(path, title, desc, tags, publish_at=None, art="short", vorschau=None, serie=None):
    from upload.upload_video import upload
    from streamschnitt.kanal import in_playlist
    if publish_at is None:  # sofort öffentlich (Robin 04.12.2026: "1 Short jetzt direkt hoch")
        vid = upload(str(path), title, desc, tags, privacy_status="public", thumbnail_path=str(vorschau) if vorschau else None)
    else:
        vid = upload(str(path), title, desc, tags, publish_at=publish_at)
    if vid:
        in_playlist(vid if isinstance(vid, str) else vid.get("id", ""), art, serie)
    return vid


def desc_for(s, caption, serie=""):
    return (f"{caption}\n\n{serie}🎥 Streamer: {s['name']} – {credit(s)}\nSchaut live vorbei und lasst einen Follow da!\n"
            "🔔 Jeden Tag die besten Momente: https://www.youtube.com/@streamschnitt?sub_confirmation=1\n\n"
            f"Clip mit Erlaubnis von {s['name']} ({s['erlaubnis'].get('quelle')}).\n"
            "Du bist der Streamer und willst den Clip entfernt haben? Kurz schreiben – wird sofort erledigt.\n\n"
            f"#{s['key']} #streamschnitt #twitchclips #deutsch #shorts")


SPERRWORTE = re.compile(r"wichs|porn|titte|brüste|nackt|ejakul|kuliert|onanier|masturb|muschi|pussy|dildo|penis|blowjob|orgas|\bsex(?!ta|t\b)|epilep|behindert|fotze|hurensohn|spast|israel|palästin|"
                        r"\bgeil auf|vergewalt|pädo|minderjähr|loli\b|nigg|n-wort|hitler|\bnazi|suizid|umgebracht", re.I)


# Nur Hook, Titel und Beschreibung (27.12.2026: "Vaters geheimes Alkoholproblem" war online): keine privaten Behauptungen
PRIVAT = re.compile(r"alkohol(problem|sucht|iker|krank)|säufer|drogen(sucht|süchtig|problem|abhängig)|spielsucht|spielsüchtig|depress|"
                    r"\bkrebs(krank|diagnose)|vorbestraft|fremdgeh|fremdgegangen|schwanger", re.I)


def sperre(video, c, cands):
    """Schutz vor JEDEM Upload (25.12.2026): 1. Wortsperre auf das Gesprochene, 2. Bildpruefung am fertigen Short.
    Gibt den Ablehnungsgrund zurueck, sonst None. Im Zweifel und bei Fehlern wird abgelehnt."""
    import base64
    import anthropic
    a, b = float(c["start"]), float(c["end"])
    text = " ".join(t for _, segs, _ in cands for x, y, t in segs if y >= a - 3 and x <= b + 3)
    oben = f"{c.get('hook', '')} {c.get('titel', '')} {c.get('caption', '')}".replace("*", "")
    m = SPERRWORTE.search(f"{text} {oben} {c.get('quelle', '')}") or PRIVAT.search(oben)
    if m:
        return f"Sperrwort {m.group(0)!r}"
    try:
        dauer, inhalt = look.duration(video), []
        for i, f in enumerate((0.1, 0.35, 0.6, 0.85)):
            jpg = gg.WORK / f"sperre_{i}.jpg"
            gg.sh(["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{dauer * f:.2f}", "-i", str(video), "-frames:v", "1",
                   "-vf", "scale=540:-2", str(jpg)])
            inhalt.append({"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                                       "data": base64.b64encode(jpg.read_bytes()).decode()}})
            jpg.unlink(missing_ok=True)
        inhalt.append({"type": "text", "text": f"""Jugendschutz-Pruefung eines Streamer-Shorts vor dem Hochladen. Bilder = 4 Momente daraus.
Gesprochen: {text[:3000]!r}
Hook: {c.get('hook', '')!r}
YouTube-Titel: {c.get('titel', '')!r}
Lehne ab (ok=false), wenn EINER der Punkte zutrifft oder du unsicher bist:
- etwas Sexuelles im Bild oder Gesagten, erst recht, wenn eine Person jung wirkt oder unter 18 sein koennte (auch Anime/Spielfigur)
- Kinder oder Jugendliche als echte Personen im Mittelpunkt
- das Hauptbild ist ein fremdes Video, ein Film, eine Serie oder ein fremder Kanal, auf den der Streamer nur reagiert
- Witze oder Aussagen über Krieg, Israel/Palästina, Parteien, Religion, Krankheiten oder Behinderungen
- Hook oder Titel behauptet Privates ueber echte Personen oder ihre Familie (Sucht, Krankheit, Straftat, Beziehung)
- Beleidigung von Gruppen, extremistische Zeichen, Selbstverletzung, lesbare private Daten (Adresse, Telefonnummer, Passwort)
Normale Videospiel-Szenen, Fluchen und Quatsch unter Erwachsenen sind in Ordnung.
Nur JSON: {{"ok": true, "grund": "kurz"}}"""})
        msg = anthropic.Anthropic().messages.create(model=os.environ.get("ANTHROPIC_MODEL", "claude-sonnet-5"),
                                                    max_tokens=2000, messages=[{"role": "user", "content": inhalt}])
        txt = "".join(getattr(x, "text", "") for x in msg.content if getattr(x, "type", "") == "text")
        d = json.loads(txt[txt.find("{"):txt.rfind("}") + 1])
        print("  Schutzpruefung:", d, flush=True)
        return None if d.get("ok") is True else f"Bildpruefung: {d.get('grund', 'abgelehnt')}"
    except Exception as e:  # noqa: BLE001
        return f"Schutzpruefung nicht moeglich: {str(e)[:150]}"


def short_fertig(s, st, vod, vid, title, info, c, cands, lernblock, test, slots, done, sofort):
    """Hook, Rendern, Hochladen, Merken. True, wenn der Short fertig ist."""
    a, b = float(c["start"]), float(c["end"])
    better_hook(s, c, [seg for _, sg, _ in cands for seg in sg], title, lernblock)
    serie = serien.naechste(st, vid, title)
    out, text, mode = render_short(s, vod, a - 0.3, b + 0.4, f"{s['key']}_{re.sub(r'[^A-Za-z0-9]', '', str(vid))[-10:]}_{int(a)}", c.get("hook", ""), title, serie)
    if out is None:
        info["rejected"].append([a, b])
        return False
    grund = sperre(out, c, cands)
    if grund:
        print(f"  GESPERRT: {grund}", flush=True)
        info["rejected"].append([a, b])
        Path(out).unlink(missing_ok=True)
        return False
    if c.get("datum"):                       # ehrlich kennzeichnen: kein neuer Stream
        c["caption"] = f"{c.get('caption', '')} (aus dem Archiv, Stream vom {'.'.join(reversed(c['datum'].split('-')))})"
    hook = (c.get("hook") or c.get("caption", "")[:60]).replace("*", "").strip()
    ytitle = serien.titel(c.get("titel") or hook, serie)
    clip = {"start": a, "end": b, "hook": hook, "caption": c.get("caption", ""), "date": dt.date.today().isoformat(),
            "score": c.get("score"), "views_twitch": c.get("views", 0), "chat": c.get("chat", 0),
            "quelle": c.get("quelle", ""), "bild": c.get("bild", ""), "layout": mode, "look": "v2"}
    if serie:
        clip["serie"], clip["folge"] = serie[0], serie[2]
        print(f"  Serie: {serie[1]} Folge {serie[2]}", flush=True)
    if not test:
        when = slots[done].astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        if sofort and done == 0:
            when = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        clip["youtube"] = yt_upload(out, ytitle, desc_for(s, c.get("caption", ""), serien.zeile(st, serie)),
                                    [s["name"], "streamer", "twitch clips", "deutsch", "shorts"],
                                    None if (sofort and done == 0) else when, serie=serie[0] if serie else None)
        clip["publish_at"] = when
        st["uploads"].append({"id": clip["youtube"], "art": "short", "streamer": s["key"], "at": when})
        if tiktok_aktiv():
            try:
                gg.queue(out, f"{s['name']}: {hook}"[:90], tiktok_caption(s, c.get("caption", "")), round(b - a, 1))
                clip["tiktok"] = True
            except Exception as e:  # noqa: BLE001  YouTube-Upload ist schon durch
                print("  TikTok-Entwurf fehlgeschlagen:", e, flush=True)
    info["clips"].append(clip)
    return True


def shorts(count, test, sofort=False):
    st = load_state()
    gg.WORK.mkdir(exist_ok=True)
    gg.LANG = "de"
    sl = streamers()
    if not sl:
        print("Keine Streamer mit belegter Erlaubnis in streamers.json – nichts zu tun.")
        return 0
    slots = publish_slots(count, st)
    lernen.zahlen_holen(st)
    done = 0
    for i, s in enumerate(sl):
        need = count // len(sl) + (1 if i < count % len(sl) else 0)
        if need <= 0:
            continue
        lernblock = lernen.beispiele(st, s["key"])
        try:
            liste = vods(s)[:20]
            hits = 0
            for v, vid, title, o, d, ti in zuschauer_hits(s, st, liste)[:10]:
                if done >= count or need <= 0 or hits >= HITS_JE_LAUF:
                    break
                info = st["vods"].setdefault(vid, {"streamer": s["key"], "title": title, "clips": [], "rejected": []})
                info.setdefault("hits", []).append([o, o + d])          # nur einmal versuchen
                try:
                    k = hit_kandidat(s, vid, o, d, v, ti)
                    c = (choose([k], 1, title, s, lernblock) or [None])[0]
                    if not c or not short_fertig(s, st, vid, vid, title, info, c, [k], lernblock, test, slots, done, sofort):
                        print(f"  Zuschauer-Clip {ti!r} nicht genutzt", flush=True)
                        continue
                except Exception as e:  # noqa: BLE001
                    print(f"  Zuschauer-Clip {ti!r} fehlgeschlagen: {str(e)[:200]}", flush=True)
                    continue
                hits, done, need = hits + 1, done + 1, need - 1
                save_state(st)
            archiv = archiv_clips(s, st)
            print(f"  Archiv: {len(archiv)} Clips uebrig", flush=True)
            k = archiv_shorts(s, st, archiv, min(ARCHIV_JE_LAUF, need, count - done), lernblock, test, slots, done, sofort)
            done, need = done + k, need - k
            # 24.12.: nicht mehr nur die 3 neuesten Streams. Starke Streams (z. B. ARK-Villa, erst zu einem Drittel
            # durchsucht) kommen zuerst; das haelt den Kanal auch in Streampausen am Laufen.
            for vod, title, dur in lernen.vods_sortieren(st, liste):
                if done >= count or need <= 0:
                    break
                rest = MAX_JE_STREAM
                vid = str(vod)
                info = st["vods"].setdefault(vid, {"streamer": s["key"], "title": title, "clips": [], "rejected": []})
                if dur and dur < 1200:
                    continue
                audio = gg.WORK / f"{abs(hash(vid))}.m4a"
                off, sect = 0.0, []
                if dur and dur > 6 * 3600:
                    off = float(info.get("scan_pos", 300))
                    if off > dur - 1800:
                        continue
                    end = min(dur - 60, off + 4 * 3600)
                    sect, info["scan_pos"] = ["--download-sections", f"*{off:.0f}-{end:.0f}"], end
                if not audio.exists():
                    gg.sh(["yt-dlp", "-q", "-f", "Audio_Only/worstaudio/ba", "-N", "8", *sect, "-o", str(audio), vod_url(s, vod)])
                used = [(c["start"], c["end"]) for c in info["clips"]] + [tuple(x) for x in info["rejected"]]
                cands = candidates(s, vid, audio, off, used)
                ts = [t - off for t, _, _ in cands]
                picks = choose(cands, min(need, rest) + 2, title, s, lernblock)
                for c in picks:
                    if done >= count or need <= 0 or rest <= 0:
                        break
                    a, b = float(c["start"]), float(c["end"])
                    if any(not (b <= us or a >= ue) for us, ue in used):
                        continue
                    if not short_fertig(s, st, vod, vid, title, info, c, cands, lernblock, test, slots, done, sofort):
                        continue
                    used.append((a, b))
                    done += 1
                    need -= 1
                    rest -= 1
                    save_state(st)
                info["rejected"].extend([[t + off - 30, t + off + 25] for t in ts])
                audio.unlink(missing_ok=True)
                save_state(st)
            if need > 0 and done < count:                            # Vorrat an Streams leer -> Rest aus dem Archiv
                k = archiv_shorts(s, st, archiv, min(need, count - done), lernblock, test, slots, done, sofort)
                done += k
        except Exception as e:  # noqa: BLE001  ein Streamer darf die anderen nicht blockieren
            print(f"[{s['key']}] Fehler: {e}", flush=True)
    print(f"fertig: {done} Shorts")
    return done


def lang(test, tage=7, max_clips=12):
    """Zusammenschnitt (16:9) der besten Clips der letzten Tage als Countdown: Intro, je Clip eine Karte (#N),
    Bauchbinde, Untertitel, Zoom + Popup am lautesten Moment, Outro. Jeder Clip wird vorher geprueft
    (Schwarzbild/Standbild/unscharf) und sonst weggelassen. Robin 07.12.2026."""
    from streamschnitt import fx, thumb
    st = load_state()
    lernen.zahlen_holen(st)
    W = gg.WORK
    W.mkdir(exist_ok=True)
    gg.LANG = "de"
    fonts = W / "fonts"
    fonts.mkdir(exist_ok=True)
    (fonts / "Anton-Regular.ttf").write_bytes((gg.HERE / "fonts" / "Anton-Regular.ttf").read_bytes())
    erlaubt = {s["key"]: s for s in streamers()}
    alle = test and os.environ.get("TEST_ALLE_CLIPS") == "1"   # Testlauf: auch schon verwendete Clips nehmen
    seit = (dt.date.today() - dt.timedelta(days=14 if alle else tage)).isoformat()
    pool = []
    for vid, info in st["vods"].items():
        s = erlaubt.get(info.get("streamer"))
        if not s:
            continue
        for c in info["clips"]:
            if PRIVAT.search(f"{c.get('hook', '')} {c.get('caption', '')}"):
                continue
            if c.get("date", "") >= seit and (alle or not c.get("im_langvideo")):
                pool.append((c.get("aufrufe") or 0, float(c.get("score") or 5), vid, s, c))
    pool.sort(key=lambda x: (-x[0], -x[1]))     # echte Aufrufe zaehlen, Claude-Bewertung nur bei Gleichstand
    pool = [(v + sc / 100, vid, s, c) for v, sc, vid, s, c in pool]
    pool = pool[:max_clips + 4]          # Reserve fuer Clips, die die Pruefung nicht bestehen
    if len(pool) < 5:                    # (12er-Folgen liefen am besten; darunter nur, wenn es nicht mehr gibt)
        print(f"nur {len(pool)} Clips – kein Langvideo")
        return 0
    fertig = []                          # (score, vid, s, c, pfad)
    for k, (score, vid, s, c) in enumerate(pool):
        if len(fertig) >= max_clips:
            break
        raw = W / f"lang_{k}_raw.mp4"
        try:
            gg.sh(["yt-dlp", "--no-progress", "-f", "b[vcodec!=none][height<=1080]/b[vcodec!=none]", "-S", "res:1080,fps",
                   "--download-sections", f"*{max(0, c['start'] - 1):.1f}-{c['end'] + 1:.1f}", "--force-keyframes-at-cuts",
                   "-o", str(raw), vod_url(s, vid)])
        except Exception as e:  # noqa: BLE001
            print(f"  Download fehlgeschlagen: {e}", flush=True)
            continue
        fertig.append([score, vid, s, c, raw])
    if len(fertig) < 5:
        print(f"nur {len(fertig)} Clips geladen – kein Langvideo")
        return 0
    popups = fx.popup_words([x[3] for x in fertig])
    good = []
    for k, (score, vid, s, c, raw) in enumerate(fertig):
        out = W / f"lang_{k}.mp4"
        name_line = f"{s['name'].upper()}  ·  {credit(s).replace('https://', '')}"
        try:
            c["_thumb"] = thumb.bilder(raw, W / f"thumb_{k}", fx.duration(raw))
        except Exception as e:  # noqa: BLE001
            print(f"  Vorschaubild-Suche fehlgeschlagen: {e}", flush=True)
        try:
            fx.polish(raw, out, W, name_line, popups[k])
        except Exception as e:  # noqa: BLE001
            print(f"  Veredeln fehlgeschlagen: {e}", flush=True)
            continue
        finally:
            raw.unlink(missing_ok=True)
        problem, info = fx.quality(out)
        c["qualitaet"] = info
        if problem:
            print(f"  Clip {c['hook']!r} verworfen: {problem}", flush=True)
            c["lang_verworfen"] = problem
            out.unlink(missing_ok=True)
            continue
        good.append((score, vid, s, c, out))
    if len(good) < 5:
        print(f"nur {len(good)} Clips bestehen die Pruefung – kein Langvideo")
        return 0
    good.sort(key=lambda x: x[0])        # Countdown: bester Clip zum Schluss
    n = len(good)
    parts = [fx.card(W / "intro.mp4", W, "STREAMSCHNITT", f"Top {n} Stream-Momente der Woche",
                     " · ".join(sorted({x[2]["name"] for x in good})), dur=1.6)]
    chapters, t = [], fx.duration(parts[0])
    for i, (score, vid, s, c, out) in enumerate(good):
        platz = n - i
        kc = fx.card(W / f"karte_{i}.mp4", W, f"#{platz}", c.get("hook", ""), s["name"].upper(), dur=1.8)
        chapters.append(f"{int(t // 60)}:{int(t % 60):02d} #{platz} {c['hook']} ({s['name']})")
        parts += [kc, out]
        t += fx.duration(kc) + fx.duration(out)
    parts.append(fx.card(W / "outro.mp4", W, "ABONNIEREN", "Jeden Tag die besten Momente deutscher Streamer",
                         "STREAMSCHNITT", dur=4.0))
    final = fx.assemble(parts, W / "langvideo.mp4", W)
    for p in parts:
        Path(p).unlink(missing_ok=True)
    if chapters and not chapters[0].startswith("0:00"):
        chapters.insert(0, "0:00 Intro")
    namen = sorted({s["name"] for _, _, s, _, _ in good})
    # Titel + Vorschaubild gehoeren zum selben Clip: Claude waehlt aus den besten Bildern der 6 meistgesehenen Clips
    bilder = {id(x[3]): x[3].pop("_thumb", None) for x in fertig}
    kand = [{"bild": b, "gesicht": g, "wert": w, "hook": x[3]["hook"], "aufrufe": x[3].get("aufrufe") or 0, "clip": x}
            for x in list(reversed(good))[:6] for b, g, w in (bilder[id(x[3])] or [])[:2]]
    held = good[-1]
    vorschau = None
    if kand:
        try:
            k, text = thumb.waehlen(kand, held[2]["name"], lambda t: SPERRWORTE.search(t) or PRIVAT.search(t))
            held = k["clip"]
            vorschau = thumb.bauen(k["bild"], k["gesicht"], text, held[2]["name"], W / "langvideo_thumb.jpg")
        except Exception as e:  # noqa: BLE001
            print(f"  Vorschaubild fehlgeschlagen: {e}", flush=True)
    title = f"{held[3]['hook']} | {held[2]['name']} – Top {n} Stream-Momente"
    desc = ("Die stärksten Clips deutscher Streamer der letzten Tage – als Countdown.\n\nKapitel:\n" + "\n".join(chapters) +
            "\n\nStreamer:\n" + "\n".join(f"{s['name']}: {credit(s)}" for s in {x[2]['key']: x[2] for x in good}.values()) +
            "\n\nAlle Clips mit Erlaubnis der Streamer.")
    print("Titel:", title)
    print(desc)
    if not test:
        vid = yt_upload(final, title[:100], desc, namen + ["stream highlights", "twitch clips deutsch"], art="lang", vorschau=vorschau)
        st["uploads"].append({"id": vid, "art": "lang", "at": dt.datetime.utcnow().isoformat()})
        for _, _, _, c, _ in good:
            c["im_langvideo"] = vid
        save_state(st)
    print(f"Langvideo: {n} Clips, {fx.duration(final) / 60:.1f} min")
    return 1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("art", choices=["shorts", "lang"])
    ap.add_argument("--count", type=int, default=int(os.environ.get("SHORTS_PRO_TAG", "3")))
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--sofort", action="store_true", help="ersten Short sofort öffentlich statt geplant")
    a = ap.parse_args()
    import projekt
    if not a.test and not projekt.aktiv("yt-streamschnitt"):
        print("Kanal-Schalter: yt-streamschnitt ruht.")
        return
    if a.art == "shorts":
        shorts(a.count, a.test, a.sofort)
    else:
        if not a.test and dt.datetime.now(BERLIN).weekday() not in LONG_WEEKDAYS:
            print("heute kein Langvideo-Tag")
            return
        lang(a.test)


if __name__ == "__main__":
    main()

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
import sys

import requests
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from ggcuts import make as gg  # noqa: E402

HERE = Path(__file__).parent
STATE = HERE / "state.json"
BERLIN = ZoneInfo("Europe/Berlin")
SLOTS = [12, 15, 18, 20, 10, 14, 16, 17, 19, 21, 13, 11]   # Veroeffentlichungs-Uhrzeiten (Berlin), in dieser Reihenfolge belegt
LONG_WEEKDAYS = {0, 2, 4, 5, 6}   # Mo, Mi, Fr, Sa, So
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
- Zitat-Anriss aus dem Transkript: "„Digger, das kann nicht sein“"
- Direkte Ansprache: "Warte, bis du sein Gesicht siehst"
- Konflikt: "Der Chat gegen Rewi – wer gewinnt?"
"""


def better_hook(s, clip, segs):
    """Zweiter Claude-Schritt: 6 Hook-Ideen + YouTube-Titel, beste auswaehlen. Faellt bei Fehlern auf den alten Hook zurueck."""
    import anthropic
    a, b = float(clip["start"]), float(clip["end"])
    text = " ".join(t for x, y, t in segs if y >= a - 1 and x <= b + 1) or "(kaum Sprache)"
    prompt = f"""{HOOK_REGELN}
Streamer: {s['name']}. Bisheriger Hook (zu schwach): {clip.get('hook')!r}. Beschreibung: {clip.get('caption')!r}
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

# ---------------------------------------------------------------- Rendern (9:16, streamer-unabhaengig)
def render_short(s, vod, start, end, name, hook):
    W = gg.WORK
    raw, out, ass = W / f"{name}_raw.mp4", W / f"{name}.mp4", W / f"{name}.ass"
    gg.sh(["yt-dlp", "--no-progress", "-f", "b[vcodec!=none][height<=1080]/b[vcodec!=none]", "-S", "res:1080,fps",
           "--download-sections", f"*{start:.1f}-{end:.1f}", "--force-keyframes-at-cuts", "-o", str(raw), vod_url(s, vod)])
    # Robin 07.12.2026: kein verschwommener Hintergrund mehr. Spielbild groesser (1080x720, Seiten leicht beschnitten)
    # auf Graphit mit orangen Akzentlinien; Hook darueber (y 470), Untertitel darunter (y 1460)
    text = gg.subtitles(raw, ass, hook, 1460, 470)
    hook_ganze_zeit(ass)
    fc = ("[0:v]scale=1280:720,crop=1080:720[fg];"
          "color=c=0x16171A:s=1080x1920:r=30[bg0];[bg0][fg]overlay=0:600:shortest=1,"
          "drawbox=x=0:y=588:w=1080:h=10:color=0xFF6A1A:t=fill,drawbox=x=0:y=1322:w=1080:h=10:color=0xFF6A1A:t=fill,"
          f"format=yuv420p[st];[st]ass={ass.name}:fontsdir=fonts[v]")
    fonts = W / "fonts"
    fonts.mkdir(exist_ok=True)
    (fonts / "Anton-Regular.ttf").write_bytes((gg.HERE / "fonts" / "Anton-Regular.ttf").read_bytes())
    gg.sh(["ffmpeg", "-y", "-loglevel", "error", "-filter_threads", "1", "-i", raw.name, "-filter_complex", fc,
           "-map", "[v]", "-map", "0:a", *gg.EXPORT, out.name], cwd=W)
    raw.unlink(missing_ok=True)
    problem = gg.qa_check(out)
    if problem:
        print(f"  QA-Pruefung fehlgeschlagen ({problem}) - verworfen", flush=True)
        out.unlink(missing_ok=True)
        return None, ""
    return out, text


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


def yt_upload(path, title, desc, tags, publish_at=None):
    from upload.upload_video import upload
    if publish_at is None:  # sofort öffentlich (Robin 04.12.2026: "1 Short jetzt direkt hoch")
        return upload(str(path), title, desc, tags, privacy_status="public")
    return upload(str(path), title, desc, tags, publish_at=publish_at)


def desc_for(s, caption):
    return (f"{caption}\n\n🎥 Streamer: {s['name']} – {credit(s)}\nSchaut live vorbei und lasst einen Follow da!\n\n"
            f"Clip mit Erlaubnis von {s['name']} ({s['erlaubnis'].get('quelle')}).\n"
            "Du bist der Streamer und willst den Clip entfernt haben? Kurz schreiben – wird sofort erledigt.\n\n"
            f"#{s['key']} #streamer #twitchclips #deutsch #shorts")


def shorts(count, test, sofort=False):
    st = load_state()
    gg.WORK.mkdir(exist_ok=True)
    gg.LANG = "de"
    sl = streamers()
    if not sl:
        print("Keine Streamer mit belegter Erlaubnis in streamers.json – nichts zu tun.")
        return 0
    slots = publish_slots(count, st)
    done = 0
    for i, s in enumerate(sl):
        need = count // len(sl) + (1 if i < count % len(sl) else 0)
        if need <= 0:
            continue
        try:
            for vod, title, dur in vods(s)[:3]:
                if done >= count or need <= 0:
                    break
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
                ts = gg.peaks(audio, skip=[(a - off, b - off) for a, b in used])
                cands = [(t + off, [(a + off, b + off, x) for a, b, x in gg.transcribe_window(audio, t)]) for t in ts]
                picks = gg.choose(cands, need + 2, title, s)
                for c in picks:
                    if done >= count or need <= 0:
                        break
                    a, b = float(c["start"]), float(c["end"])
                    if any(not (b <= us or a >= ue) for us, ue in used):
                        continue
                    better_hook(s, c, [seg for _, sg in cands for seg in sg])
                    out, text = render_short(s, vod, a - 0.3, b + 0.4, f"{s['key']}_{int(a)}", c.get("hook", ""))
                    if out is None:
                        info["rejected"].append([a, b])
                        continue
                    hook = (c.get("hook") or c.get("caption", "")[:60]).strip()
                    ytitle = f"{c.get('titel') or hook} #shorts"
                    clip = {"start": a, "end": b, "hook": hook, "caption": c.get("caption", ""), "date": dt.date.today().isoformat(),
                            "score": c.get("score")}
                    if not test:
                        when = slots[done].astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
                        if sofort and done == 0:
                            when = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
                        clip["youtube"] = yt_upload(out, ytitle, desc_for(s, c.get("caption", "")),
                                                    [s["name"], "streamer", "twitch clips", "deutsch", "shorts"],
                                                    None if (sofort and done == 0) else when)
                        clip["publish_at"] = when
                        st["uploads"].append({"id": clip["youtube"], "art": "short", "streamer": s["key"], "at": when})
                        if tiktok_aktiv():
                            try:
                                gg.queue(out, f"{s['name']}: {hook}"[:90], tiktok_caption(s, c.get("caption", "")), round(b - a, 1))
                                clip["tiktok"] = True
                            except Exception as e:  # noqa: BLE001  YouTube-Upload ist schon durch
                                print("  TikTok-Entwurf fehlgeschlagen:", e, flush=True)
                    info["clips"].append(clip)
                    used.append((a, b))
                    done += 1
                    need -= 1
                    save_state(st)
                info["rejected"].extend([[t + off - 30, t + off + 25] for t in ts])
                audio.unlink(missing_ok=True)
                save_state(st)
        except Exception as e:  # noqa: BLE001  ein Streamer darf die anderen nicht blockieren
            print(f"[{s['key']}] Fehler: {e}", flush=True)
    print(f"fertig: {done} Shorts")
    return done


def lang(test, tage=7, max_clips=12):
    """Zusammenschnitt (16:9) der besten Clips der letzten Tage als Countdown: Intro, je Clip eine Karte (#N),
    Bauchbinde, Untertitel, Zoom + Popup am lautesten Moment, Outro. Jeder Clip wird vorher geprueft
    (Schwarzbild/Standbild/unscharf) und sonst weggelassen. Robin 07.12.2026."""
    from streamschnitt import fx
    st = load_state()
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
            if c.get("date", "") >= seit and (alle or not c.get("im_langvideo")):
                pool.append((float(c.get("score") or 5), vid, s, c))
    pool.sort(key=lambda x: -x[0])
    pool = pool[:max_clips + 4]          # Reserve fuer Clips, die die Pruefung nicht bestehen
    if len(pool) < 5:
        print(f"nur {len(pool)} Clips – kein Langvideo")
        return 0
    fertig = []                          # (score, vid, s, c, pfad)
    for k, (score, vid, s, c) in enumerate(pool):
        if len(fertig) >= max_clips:
            break
        raw = W / f"lang_{k}_raw.mp4"
        try:
            gg.sh(["yt-dlp", "--no-progress", "-f", "b[vcodec!=none][height<=1080]/b[vcodec!=none]", "-S", "res:1080,fps",
                   "--download-sections", f"*{c['start'] - 1:.1f}-{c['end'] + 1:.1f}", "--force-keyframes-at-cuts",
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
                     " · ".join(sorted({x[2]["name"] for x in good})), dur=2.6)]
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
    title = f"Top {n} Stream-Momente der Woche: {good[-1][3]['hook']}"
    desc = ("Die stärksten Clips deutscher Streamer der letzten Tage – als Countdown.\n\nKapitel:\n" + "\n".join(chapters) +
            "\n\nStreamer:\n" + "\n".join(f"{s['name']}: {credit(s)}" for s in {x[2]['key']: x[2] for x in good}.values()) +
            "\n\nAlle Clips mit Erlaubnis der Streamer.")
    print("Titel:", title)
    print(desc)
    if not test:
        vid = yt_upload(final, title[:100], desc, namen + ["stream highlights", "twitch clips deutsch"])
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

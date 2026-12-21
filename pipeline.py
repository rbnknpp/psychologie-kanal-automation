"""Kompletter Lauf: Themen generieren -> Sprache -> Hintergrund -> Video rendern.

Erzeugt pro Lauf ZWEI unabhaengige Inhalte (keine gemeinsamen Fakten):
  - config.SHORTS_PER_RUN Shorts (9:16, ~60s)
  - 1 Longform-Video (16:9) aus eigenen, anderen Fakten, mindestens
    config.LONGFORM_MIN_DURATION_SECONDS lang (Monetarisierungs-Schwelle)

Aufruf:  python pipeline.py
"""
import os
import datetime
import json
import re

import config
import state
from content.script_generator import generate_facts, generate_longform_theme
from tts import stimme
from tts.edge_tts_engine import synthesize
from video.captions import build_ass
from video.stock_footage import fetch_clips
from video.ai_scenes import build_scene_video
from video import looks, looks_quer
from video.render import render_segment, concat_segments
from video.thumbnail import build_thumbnail, build_cover
from video.intro import get_or_build_intro
from video.srt import build_srt
from content.hypnosis_script import generate_hypnosis_script
from video.hypnosis import build_voice_track, build_still, render_hypnosis
from video.ambient_music import build_music_loop
from video import rain as rain_video


SHORT_CLIP_SECONDS = 10      # ein Hintergrund-Clip pro ~10s Short
LONGFORM_CLIP_SECONDS = 18   # pro ~18s Longform-Segment (spart Downloads/Speicher)


def _slugify(text: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return s[:60] or "clip"


def _fmt_timestamp(seconds: float) -> str:
    total = int(seconds)
    h, rem = divmod(total, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def _cross_link_line() -> str:
    sleep = f"{config.SLEEP_LINK_TEXT}: {config.SLEEP_LINK_URL}"
    return f"{config.BOOK_LINE}\n\n{sleep}" if config.BOOK_LINE else sleep


def _plan_optik(i: int, day: datetime.date) -> str:
    """Optik-Test: Wechsel im Zwei-Tage-Takt. Der Abo-Test wechselt taeglich ((i + Tag) % 2) - so kommt in je
    4 Tagen pro Uhrzeit jede Kombination aus Optik und Abo-Aufruf genau einmal vor (keine Vermischung)."""
    if getattr(config, "SHORTS_LOOK", None):
        return config.SHORTS_LOOK
    if not getattr(config, "SHORTS_AI_SCENES", True):
        return "stock"
    if not getattr(config, "SHORTS_OPTIK_TEST", False):
        return "animiert"
    return "animiert" if (i + day.toordinal() // 2) % 2 == 0 else "stock"


def _render_short(fact, item_dir):
    audio_path = item_dir / "audio.mp3"
    alignment = synthesize(fact["script"], str(audio_path))
    duration = alignment["duration"]

    # Robin 21.12.2026: Grafik-Look ohne Menschen und ohne KI-Bilder (Papier-Animation, 0 € Bildkosten)
    if os.getenv("PSY_GRAFIK"):
        from video import motion_kit
        try:
            fertig = motion_kit.baue_short(alignment["words"], duration, audio_path, fact["thumbnail_text"], item_dir)
        except Exception as e:  # noqa: BLE001
            print(f"  Grafik-Look fehlgeschlagen: {str(e)[:200]}")
            fertig = None
        if fertig:
            fact["optik"] = "grafik"
            print("  Optik: grafik")
            srt_path = item_dir / "captions.srt"
            build_srt(alignment["words"], str(srt_path))
            return fertig[0], fertig[1], srt_path, duration
        print("  ACHTUNG: Grafik-Look nicht möglich, Ersatz mit kostenlosen Stockvideos")
        fact["optik_plan"] = "stock"

    # Robin 30.11.2026: alle neuen Shorts im Look "Papierwelt" (Bilder, Titel, Untertitel, Vorschaubild aus video/looks.py)
    if fact.get("optik_plan") in looks.LOOKS:
        try:
            fertig = looks.baue_short(fact["optik_plan"], fact.get("image_prompts"), alignment["words"], duration,
                                      audio_path, fact["thumbnail_text"], item_dir)
        except Exception as e:  # noqa: BLE001
            print(f"  Look fehlgeschlagen: {str(e)[:200]}")
            fertig = None
        if fertig:
            fact["optik"] = fact["optik_plan"]
            print(f"  Optik: {fact['optik']}")
            srt_path = item_dir / "captions.srt"
            build_srt(alignment["words"], str(srt_path))
            return fertig[0], fertig[1], srt_path, duration
        print("  ACHTUNG: Look nicht möglich, dieser Short kommt im bisherigen Stil (Ersatz)")
        fact["optik_plan"] = "stock"

    ass_path = item_dir / "captions_short.ass"
    build_ass(alignment, str(ass_path), config.SHORT_RESOLUTION, config.CAPTION_FONT_SIZE_SHORT)

    # Robin 25.11.2026: animierte KI-Szenenbilder (wie „Was wäre wenn“) statt Pexels; Pexels nur als Ersatz
    bg = None
    if fact.get("optik_plan", "animiert") == "animiert" and fact.get("image_prompts"):
        try:
            scene = build_scene_video(fact["image_prompts"][:7], duration, item_dir / "scenes.mp4")
            bg = [scene] if scene else None
        except Exception as e:  # noqa: BLE001
            print(f"  Animierte Szenen fehlgeschlagen ({str(e)[:160]}) - nehme Stockvideos")
    # Tatsaechlich benutzte Optik merken (bei Bild-Ausfall wird aus "animiert" ein Stock-Short)
    fact["optik"] = "animiert" if bg else "stock"
    print(f"  Optik: {fact['optik']} (geplant: {fact.get('optik_plan', 'animiert')})")
    if not bg:
        bg = fetch_clips(
            fact["search_keywords"], orientation="portrait",
            count=max(1, round(duration / SHORT_CLIP_SECONDS)), min_duration=5,
        )
    cover_path = item_dir / "cover.png"
    build_cover(fact["thumbnail_text"], str(cover_path))

    out_path = item_dir / "short.mp4"
    render_segment(
        bg, str(audio_path), str(ass_path), str(out_path), config.SHORT_RESOLUTION, duration,
        hook_zoom=True, cover_path=str(cover_path),
    )

    thumb_path = item_dir / "thumbnail.jpg"
    build_thumbnail(fact["thumbnail_text"], str(thumb_path))

    srt_path = item_dir / "captions.srt"
    build_srt(alignment["words"], str(srt_path))

    return out_path, thumb_path, srt_path, duration


_long_look_aus = False      # True = Papierwelt im langen Video ausgefallen -> ganzes Video im bisherigen Stil
_long_bilder = []           # (Prompt, Bild) früherer Kapitel als Reserve


def _long_stand():
    """Womit gerade gerendert wird. Ändert sich das mitten im Video, werden alle Kapitel neu erstellt."""
    look = None if _long_look_aus else getattr(config, "LONGFORM_LOOK", None)
    return stimme.an("psychologie"), look


def _long_ton(fact, item_dir):
    """Sprachaufnahme eines Kapitels; beim Neubau mit derselben Stimme wird sie wiederverwendet (keine doppelten Kosten)."""
    for art in (["neu"] if stimme.an("psychologie") else ["alt"]):
        audio, info = item_dir / f"audio-{art}.mp3", item_dir / f"audio-{art}.json"
        if audio.exists() and info.exists():
            return audio, json.loads(info.read_text(encoding="utf-8"))
        alignment = synthesize(fact["script"], str(audio))
        if art == "neu" and not stimme.an("psychologie"):      # beim Sprechen ausgefallen: das ist schon die bisherige Stimme
            alt = item_dir / "audio-alt.mp3"
            audio.replace(alt)
            audio, info = alt, item_dir / "audio-alt.json"
        info.write_text(json.dumps(alignment, ensure_ascii=False), encoding="utf-8")
        return audio, alignment


def _render_longform_segment(fact, item_dir, nr=1):
    global _long_look_aus
    audio_path, alignment = _long_ton(fact, item_dir)
    duration = alignment["duration"]

    if _long_stand()[1] == "papierwelt":
        try:
            video, gesamt, words, bilder = looks_quer.baue_kapitel(
                fact.get("image_prompts"), alignment["words"], duration, audio_path, fact["title"], nr,
                config.LONGFORM_FACTS_START, item_dir, _long_bilder)
            _long_bilder.extend(bilder)
            return video, gesamt, words
        except Exception as e:  # noqa: BLE001
            _long_look_aus = True
            print(f"  ACHTUNG: Papierwelt im langen Video ausgefallen ({str(e)[:160]}), ganzes Video im bisherigen Stil")

    ass_path = item_dir / "captions_long.ass"
    build_ass(alignment, str(ass_path), config.LONGFORM_RESOLUTION, config.CAPTION_FONT_SIZE_LONG)

    bg = fetch_clips(
        fact["search_keywords"], orientation="landscape",
        count=max(1, round(duration / LONGFORM_CLIP_SECONDS)), min_duration=5,
    )
    out_path = item_dir / "segment.mp4"
    render_segment(bg, str(audio_path), str(ass_path), str(out_path), config.LONGFORM_RESOLUTION, duration)
    return out_path, duration, alignment["words"]


def run_longform(run_dir, extra_avoid: list[str] = None, out_name: str = "compilation"):
    """Generiert ein eigenstaendiges Longform-Video (eigene Fakten) bis zur
    Mindestlaenge und schreibt compilation.mp4 + *_metadata.json in run_dir.
    Gibt (compilation_meta, longform_facts) zurueck. Ruft state.record_facts auf."""
    longform_dir = run_dir / "longform"
    longform_dir.mkdir(parents=True, exist_ok=True)

    print(f"Generiere Fakten fuer Longform-Video (Ziel: >= {config.LONGFORM_MIN_DURATION_SECONDS // 60} Min)...")
    longform_facts = []
    longform_segments = []
    longform_dirs = []
    chapters = [(0.0, "Intro")]
    all_words = []
    total_duration = 0.0
    global _long_look_aus
    _long_look_aus = False
    _long_bilder.clear()
    # 3.0 muss zu video/intro.py:build_intro()'s Default passen
    intro_duration = looks_quer.INTRO_SEK if _long_stand()[1] else 3.0
    cursor = intro_duration
    batch_size = config.LONGFORM_FACTS_START
    all_used_titles = list(extra_avoid or [])
    theme = generate_longform_theme(state.load().get("used_longform_themes", [])[-60:])
    print(f"Oberthema: {theme['theme']} | Titel: {theme['title']}")

    while total_duration < config.LONGFORM_MIN_DURATION_SECONDS and len(longform_facts) < config.LONGFORM_MAX_FACTS:
        remaining_budget = config.LONGFORM_MAX_FACTS - len(longform_facts)
        n = min(batch_size, remaining_budget)
        new_facts = generate_facts(n, extra_avoid=all_used_titles, theme=theme["theme"])
        all_used_titles += [f["title"] for f in new_facts]

        for fact in new_facts:
            idx = len(longform_facts) + 1
            item_dir = longform_dir / f"{idx:02d}-{_slugify(fact['title'])}"
            item_dir.mkdir(parents=True, exist_ok=True)
            (item_dir / "fact.json").write_text(json.dumps(fact, ensure_ascii=False, indent=2), encoding="utf-8")
            print(f"  Longform-Segment ({idx}): {fact['title']} (bisher {total_duration/60:.1f} Min)")
            stand = _long_stand()
            fertig = [(fact, item_dir, _render_longform_segment(fact, item_dir, idx))]
            if _long_stand() != stand:
                # Neue Stimme oder Papierwelt mitten im Video ausgefallen: alle Teile neu, damit Stimme und Look nicht wechseln
                print("  Alle bisherigen Teile werden einheitlich neu erstellt ...")
                alle = [*zip(longform_facts, longform_dirs), (fact, item_dir)]
                while True:
                    stand = _long_stand()
                    fertig = [(f, d, _render_longform_segment(f, d, k)) for k, (f, d) in enumerate(alle, 1)]
                    if _long_stand() == stand:
                        break
                longform_facts, longform_segments, longform_dirs, all_words = [], [], [], []
                intro_duration = looks_quer.INTRO_SEK if stand[1] else 3.0
                chapters, cursor, total_duration = [(0.0, "Intro")], intro_duration, 0.0
            for f, d, (seg_out, duration, words) in fertig:
                longform_facts.append(f)
                longform_dirs.append(d)
                longform_segments.append(str(seg_out))
                chapters.append((cursor, f["thumbnail_text"]))
                all_words += [{"text": w["text"], "start": w["start"] + cursor, "end": w["end"] + cursor} for w in words]
                cursor += duration
                total_duration += duration

        batch_size = 3  # bei Nachgenerieren kleinere Haeppchen

    if total_duration < config.LONGFORM_MIN_DURATION_SECONDS:
        # Regel Robin 09.11.2026: Longform immer mindestens 10 Minuten - sonst nicht hochladen
        raise RuntimeError(f"Longform-Video nur {total_duration/60:.1f} Min "
                           f"(Pflicht {config.LONGFORM_MIN_DURATION_SECONDS/60:.0f} Min) - wird nicht hochgeladen.")

    print("Baue Longform-Video (mit Intro)...")
    compilation_out = run_dir / f"{out_name}.mp4"
    papier = _long_stand()[1] == "papierwelt" and bool(_long_bilder)
    intro_video = str(looks_quer.intro(theme["title"], _long_bilder[0][1], longform_dir / "intro.mp4")) if papier else get_or_build_intro()
    concat_segments([intro_video] + longform_segments, str(compilation_out))

    titles = ", ".join(f["title"] for f in longform_facts)
    hashtag = config.NICHE_LABEL.lower().replace(" ", "")
    thumb_path = run_dir / f"{out_name}_thumbnail.jpg"
    if papier:
        looks.vorschau_quer("papierwelt", _long_bilder[0][1], theme["thumbnail_text"], str(thumb_path))
    else:
        build_thumbnail(theme["thumbnail_text"], str(thumb_path))

    srt_path = run_dir / f"{out_name}.srt"
    build_srt(all_words, str(srt_path))

    chapters_block = "\n".join(f"{_fmt_timestamp(t)} {label}" for t, label in chapters)

    compilation_meta = {
        "title": theme["title"][:100],
        "description": (
            f"{theme['description']}\n\n"
            f"In diesem Video: {titles}.\n\n"
            f"Kapitel:\n{chapters_block}\n\n"
            f"{_cross_link_line()}\n\n"
            f"#{hashtag} #fakten #wusstestdu"
        ),
        "tags": (["papierkunst langvideo"] if papier else []) + sorted({t for f in longform_facts for t in f["tags"]})[:500],
        "is_short": False,
        "video_path": str(compilation_out),
        "thumbnail_path": str(thumb_path),
        "srt_path": str(srt_path),
        "comment_prompt": theme["comment_prompt"],
    }
    (run_dir / f"{out_name}_metadata.json").write_text(
        json.dumps(compilation_meta, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    state.record_facts(longform_facts)
    st = state.load()
    st["used_longform_themes"] = (st.get("used_longform_themes", []) + [theme["theme"]])[-100:]
    state.save(st)

    print(f"Fertig. Longform-Video ({len(longform_facts)} Fakten, {total_duration/60:.1f} Min) in {compilation_out}")
    return compilation_meta, longform_facts


def run(shorts_n: int = None, skip_longform: bool = False):
    shorts_n = shorts_n or config.SHORTS_PER_RUN
    run_date = datetime.date.today().isoformat()
    run_dir = config.OUTPUT_DIR / run_date
    shorts_dir = run_dir / "shorts"
    shorts_dir.mkdir(parents=True, exist_ok=True)

    manifest = []

    # --- Shorts -------------------------------------------------------------
    print(f"[1/3] Generiere {shorts_n} Fakten fuer Shorts...")
    shorts_facts = generate_facts(shorts_n)

    for i, fact in enumerate(shorts_facts, start=1):
        # Abo-Aufruf-Test: jeder zweite Short (Startpunkt wechselt taeglich) endet mit einem Abo-Satz
        fact["abo_aufruf"] = bool(getattr(config, "SUBSCRIBE_TEST", False)) and (i + datetime.date.today().toordinal()) % 2 == 0
        if fact["abo_aufruf"]:
            fact["script"] = f"{fact['script'].rstrip()} {config.SUBSCRIBE_LINES[i % len(config.SUBSCRIBE_LINES)]}"
        fact["optik_plan"] = _plan_optik(i, datetime.date.today())
        item_dir = shorts_dir / f"{i:02d}-{_slugify(fact['title'])}"
        item_dir.mkdir(parents=True, exist_ok=True)
        (item_dir / "fact.json").write_text(json.dumps(fact, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"[2/3] Short ({i}/{shorts_n}): {fact['title']}")
        short_out, thumb_out, srt_out, _ = _render_short(fact, item_dir)
        manifest.append({
            "title": fact["title"],
            "description": f"{fact['description']}\n\n{_cross_link_line()}\n\n#Shorts",
            "tags": [config.OPTIK_TAGS[fact["optik"]]] + fact["tags"],  # zuerst, damit der Tag nie gekuerzt wird
            "is_short": True,
            "video_path": str(short_out),
            "thumbnail_path": str(thumb_out),
            "srt_path": str(srt_out),
            "comment_prompt": fact["comment_prompt"],
        })
        # Nach jedem Short sofort schreiben - stuerzt der Longform-Teil danach
        # ab, sind die bereits fertigen Shorts trotzdem hochladbar statt verloren.
        (run_dir / "manifest.json").write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
        )

    state.record_facts(shorts_facts)

    if skip_longform:
        print(f"Ohne langes Video. Fertig, {shorts_n} Short(s) in {run_dir}")
        return run_dir

    # --- Langes Video: seit 23.10.2026 Regen-Video (3 Std), sonst Themen-Deep-Dive
    mode = getattr(config, "LONGFORM_MODE", "themen")
    lw = getattr(config, "LONGFORM_WEEKDAYS", None)
    if lw is not None and mode != "aus" and datetime.date.today().weekday() not in lw:
        print("[3/3] Heute kein langes Video (config.LONGFORM_WEEKDAYS).")
        mode = "aus_heute"
    if mode == "aus_heute":
        pass
    elif getattr(config, "LONGFORM_SKIP_ON_HYPNOSIS_DAYS", False) and datetime.date.today().weekday() in config.HYPNOSIS_WEEKDAYS:
        print("[3/3] Heute kein Themen-Langvideo - an Hypnose-Tagen kommt nur das Stunden-Video.")
    elif mode == "aus":
        print("[3/3] Langes Video ist abgeschaltet (config.LONGFORM_MODE = 'aus').")
    elif mode == "regen":
        print("[3/3] Regen-Video...")
        try:
            manifest.append(run_rain(run_dir))
        except Exception as e:
            print(f"  Regen-Video fehlgeschlagen, wird heute ausgelassen: {e}")
    else:
        print("[3/3] Longform-Video...")
        try:
            long_meta, longform_facts = run_longform(
                run_dir, extra_avoid=[f["title"] for f in shorts_facts]
            )
            manifest.append(long_meta)
        except RuntimeError as e:
            print(f"  Longform ausgelassen: {e}")
    (run_dir / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    # --- Entspannungsvideo zusaetzlich an den Hypnose-Tagen. Schlaegt es fehl, bleiben
    # Shorts und langes Video trotzdem hochladbar.
    if datetime.date.today().weekday() in config.HYPNOSIS_WEEKDAYS:
        print("[+] Entspannungsvideo (1-2 Std)...")
        try:
            manifest.append(run_hypnosis(run_dir))
            (run_dir / "manifest.json").write_text(
                json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
            )
        except Exception as e:
            print(f"  Entspannungsvideo fehlgeschlagen, wird heute ausgelassen: {e}")

    print(f"Fertig. {shorts_n} Shorts + {len(manifest) - shorts_n} lange(s) Video(s) in {run_dir}")
    return run_dir


def run_rain(run_dir, total_seconds: int = None) -> dict:
    """Regen-Video: Szene des Tages (Foto + Klangfarbe), Musikschleife, Standbild-Video
    (3 Std, an config.RAIN_LONG_WEEKDAYS 8 Std)."""
    today = datetime.date.today()
    if not total_seconds:
        total_seconds = config.RAIN_LONG_SECONDS if today.weekday() in config.RAIN_LONG_WEEKDAYS else config.RAIN_TOTAL_SECONDS
    scene = rain_video.scene_for(today)
    work = run_dir / "rain"
    work.mkdir(parents=True, exist_ok=True)
    hours = round(total_seconds / 3600)
    still, thumb = rain_video.build_still(scene, hours, work)
    music = build_music_loop(work / "music.wav", seed=f"regen-{today.isoformat()}") if scene["music"] else None
    out = run_dir / "rain.mp4"
    print(f"  Szene: {scene['name']} ({'mit Musik' if music else 'ohne Musik'}{', mit Donner' if scene['thunder'] else ''})")
    rain_video.render_rain(still, out, total_seconds, scene, music)
    extra = " & sanfte Musik" if music else ""
    meta = {
        "title": f"{scene['name']} – {hours} Stunden Regengeräusche{extra} zum Einschlafen"[:100],
        "description": (
            f"{scene['name']}: {hours} Stunden ruhige Regengeräusche{extra} zum Einschlafen, Entspannen, "
            "Lernen oder Lesen. Ohne plötzliche laute Geräusche; "
            "am Ende wird der Ton langsam leiser.\n\n"
            "Tipp: Lautstärke niedrig stellen und den Bildschirm ausschalten.\n\n"
            "Klänge und Musik sind künstlich erzeugt, das Foto stammt von Pexels.\n\n"
            f"{_cross_link_line()}\n\n#regen #regengeräusche #einschlafen #schlafmusik #entspannung"
        ),
        "tags": ["regen", "regengeräusche", "einschlafen", "schlafen", "entspannung", "rain sounds",
                 "regen zum einschlafen", "schlafmusik", "naturgeräusche", "meditation"]
                + (["gewitter", "donner"] if scene["thunder"] else []),
        "is_short": False,
        "video_path": str(out),
        "thumbnail_path": str(thumb),
        "playlist": config.RAIN_PLAYLIST_NAME,
        "publish_time": config.RAIN_PUBLISH_TIME,
        "comment_prompt": "Wobei hörst du Regen am liebsten – Einschlafen, Lernen oder Lesen? 🌧️",
    }
    (run_dir / "rain_metadata.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Fertig. Regen-Video ({hours} Std) in {out}")
    return meta


_HYPNOSIS_THEMES_FILE = config.ROOT / "hypnosis_themes.json"


def run_hypnosis(run_dir, total_seconds: int = None, script: dict = None) -> dict:
    """Einschlaf-Hypnose: Skript (Claude) -> langsame Stimme mit Pausen -> Klangteppich
    bis zur Ziellaenge -> Standbild-Video. Schreibt hypnosis.mp4 + Metadaten in run_dir."""
    total_seconds = total_seconds or config.HYPNOSIS_TOTAL_SECONDS
    used = json.loads(_HYPNOSIS_THEMES_FILE.read_text(encoding="utf-8")) if _HYPNOSIS_THEMES_FILE.exists() else []
    script = script or generate_hypnosis_script(avoid_themes=used[-45:])
    work = run_dir / "hypnosis"
    work.mkdir(parents=True, exist_ok=True)
    (work / "script.json").write_text(json.dumps(script, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"  Thema: {script['theme']} ({len(script['sections'])} Abschnitte)")
    voice, chapters = build_voice_track(script["sections"], work / "parts")
    lead_in = 15.0
    voice_end = lead_in + _audio_seconds(voice)
    if voice_end > total_seconds - 180:
        total_seconds = int(voice_end + 600)  # Stimme nie abschneiden, danach mind. 10 Min Klang
    still = build_still(script["thumbnail_text"], work / "still.jpg")
    music = build_music_loop(work / "music.wav", seed=script["theme"])
    out = run_dir / "hypnosis.mp4"
    print(f"  Rendere {total_seconds // 60} Min (Stimme bis {voice_end / 60:.1f} Min)...")
    render_hypnosis(voice, still, out, total_seconds, lead_in=lead_in, music=music)

    # Das ruhige Standbild ist auch das Thumbnail (passt besser als der laute Fakten-Stil)
    thumb = still
    chapter_lines = ["00:00 Ankommen"] + [
        f"{_fmt_timestamp(t + lead_in)} {label}" for t, label in chapters if t > 0
    ] + [f"{_fmt_timestamp(voice_end + 5)} Nur noch Musik zum Weiterschlafen"]
    minutes = total_seconds // 60
    hours = f"{minutes // 60} Std" if minutes % 60 == 0 else f"{minutes} Min"
    title = script["title"].strip()
    if "hypnose" not in title.lower() and "entspann" not in title.lower():
        title = f"{title} | {hours} Entspannung & Einschlafen"
    meta = {
        "title": title[:100],
        "description": (
            f"{script['description']}\n\n"
            f"Kapitel:\n" + "\n".join(chapter_lines) + "\n\n"
            "Hinweis: Nicht beim Autofahren oder Bedienen von Maschinen anhören. "
            "Diese Entspannung ersetzt keine ärztliche oder therapeutische Behandlung. "
            "Stimme und Musik sind KI-generiert.\n\n"
            f"{_cross_link_line()}\n\n#einschlafen #hypnose #entspannung #schlafen"
        ),
        "tags": sorted(set(script.get("tags", []) + ["einschlafen", "hypnose", "entspannung", "schlaf", "meditation"]))[:30],
        "is_short": False,
        "video_path": str(out),
        "thumbnail_path": str(thumb),
        "playlist": config.HYPNOSIS_PLAYLIST_NAME,
        "publish_time": config.HYPNOSIS_PUBLISH_TIME,
        "comment_prompt": "Bei welcher Stelle bist du eingeschlafen? 🌙",
    }
    (run_dir / "hypnosis_metadata.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    _HYPNOSIS_THEMES_FILE.write_text(json.dumps(used + [script["theme"]], ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Fertig. Hypnose-Video ({minutes} Min) in {out}")
    return meta


def _audio_seconds(path) -> float:
    import subprocess
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", str(path)],
        capture_output=True, text=True, check=True,
    )
    return float(out.stdout.strip())


if __name__ == "__main__":
    import sys
    import projekt
    if "--test" not in sys.argv and not projekt.aktiv("yt-psychologie"):
        print("Kanal-Schalter: yt-psychologie ruht – nichts zu tun.")
        sys.exit(0)

    if "--test" in sys.argv:  # Cloud-Testlauf: 1 Short, kein langes Video
        run(shorts_n=1, skip_longform=True)
    elif "--no-longform" in sys.argv:  # nur die Shorts (z.B. Neuerzeugung nach einem Fehler)
        run(skip_longform=True)
    else:
        run()

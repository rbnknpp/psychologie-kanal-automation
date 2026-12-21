"""Neue, natürliche Stimmen für alle Kanäle (von Robin am 30.11.2026 nach Hörproben ausgewählt).

Der Ton kommt von Google Gemini über die Supabase-Funktion "stimme" (Zugang PFLEGE_UPLOAD_TOKEN, Kostenprotokoll,
Monatslimit). Gemini liefert keine Wortzeiten, darum erkennt faster-whisper die Wörter im fertigen Ton und ordne()
überträgt die Zeiten auf UNSEREN Text. Weicht der Ton zu stark vom Text ab, gilt er als Fehler.

AUSGESCHALTET, solange STIMME_AN leer ist. Einschalten je Bereich, z. B. STIMME_AN="psychologie,hypnose,pflege".
Bei jedem Fehler: StimmeFehler -> der Aufrufer nimmt für das GANZE Video die bisherige Stimme (nie mitten im Video wechseln).
Ausnahme (Robin 17.12.2026): Ist das Google-Tageslimit des Flash-Modells voll, wird das GANZE Video noch einmal mit dem
Lite-Modell und denselben Sprechern gesprochen. Die alte Stimme kommt nur, wenn auch Lite scheitert.
"""
import difflib
import os
import re
import time
import wave

import numpy as np
import requests

URL = "https://kfiiaqjzzwwacthzrcut.supabase.co/functions/v1/stimme"
LITE, FLASH = "gemini-3.8-flash-lite-tts", "gemini-3.8-flash-tts"
MAX_ZEICHEN = 1500      # lange Texte satzweise aufteilen, damit die Stimme gleichmäßig bleibt
PAUSE = 0.35            # Sekunden zwischen zwei Textteilen
MIN_TREFFER = 0.6       # so viel vom Text muss die Spracherkennung wiederfinden (Zahlen/Fremdwörter weichen normal ab)
RATE = 24000

PROFILE = {
    "psychologie": ("Algieba", LITE, "Natürlich und warm erzählt, wie einem guten Freund. Neugierig, lebendige Betonung, zügiges Tempo, kleine natürliche Pausen."),
    "waswaerewenn": ("Sadaltager", LITE, "Spannend und staunend erzählt, wie in einer guten Wissenssendung. Klar, lebendig und neugierig."),
    "hypnose": ("Enceladus", LITE, "Sehr ruhig, sanft und langsam gesprochen, mit langen Pausen. Entspannt, aber nicht geflüstert."),
    # Pflege: Dialogfiguren wie in Hörprobe I (Flash), Herr Becker = Stimme aus Probe B
    "hilde": ("Gacrux", FLASH, "84-jährige Frau, stur aber herzlich, etwas langsam, leicht brüchige Altersstimme, natürlich wie im echten Gespräch."),
    "anja": ("Kore", FLASH, "Tochter Anfang fünfzig, liebevoll und etwas besorgt, natürlich gesprochen wie im echten Gespräch."),
    "jana": ("Sulafat", FLASH, "Junge Pflegefachkraft, freundlich, beruhigend und kompetent, natürlich wie im echten Gespräch."),
    "leon": ("Puck", FLASH, "Azubi, etwa zwanzig, neugierig und etwas unsicher, natürlich gesprochen."),
    "becker": ("Algieba", FLASH, "Pflegeberater um die fünfzig, sachlich, freundlich und vertrauenswürdig."),
    # Noch nicht von Robin ausgewählt (Vorschlag: Janas Stimme) -> eigener Schalter "pflege-erklaerung"
    # GG Setup (Robin 07.12.2026: keine Roboterstimme) – junger, lockerer Tech-Erklärer
    "ggsetup": ("Puck", FLASH, "Junger deutscher Gaming- und Tech-YouTuber, locker, begeistert und schnell, wie im Gespräch mit Freunden. Natürliche Betonung, keine Werbestimme."),
    "pflege-erklaerung": ("Sulafat", LITE, "Freundlich, ruhig und verständlich erklärt, natürliche Betonung, angenehmes Tempo."),
}
BEREICH = {k: "pflege" for k in ("hilde", "anja", "jana", "leon", "becker")}
# Gratis-Stimme (Robin 21.12.2026): Supertonic 3 läuft lokal im Runner, kostet nichts. Robin wählte M5 und F4.
# Pflege bleibt bewusst bei Gemini (Instagram-Qualität). Abschalten: STIMME_GRATIS="" -> wieder Gemini.
GRATIS_STANDARD = "waswaerewenn:M5,ggsetup:M5,psychologie:M5,schnaeppchen:F4"
PROFILE["schnaeppchen"] = ("F4", LITE, "")   # Schnäppchen-Radar (Affiliate), nur Gratis-Stimme
_supertonic = None


def _gratis(profil):
    roh = os.getenv("STIMME_GRATIS", GRATIS_STANDARD)
    return dict(x.strip().split(":", 1) for x in roh.split(",") if ":" in x).get(profil)


def _hole_gratis(text, stimme):
    """Supertonic 3 lokal -> WAV-Bytes (24 kHz, mono, 16 bit) wie von der Funktion "stimme"."""
    global _supertonic
    import io
    try:
        if _supertonic is None:
            from supertonic import TTS
            _supertonic = TTS()
        wav, _ = _supertonic.synthesize(text, voice_style=_supertonic.get_voice_style(stimme), lang="de")
    except Exception as e:  # noqa: BLE001
        raise StimmeFehler(f"Gratis-Stimme: {type(e).__name__}: {str(e)[:200]}")
    x = np.asarray(wav, np.float32).squeeze()
    sr = int(getattr(_supertonic, "sample_rate", 44100))
    if sr != RATE:
        try:
            from math import gcd
            from scipy.signal import resample_poly
            g = gcd(RATE, sr)
            x = resample_poly(x, RATE // g, sr // g)
        except ImportError:
            n = int(len(x) * RATE / sr)
            x = np.interp(np.arange(n) * sr / RATE, np.arange(len(x)), x)
    pcm = (np.clip(x, -1, 1) * 32767).astype(np.int16)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(pcm.tobytes())
    return buf.getvalue()
_gesperrt = False
_flash_voll = False     # Tageslimit von Flash erreicht -> für den Rest des Laufs Lite mit derselben Stimme
_whisper = None


class StimmeFehler(RuntimeError):
    pass


class FlashVoll(StimmeFehler):
    """Tageslimit des Flash-Modells erreicht; Lite hat ein eigenes Limit."""


def _modell(profil):
    m = PROFILE[profil][1]
    return LITE if (m == FLASH and _flash_voll) else m


def _mit_lite_ersatz(fn):
    """Führt fn() aus; ist Flash am Tageslimit, wird das ganze Video einmal mit Lite wiederholt."""
    global _flash_voll
    try:
        return fn()
    except FlashVoll as e:
        _flash_voll = True
        print(f"  Flash-Tageslimit erreicht, ab jetzt Lite-Stimme (gleiche Sprecher): {str(e)[:160]}")
        return fn()


def an(profil):
    """Ist die neue Stimme für dieses Profil eingeschaltet (und in diesem Lauf noch nicht ausgefallen)?"""
    erlaubt = {x.strip() for x in os.getenv("STIMME_AN", "").split(",") if x.strip()}
    if _gesperrt or BEREICH.get(profil, profil) not in erlaubt:
        return False
    return bool(_gratis(profil)) or bool(os.getenv("PFLEGE_UPLOAD_TOKEN", "").strip())


def ausfall(grund):
    """Neue Stimme für den Rest dieses Laufs abschalten."""
    global _gesperrt
    _gesperrt = True
    print(f"  Neue Stimme ausgefallen, ab jetzt bisherige Stimme: {str(grund)[:250]}")


def teile(text, maxz=MAX_ZEICHEN):
    """Teilt an Satzenden; ein einzelner überlanger Satz wird an Wortgrenzen geteilt."""
    out, cur = [], ""
    for satz in re.split(r"(?<=[.!?…])\s+", text.strip()):
        stuecke = [satz]
        if len(satz) > maxz:
            stuecke, z = [], ""
            for w in satz.split():
                if z and len(z) + 1 + len(w) > maxz:
                    stuecke.append(z)
                    z = w
                else:
                    z = f"{z} {w}".strip()
            stuecke.append(z)
        for s in stuecke:
            if cur and len(cur) + 1 + len(s) > maxz:
                out.append(cur)
                cur = s
            else:
                cur = f"{cur} {s}".strip()
    return out + [cur] if cur else out


def _hole(text, profil, versuche=5):
    if _gratis(profil):
        return _hole_gratis(text, _gratis(profil))
    stimme, _, stil = PROFILE[profil]
    modell = _modell(profil)
    kopf = {"x-pflege-token": os.environ["PFLEGE_UPLOAD_TOKEN"].strip()}
    daten = {"text": text, "voice": stimme, "model": modell, "style": stil, "quelle": profil}
    fehler = ""
    for n in range(versuche):
        try:
            r = requests.post(URL, json=daten, headers=kopf, timeout=150)
            if r.status_code == 200 and r.headers.get("Content-Type", "").startswith("audio/"):
                return r.content
            fehler = f"{r.status_code}: {r.text[:300]}"
            # Monatslimit, Tageslimit, falscher Zugang oder falsche Anfrage: Warten hilft nicht
            if r.status_code == 429 and "per day" in r.text and modell == FLASH:
                raise FlashVoll(fehler)
            if r.status_code in (400, 401, 402, 403) or "per day" in r.text:
                break
        except requests.RequestException as e:
            fehler = type(e).__name__
        if n + 1 < versuche:
            time.sleep(min(60, 8 * 2 ** n))
    raise StimmeFehler(fehler)


def _pcm(wav_bytes):
    import io
    with wave.open(io.BytesIO(wav_bytes), "rb") as w:
        if (w.getframerate(), w.getnchannels(), w.getsampwidth()) != (RATE, 1, 2):
            raise StimmeFehler("unerwartetes Tonformat")
        return np.frombuffer(w.readframes(w.getnframes()), np.int16)


def _schreibe(pfad, pcm):
    with wave.open(str(pfad), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(pcm.astype(np.int16).tobytes())


def sprich(text, profil, wav_pfad):
    """Spricht den Text in eine WAV-Datei. Rückgabe: [(Textteil, Start, Ende)] in Sekunden."""
    stuecke, zeiten, t = [], [], 0.0
    abschnitte = teile(text)
    if not abschnitte:
        raise StimmeFehler("leerer Text")
    for i, s in enumerate(abschnitte):
        a = _pcm(_hole(s, profil))
        dauer = len(a) / RATE
        if dauer < 0.25 or dauer > 4 + len(s) / 4 or int(np.abs(a.astype(np.int32)).max()) < 300:
            raise StimmeFehler(f"Ton unplausibel ({dauer:.1f}s für {len(s)} Zeichen)")
        stuecke.append(a)
        zeiten.append((s, t, t + dauer))
        t += dauer
        if i + 1 < len(abschnitte):
            stuecke.append(np.zeros(int(RATE * PAUSE), np.int16))
            t += int(RATE * PAUSE) / RATE
    _schreibe(wav_pfad, np.concatenate(stuecke))
    return zeiten


def _norm(w):
    return re.sub(r"[^\wäöüß]", "", w.lower())


def ordne(text, gehoert, t0, t1):
    """Überträgt gehörte Wortzeiten [(start, ende, wort)] auf die Wörter von `text`. Rückgabe: (Wörter, Trefferquote).
    Wörter ohne Treffer (z. B. Zahlen) teilen sich die Lücke zwischen ihren Nachbarn nach Länge."""
    worte = [w for w in text.split() if _norm(w)]
    gehoert = [g for g in gehoert if _norm(g[2])]
    start, ende = [None] * len(worte), [None] * len(worte)
    sm = difflib.SequenceMatcher(None, [_norm(w) for w in worte], [_norm(g[2]) for g in gehoert], autojunk=False)
    treffer = 0
    for a, b, n in sm.get_matching_blocks():
        for k in range(n):
            start[a + k], ende[a + k] = gehoert[b + k][0], gehoert[b + k][1]
            treffer += 1
    i = 0
    while i < len(worte):
        if start[i] is not None:
            i += 1
            continue
        j = i
        while j < len(worte) and start[j] is None:
            j += 1
        # Ränder: nicht getroffene gehörte Wörter geben an, wo wirklich gesprochen wird
        links = ende[i - 1] if i else (gehoert[0][0] if gehoert else t0)
        rechts = start[j] if j < len(worte) else (gehoert[-1][1] if gehoert else t1)
        if rechts <= links:
            links, rechts = (max(t0, rechts - 0.05 * (j - i)), rechts) if j < len(worte) else (links, min(t1, links + 0.05 * (j - i)))
        gew = [max(1, len(_norm(w))) for w in worte[i:j]]
        pos, summe = links, sum(gew)
        for k, g in enumerate(gew):
            start[i + k] = pos
            pos += max(0.0, rechts - links) * g / summe
            ende[i + k] = pos
        i = j
    aus, letzter = [], t0
    for w, s, e in zip(worte, start, ende):
        s = min(max(s, letzter, t0), t1)
        e = min(max(e, s), t1)
        aus.append((s, e, w))
        letzter = s
    return aus, treffer / max(1, len(worte), len(gehoert))


def _hoere(pcm, offset):
    global _whisper
    if _whisper is None:
        from faster_whisper import WhisperModel
        _whisper = WhisperModel(os.getenv("WHISPER_MODEL", "small"), device="cpu", compute_type="int8")
    # whisper erwartet 16 kHz float; 24 kHz -> 16 kHz linear genügt für die Erkennung
    n = int(len(pcm) * 16000 / RATE)
    x = np.interp(np.arange(n) * RATE / 16000, np.arange(len(pcm)), pcm.astype(np.float32) / 32768).astype(np.float32)
    segs, _ = _whisper.transcribe(x, language="de", word_timestamps=True, vad_filter=False, condition_on_previous_text=False)
    return [(offset + w.start, offset + w.end, w.word) for s in segs for w in (s.words or [])]


def sprich_mit_worten(text, profil, wav_pfad):
    """Wie sprich(), dazu Wortzeiten zum Originaltext. Rückgabe: ([(start, ende, wort)], Dauer)."""
    zeiten = sprich(text, profil, wav_pfad)
    with wave.open(str(wav_pfad), "rb") as w:
        pcm = np.frombuffer(w.readframes(w.getnframes()), np.int16)
    worte = []
    for s, a, b in zeiten:
        teil, quote = ordne(s, _hoere(pcm[int(a * RATE):int(b * RATE)], a), a, b)
        if quote < MIN_TREFFER:
            raise StimmeFehler(f"Ton passt nicht zum Text (nur {quote:.0%} wiedererkannt): {s[:80]}")
        worte += teil
    return worte, len(pcm) / RATE


def versuche_mit_worten(text, profil, wav_pfad):
    """Für Aufrufer mit Ersatzstimme: Ergebnis oder None (dann ist die neue Stimme für diesen Lauf abgeschaltet)."""
    if not an(profil):
        return None
    try:
        return _mit_lite_ersatz(lambda: sprich_mit_worten(text, profil, wav_pfad))
    except Exception as e:  # noqa: BLE001
        ausfall(e)
        return None


def versuche_alle(auftraege):
    """Mehrere Aufnahmen für EIN Video: [(text, profil, wav_pfad)]. Alles oder nichts -> True/False."""
    if not auftraege or not all(an(p) for _, p, _ in auftraege):
        return False
    try:
        def alle():
            for text, profil, pfad in auftraege:
                sprich(text, profil, pfad)
        _mit_lite_ersatz(alle)
        return True
    except Exception as e:  # noqa: BLE001
        ausfall(e)
        return False

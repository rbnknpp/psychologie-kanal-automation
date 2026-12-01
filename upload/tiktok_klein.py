"""Kleine TikTok-Fassung eines fertigen Videos (YouTube & Website behalten die große Datei).

Grund (30.11.2026): Über das TikTok-Postfach gepostete Entwürfe waren bei Zuschauern abgeschnitten oder blieben ab einer
zufälligen Stelle ohne Ton als Standbild stehen, obwohl unsere Dateien in Ordnung waren. Stichprobe: ab 15,5 MB 13 von 13
Videos kaputt, bis 15 MB 1 von 6 (11,4 MB). Ob Handy-App oder TikTok die Ursache ist, ist nicht bewiesen.
Darum: 720x1280, Ziel ~7,5 MB, Vollbild jede Sekunde, Ton 48 kHz und so lang wie das Bild, Index vorne.
"""
import subprocess
import tempfile
from pathlib import Path

ZIEL_MB, MAX_MB, TON_KBIT = 7.5, 8.5, 96


def _dauer(path, spur):
    return float(subprocess.run(["ffprobe", "-v", "error", "-select_streams", spur, "-show_entries", "stream=duration",
                                 "-of", "csv=p=0", str(path)], capture_output=True, text=True, check=True).stdout.strip().strip(","))


def klein(path):
    """Gibt den Pfad der geprüften kleinen Fassung zurück; wirft einen Fehler, wenn sie nicht sauber ist."""
    path = Path(path)
    dauer = _dauer(path, "v:0")
    kbit = int(min(3500, max(300, ZIEL_MB * 8000 / dauer - TON_KBIT)))
    out = path.with_name(path.stem + "_tiktok.mp4")
    video = ["-map", "0:v:0", "-vf", "scale=720:1280:flags=lanczos", "-r", "30", "-fps_mode", "cfr", "-c:v", "libx264",
             "-preset", "slow", "-profile:v", "high", "-b:v", f"{kbit}k", "-g", "30", "-keyint_min", "30",
             "-sc_threshold", "0", "-flags", "+cgop", "-pix_fmt", "yuv420p"]
    with tempfile.TemporaryDirectory() as tmp:
        log = ["-passlogfile:v", str(Path(tmp) / "p")]
        kopf = ["ffmpeg", "-y", "-loglevel", "error", "-i", str(path)]
        subprocess.run([*kopf, *video, "-pass:v", "1", *log, "-an", "-f", "null", "-"], check=True)
        subprocess.run([*kopf, *video, "-pass:v", "2", *log, "-map", "0:a:0", "-af", "apad", "-c:a", "aac",
                        "-b:a", f"{TON_KBIT}k", "-ar", "48000", "-ac", "2", "-t", f"{dauer:.3f}",
                        "-movflags", "+faststart", str(out)], check=True)
    mb, vd, ad = out.stat().st_size / 1e6, _dauer(out, "v:0"), _dauer(out, "a:0")
    if mb > MAX_MB or abs(vd - dauer) > 0.2 or abs(vd - ad) > 0.2:
        raise RuntimeError(f"TikTok-Fassung nicht in Ordnung: {mb:.1f} MB, Bild {vd:.1f}s (Original {dauer:.1f}s), Ton {ad:.1f}s")
    fehler = subprocess.run(["ffmpeg", "-v", "error", "-i", str(out), "-f", "null", "-"], capture_output=True, text=True).stderr.strip()
    if fehler:
        raise RuntimeError(f"TikTok-Fassung nicht lesbar: {fehler[:200]}")
    print(f"  TikTok-Fassung: {path.stat().st_size / 1e6:.1f} -> {mb:.1f} MB, Bild {vd:.1f}s, Ton {ad:.1f}s")
    return out


if __name__ == "__main__":
    import sys
    for p in sys.argv[1:]:
        print(klein(p))

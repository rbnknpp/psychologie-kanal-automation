"""Baut ein .ass Untertitel-File aus Wort-Timestamps der TTS-Engine."""
import os

from PIL import ImageFont

import config

SIDE_MARGIN = 60  # Pixel links/rechts (Stil-Rand 40 + Kontur)
# Arial bzw. auf Linux die gleich breite Liberation Sans
_MEASURE_FONTS = ("C:/Windows/Fonts/arialbd.ttf", "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf")


def _measure_font():
    for p in _MEASURE_FONTS:
        if os.path.exists(p):
            return ImageFont.truetype(p, 100)
    return None


def _fit_size(text: str, font_size: int, width: int, font) -> int:
    """Umbrochen wird nur an Leerzeichen: passt das laengste Wort nicht in die Breite, Schrift verkleinern
    (30.11.2026: "SELBSTBERUHIGUNGSGESTE" war an beiden Raendern abgeschnitten)."""
    if font is None or not text.strip():
        return font_size
    longest = max(font.getlength(w) for w in text.split()) * font_size / 100
    room = width - 2 * SIDE_MARGIN
    return font_size if longest <= room else max(30, int(font_size * room / longest))


def _chunk_words(words: list[dict], size: int) -> list[dict]:
    chunks = []
    for i in range(0, len(words), size):
        group = words[i : i + size]
        chunks.append(
            {
                "text": " ".join(w["text"] for w in group),
                "start": group[0]["start"],
                "end": group[-1]["end"],
            }
        )
    return chunks


def _fmt_time(t: float) -> str:
    cs = int(round(t * 100))
    h, rem = divmod(cs, 360000)
    m, rem = divmod(rem, 6000)
    s, cs = divmod(rem, 100)
    return f"{h:d}:{m:02d}:{s:02d}.{cs:02d}"


_ASS_HEADER = """[Script Info]
ScriptType: v4.00+
PlayResX: {width}
PlayResY: {height}
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,{font},{fontsize},&H00FFFFFF,&H000000FF,&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,5,0,{alignment},40,40,{marginv},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""


def build_ass(
    alignment: dict,
    out_path: str,
    resolution: tuple[int, int],
    font_size: int,
    words_per_chunk: int = None,
    alignment_pos: int = 5,
    margin_v: int = 0,
) -> str:
    chunks = _chunk_words(alignment["words"], words_per_chunk or config.WORDS_PER_CAPTION_CHUNK)

    width, height = resolution
    header = _ASS_HEADER.format(
        width=width,
        height=height,
        font=config.CAPTION_FONT,
        fontsize=font_size,
        alignment=alignment_pos,
        marginv=margin_v,
    )

    lines = [header]
    font = _measure_font()
    for c in chunks:
        text = c["text"].upper().replace("\n", " ")
        size = _fit_size(text, font_size, width, font)
        if size != font_size:
            text = "{\\fs" + str(size) + "}" + text
        lines.append(
            f"Dialogue: 0,{_fmt_time(c['start'])},{_fmt_time(c['end'])},Default,,0,0,0,,{text}\n"
        )

    with open(out_path, "w", encoding="utf-8") as f:
        f.writelines(lines)

    return out_path

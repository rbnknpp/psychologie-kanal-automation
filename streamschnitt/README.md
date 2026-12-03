# Streamschnitt (YouTube @streamschnitt, Kanal-ID UCn1VOag5SkgggV08W97etRA)

Clips deutscher Streamer – komplett in der Cloud (Workflow `streamschnitt.yml`).

**Regel:** Geschnitten wird nur, wer in `streamers.json` mit Beleg der Erlaubnis steht (`erlaubnis.quelle` = URL oder
"E-Mail vom <Datum>", `erlaubnis.youtube` = true). Ohne Eintrag lädt die Engine nichts hoch.

Eintrag-Beispiel:
```json
{"key": "beispiel", "name": "Beispiel", "platform": "twitch", "channel": "beispiel", "lang": "de", "active": true,
 "erlaubnis": {"quelle": "E-Mail vom 05.12.2026 (Management)", "youtube": true, "monetarisierung": true,
               "bedingungen": "Link im Titel/Beschreibung"},
 "formats": "lustige Reaktionen, Clutch-Momente, Chat-Interaktionen"}
```

Stufen (Variable in streamschnitt.yml bzw. Eingaben): `SHORTS_PRO_TAG` (Start 3), `LANGVIDEO` (aus, bis das API-Kontingent erhöht ist).
Shorts werden in einem Lauf erzeugt und über `publishAt` auf feste Uhrzeiten verteilt (12, 15, 18, 20 Uhr …).
Kanal-Schalter: projects.id = 'yt-streamschnitt'. Zugang: Secret YOUTUBE_TOKEN_STREAMSCHNITT (erzeugt mit yt-token.yml).

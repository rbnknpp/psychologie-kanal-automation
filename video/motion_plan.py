"""Regie für den Motion-Baukasten: Claude ordnet jedem Textabschnitt eine Szene zu, danach prüft pruefe() streng.

Feste Regeln (nicht von Claude abhängig): Zahlen nur, wenn sie genau in diesem Abschnitt gesprochen werden, kurze Schilder,
keine zweimal gleiche Szenenart hintereinander, genug Abwechslung. Geht der Plan auch im zweiten Versuch nicht, gibt es None.
"""
import os
import re

import config
from video import motion_kit as K

MIN_SEK, MAX_SEK = 2.6, 11.0
NOT_MIN, NOT_MAX, NOT_FEHLER = 1.5, 16.0, 4     # äußerste Grenzen, wenn nur noch Länge oder Abwechslung nicht passt
MAX_SCHILD, MAX_PUNKT, MAX_KERN = 26, 18, 40
ZAHLWORT = {w: i for i, w in enumerate("null ein zwei drei vier fünf sechs sieben acht neun zehn elf zwölf dreizehn vierzehn fünfzehn sechzehn siebzehn achtzehn neunzehn".split())}
ZAHLWORT.update({"eins": 1, "eine": 1, "einen": 1, "einem": 1, "einer": 1, "zwanzig": 20, "dreißig": 30, "vierzig": 40, "fünfzig": 50, "sechzig": 60,
                 "siebzig": 70, "achtzig": 80, "neunzig": 90, "hundert": 100, "einhundert": 100, "zweihundert": 200, "dreihundert": 300,
                 "fünfhundert": 500, "tausend": 1000, "eintausend": 1000})

_PROMPT = """Du bist Regie für kurze deutsche Psychologie-Videos (Thema meist Körpersprache) aus animiertem Papier.
Du bekommst den gesprochenen Text in nummerierten Sätzen mit Dauer. Rufe das Tool "submit_plan" GENAU EINMAL auf.

Teile den Text in {von} bis {bis} Szenen. Jede Szene beginnt bei einem Satz ("satz") und läuft bis zur nächsten Szene, die erste bei Satz 1.
Jede Szene dauert etwa 4 bis 9 Sekunden (nie unter 3) und zeigt GENAU das, was in ihren Sätzen gesagt wird. Wer ohne Ton zuschaut, soll die Aussage erkennen.

Szenenarten ("typ") und ihre Felder:
- haltung: eine Person wechselt von pose[0] zu pose[1] und von mimik[0] zu mimik[1]. Beste Wahl für Hände, Arme, Haltung.
- gesicht: Gesicht ganz nah, wechselt von mimik[0] zu mimik[1]. Beste Wahl für Lächeln, Blick, Gefühle. symbole[0] optional.
- begegnung: zwei Personen. mimik[0] = links (bleibt gleich), mimik[1] = wie die rechte Person am Ende schaut (vorher neutral).
  aktion "keine": abstand[0] und abstand[1] NUR dann verschieden, wenn es im Satz um Abstand oder Nähe geht (dann erscheint ein Maßpfeil), sonst zweimal "normal". "handschlag", "hand_auf_schulter" (links berührt rechts), "winken" (links winkt).
- tisch: eine Person am Tisch bewegt einen Gegenstand. gegenstand = tasse, glas, teller oder handy. abstand von der Person aus gesehen:
  ["weit", "nah"] = zieht ihn zu sich, ["nah", "weit"] = schiebt ihn weg, zweimal "normal" = lässt ihn stehen. mimik wie bei haltung.
  Immer nehmen, wenn es um das Bewegen solcher Dinge geht (nie durch eine andere Geste ersetzen).
- gruppe: fünf Personen wechseln von mimik[0] zu mimik[1]. wer = "alle" (steckt an) oder "eine" (nur die vordere, die anderen schauen hin).
- vergleich: zwei Karten. art "mimik" (mimik[0] gegen mimik[1], gleich = true: dieselbe Person) oder "symbol" (symbole[0] gegen symbole[1]).
  punkte = genau 2 Beschriftungen. richtig = "links"/"rechts" nur bei einem echten Richtig/Falsch oder Mythos/Fakt, sonst "keins".
- zahl: große Zahl zählt hoch. NUR wenn genau diese Zahl in dieser Szene gesprochen wird. zahl + einheit (z. B. "Sekunden", "Prozent", "Zentimeter").
- uhr: Stoppuhr läuft. Für kurze Zeiträume und Tempo. Höchstens zweimal.
- skala: Anzeige mit Zeiger. wert = [Start, Ende] von 0 (links) bis 100 (rechts), punkte = [Wort links, Wort rechts]. Für mehr/weniger, nie für genaue Werte.
- liste: 2 oder 3 punkte mit passenden symbole, erscheinen nacheinander. Nur wenn der Text wirklich mehrere Dinge aufzählt.
- kopf: Kopf im Profil, Symbole fliegen hinein, das LETZTE Symbol bleibt hängen. Für Gehirn, Denken, Erinnern, unbewusstes Bewerten.
- herz: schlagendes Herz mit Pulslinie, tempo "schneller", "langsamer" oder "ruhig". Für Aufregung, Stress, Nähe, Beruhigung.
- kernaussage: großes Symbol und text mit 2 bis 5 Wörtern. Höchstens zweimal, gut für den Schluss.

"text" ist ein kurzes Schild (2 bis 4 Wörter, höchstens {schild} Zeichen, Einträge in punkte höchstens {punkt}). Es ergänzt die Aussage und wiederholt nicht
den Untertitel, der ohnehin jedes Wort zeigt. Bei etwa der Hälfte der Szenen leer lassen, bei kernaussage immer füllen. Immer ä, ö, ü und ß schreiben, nie ae, oe oder ue (richtig: „verrät“, „gefühlt“, „Nähe“). Du-Form, kein Punkt am Ende.
Bei kernaussage sind bis zu {kern} Zeichen erlaubt.
Keine Ziffern und Zahlwörter auf Schildern, außer sie werden in dieser Szene gesprochen. Keine Aussage, die nicht im Text steht.

Wichtig:
- Mindestens die Hälfte der Szenen zeigt Menschen (haltung, gesicht, begegnung, gruppe, tisch oder vergleich mit mimik). Szene 1 ist das stärkste Motiv,
  passt genau zum ersten Satz und zeigt möglichst einen Menschen.
- Nie zweimal dieselbe Szenenart hintereinander, keine Art öfter als dreimal, mindestens 5 verschiedene Arten.
- Körpersprache muss fachlich zum Satz passen: Wird von versteckten Händen gesprochen, sind sie versteckt. Gibt es keine genau passende Pose,
  nimm lieber gesicht, kopf oder kernaussage als eine falsche Geste. Mimik passt zum Gefühl im Satz.
  falsches_laecheln NUR, wenn in dieser Szene von Lächeln, Lachen oder Grinsen die Rede ist. Geht es um ein anderes gespieltes Gefühl, zeige genau
  dieses Gefühl (z. B. vergleich mit ueberrascht gegen gespielt_ueberrascht) oder nimm eine Szene ohne Mimik.
- person und person2 sind Nummern von 0 bis 7 und in einer Szene verschieden. Geht es weiter um dieselbe Person, bleibt die Nummer gleich, sonst wechseln:
  0 Frau rote lange Haare, 1 Mann schwarze Haare, 2 Frau mit Dutt und dunkler Haut, 3 blonder Mann, 4 Frau braune lange Haare,
  5 Person mit Locken und dunkler Haut, 6 Frau mit braunem Dutt, 7 Mann braune Haare."""


def _enum(werte, n=None):
    e = {"type": "string", "enum": list(werte)}
    return e if n is None else {"type": "array", "items": e, "minItems": n[0], "maxItems": n[1]}


_TOOL = {
    "name": "submit_plan",
    "description": "Reicht den Szenenplan ein.",
    "input_schema": {"type": "object", "required": ["szenen"], "properties": {"szenen": {"type": "array", "items": {
        "type": "object", "required": ["satz", "typ", "text"], "properties": {
            "satz": {"type": "integer"}, "typ": _enum(K.SZENEN), "text": {"type": "string"},
            "person": {"type": "integer"}, "person2": {"type": "integer"},
            "mimik": _enum(K.MIMIK, (2, 2)), "pose": _enum(K.POSEN, (2, 2)), "abstand": _enum(K.ABSTAND, (2, 2)),
            "aktion": _enum(("keine", "handschlag", "hand_auf_schulter", "winken")), "wer": _enum(("alle", "eine")),
            "symbole": _enum(K.SYMBOLE, (0, 4)), "punkte": {"type": "array", "items": {"type": "string"}},
            "richtig": _enum(("links", "rechts", "keins")), "art": _enum(("mimik", "symbol")), "gleich": {"type": "boolean"},
            "zahl": {"type": "number"}, "einheit": {"type": "string"},
            "wert": {"type": "array", "items": {"type": "number"}}, "tempo": _enum(("schneller", "langsamer", "ruhig")), "gegenstand": _enum(K.GEGENSTAENDE),
        }}}}},
}


def saetze(worte):
    """[(start, text)] aus [(start, ende, wort)]. Sehr kurze Sätze hängen am nächsten."""
    out, cur = [], []
    for w in worte:
        cur.append(w)
        if w[2].rstrip("\"“”»«)")[-1:] in (".", "!", "?", "…") and not re.fullmatch(r"\d+\.", w[2]) and len(cur) >= 3:
            out.append((cur[0][0], " ".join(x[2] for x in cur)))
            cur = []
    if cur:
        out.append((cur[0][0], " ".join(x[2] for x in cur)))
    return out


def zahlen(text):
    """Alle Zahlen im Text, als Ziffern oder einfache Zahlwörter."""
    werte = {float(z.replace(".", "").replace(",", ".")) for z in re.findall(r"\d{1,3}(?:\.\d{3})+(?:,\d+)?|\d+(?:,\d+)?", text)}
    return werte | {float(ZAHLWORT[w]) for w in re.findall(r"[a-zäöüß]+", text.lower()) if w in ZAHLWORT}


_ARTIKEL = {"ein", "eine", "einen", "einem", "einer"}


def _erlaubt(schild, gesprochen):
    """Steht auf dem Schild eine Zahl, muss sie gesprochen werden. „ein/eine“ gilt auf Schildern als Artikel."""
    ohne = " ".join(w for w in schild.split() if w.lower() not in _ARTIKEL)
    return zahlen(ohne) <= zahlen(gesprochen)


def _kurz(text, n):
    text = re.sub(r"\s+", " ", str(text or "")).strip().rstrip(".")
    return text if len(text) <= n and re.fullmatch(r"[\wäöüÄÖÜß ,!?%€&:'’„“\-–]*", text) else ""


# echte Wörter mit ae/oe/ue, die kein verschriebener Umlaut sind
_KEIN_UMLAUT = re.compile(r"[aeäqu]ue|uell|poet|poes|koex|israel|michael|statue|duett|aero|zuer|zuein", re.I)


def umlaute(text, gesprochen):
    """„verraet“ -> „verrät“, wenn das Wort so gesprochen wird. Sonst None (Schreibweise unklar)."""
    bekannt, out = {w.lower() for w in re.findall(r"[\wäöüß]+", gesprochen)}, []
    for w in re.split(r"([^\wäöüÄÖÜß]+)", text):
        if re.search(r"ae|oe|ue", w, re.I) and w.lower() not in bekannt and not _KEIN_UMLAUT.search(w):
            neu = w
            for a, b in (("ae", "ä"), ("oe", "ö"), ("ue", "ü"), ("Ae", "Ä"), ("Oe", "Ö"), ("Ue", "Ü")):
                neu = neu.replace(a, b)
            if neu.lower() not in bekannt:
                return None
            w = neu
        out.append(w)
    return "".join(out)


def _paar(wert, erlaubt, ersatz):
    w = [x for x in (wert if isinstance(wert, list) else []) if x in erlaubt]
    return (w * 2)[:2] if w else list(ersatz)


def _szene(roh, gesprochen, nr, fehler):
    """Eine Szene mit sicheren Werten. Unbelegte Zahlen und fehlende Pflichtangaben landen in fehler."""
    typ = roh.get("typ")
    if typ not in K.SZENEN:
        fehler.append(f"Szene {nr + 1}: unbekannte Art {typ}")
        return None

    def ganz(name, ersatz):
        v = roh.get(name)
        return int(v) % len(K.PERSONEN) if isinstance(v, (int, float)) and not isinstance(v, bool) else ersatz

    def aus(name, erlaubt):
        return roh[name] if roh.get(name) in erlaubt else erlaubt[0]

    p = {"typ": typ, "nr": nr, "person": ganz("person", nr % 8)}
    p["person2"] = ganz("person2", (p["person"] + 3) % 8)
    if p["person2"] == p["person"]:
        p["person2"] = (p["person"] + 3) % 8
    p["mimik"] = _paar(roh.get("mimik"), K.MIMIK, ("neutral", "freundlich"))
    p["pose"] = _paar(roh.get("pose"), K.POSEN, ("ruhig", "ruhig"))
    p["abstand"] = _paar(roh.get("abstand"), K.ABSTAND, ("normal", "normal"))
    p["aktion"] = aus("aktion", ("keine", "handschlag", "hand_auf_schulter", "winken"))
    p["wer"], p["art"] = aus("wer", ("alle", "eine")), aus("art", ("symbol", "mimik"))
    p["richtig"], p["tempo"] = aus("richtig", ("keins", "links", "rechts")), aus("tempo", ("ruhig", "schneller", "langsamer"))
    p["gleich"] = roh.get("gleich") is not False
    p["symbole"] = [x for x in (roh.get("symbole") or []) if x in K.SYMBOLE][:4] if isinstance(roh.get("symbole"), list) else []
    w = [min(100.0, max(0.0, float(x))) for x in (roh.get("wert") or []) if isinstance(x, (int, float))] if isinstance(roh.get("wert"), list) else []
    p["wert"] = w[:2] if len(w) >= 2 else [20.0, 80.0]
    p["punkte"] = [x for x in (_kurz(x, MAX_PUNKT) for x in (roh.get("punkte") if isinstance(roh.get("punkte"), list) else [])) if x][:3]
    p["text"] = _kurz(roh.get("text"), MAX_KERN if typ == "kernaussage" else MAX_SCHILD)
    p["gegenstand"] = aus("gegenstand", K.GEGENSTAENDE)
    p["einheit"], p["zahl"] = _kurz(roh.get("einheit"), 12), 0.0
    ort = f"Szene {nr + 1} ({typ})"
    for feld in ("text", "einheit"):                             # Schild mit unklarer Schreibweise fällt weg, Pflichttexte werden neu angefordert
        richtig = umlaute(p[feld], gesprochen)
        if richtig is None and (feld == "einheit" or typ == "kernaussage"):
            fehler.append(f"{ort}: „{p[feld]}“ bitte mit ä, ö, ü schreiben")
        p[feld] = richtig or ""
    for i, x in enumerate(p["punkte"]):
        richtig = umlaute(x, gesprochen)
        if richtig is None:
            fehler.append(f"{ort}: „{x}“ bitte mit ä, ö, ü schreiben")
        p["punkte"][i] = richtig or x
    if typ == "tisch":
        worte = {"tasse": r"tasse|kaffee|\btee\b|becher", "glas": r"glas|gläs|getränk", "teller": r"teller|essen", "handy": r"handy|smartphone|telefon"}
        genannt = [g for g in K.GEGENSTAENDE if re.search(worte[g], gesprochen, re.I)]
        if genannt and p["gegenstand"] not in genannt:
            p["gegenstand"] = genannt[0]
        if not genannt and not re.search(r"gegenst|\bding|sachen|objekt", gesprochen, re.I):
            fehler.append(f"{ort}: hier wird kein Gegenstand genannt")
    for feld in ("text", "einheit"):                             # ein unbelegtes Schild fällt weg, die Szene bleibt
        if not _erlaubt(p[feld], gesprochen):
            p[feld] = ""
    if typ == "zahl":
        z = roh.get("zahl")
        if not isinstance(z, (int, float)) or isinstance(z, bool) or float(z) not in zahlen(gesprochen) or not 0 < z < 1e7:
            fehler.append(f"{ort}: die Zahl {z} wird in dieser Szene nicht gesprochen")
        else:
            p["zahl"] = float(z)
    if any(not _erlaubt(x, gesprochen) for x in p["punkte"]):
        fehler.append(f"{ort}: in punkte steht eine Zahl, die nicht gesprochen wird")
    zeigt = p["mimik"][1:] if typ == "begegnung" and p["mimik"][0] != "falsches_laecheln" else p["mimik"]
    if mensch(p) and "falsches_laecheln" in zeigt and not re.search(r"l[äa]ch|grins|strahl", gesprochen, re.I):
        fehler.append(f"{ort}: falsches_laecheln passt nicht, hier ist nicht von Lächeln die Rede")
    if typ == "begegnung" and p["abstand"][0] != p["abstand"][1] and not re.search(
            r"abstand|\bn[äa]h|näher|distanz|entfern|zurück|meter|rück|weich|platz|raum|\bweit\b|dicht|herantr|heran", gesprochen, re.I):
        p["abstand"] = ["normal", "normal"]                      # kein Maßpfeil, wenn es nicht um Abstand geht
    if typ in ("vergleich", "skala", "liste") and len(p["punkte"]) < 2:
        fehler.append(f"{ort}: braucht 2 Einträge in punkte, je höchstens {MAX_PUNKT} Zeichen")
    if typ in ("vergleich", "skala"):
        p["punkte"] = p["punkte"][:2]
    if typ == "vergleich" and p["art"] == "symbol" and len(set(p["symbole"][:2])) < 2:
        fehler.append(f"{ort}: braucht zwei verschiedene symbole")
    if typ == "vergleich" and p["art"] == "mimik" and p["mimik"][0] == p["mimik"][1]:
        fehler.append(f"{ort}: braucht zwei verschiedene mimik")
    if typ == "liste" and len(p["symbole"]) < len(p["punkte"]):
        fehler.append(f"{ort}: braucht zu jedem Punkt ein Symbol")
    if typ == "kopf" and not p["symbole"]:
        fehler.append(f"{ort}: braucht mindestens ein Symbol")
    if typ == "kernaussage":
        p["symbole"] = p["symbole"] or ["idee"]
        if not p["text"]:
            fehler.append(f"{ort}: braucht text mit höchstens {MAX_KERN} Zeichen, nur Buchstaben und einfache Satzzeichen, ohne unbelegte Zahl")
    return p


MENSCHEN = {"haltung", "gesicht", "begegnung", "gruppe", "tisch"}


def mensch(p):
    return p["typ"] in MENSCHEN or (p["typ"] == "vergleich" and p["art"] == "mimik")


def glaette(roh, satz, dauer):
    """Behebt reine Zeitfehler ohne neue Anfrage: Zu kurze Szenen gehen in der vorigen oder nächsten auf (die kürzere Lösung gewinnt),
    zwei gleiche Arten hintereinander werden eine Szene. Nie länger als MAX_SEK, nie weniger als 4 Szenen."""
    roh = [dict(x) for x in roh]

    def start(i):
        return dauer if i >= len(roh) else 0.0 if i == 0 else satz[roh[i]["satz"] - 1][0]
    i = 0
    while i < len(roh) and len(roh) > 4:
        wege = []
        if start(i + 1) - start(i) < MIN_SEK + .15:
            if i > 0:
                wege.append((start(i + 1) - start(i - 1), "zurück"))
            if i + 1 < len(roh):                                 # die erste Szene (Einstieg) bleibt, sie schluckt die zweite
                wege.append((start(i + 2) - start(i), "vor" if i else "erste"))
        elif i > 0 and roh[i].get("typ") == roh[i - 1].get("typ"):
            wege.append((start(i + 1) - start(i - 1), "zurück"))
        wege = sorted(w for w in wege if w[0] <= MAX_SEK)
        if not wege:
            i += 1
            continue
        if wege[0][1] == "zurück":
            roh.pop(i)
        elif wege[0][1] == "erste":
            roh.pop(1)
        else:
            roh[i + 1]["satz"] = roh[i]["satz"]
            roh.pop(i)
        i = max(0, i - 1)
    return roh


def pruefe(roh, satz, dauer):
    """Gibt (Szenen mit Startzeit, harte Fehler, weiche Fehler) zurück. Harte Fehler (Inhalt, Aufbau) sind nie erlaubt,
    weiche betreffen nur Länge und Abwechslung."""
    fehler = []
    roh = [s for s in roh if isinstance(s, dict) and isinstance(s.get("satz"), int)] if isinstance(roh, list) else []
    nummern = [s["satz"] for s in roh]
    if not roh or nummern[0] != 1 or nummern != sorted(set(nummern)) or nummern[-1] > len(satz):
        return [], ["Die Szenen müssen bei Satz 1 beginnen, aufsteigend sein und dürfen keinen Satz doppelt nennen"], []
    roh = glaette(roh, satz, dauer)
    nummern = [s["satz"] for s in roh]
    szenen = []
    for i, s in enumerate(roh):
        bis = nummern[i + 1] - 1 if i + 1 < len(roh) else len(satz)
        p = _szene(s, " ".join(x[1] for x in satz[s["satz"] - 1:bis]), i, fehler)
        if p:
            p["start"] = 0.0 if i == 0 else max(0.0, satz[s["satz"] - 1][0] - .12)
            szenen.append(p)
    if fehler:
        return szenen, fehler, []
    weich = []
    for i, (p, q) in enumerate(zip(szenen, szenen[1:] + [{"start": dauer}])):
        laenge = q["start"] - p["start"]
        teilbar = p["start"] + .2 < max(x[0] for x in satz if x[0] < q["start"] + .05)       # ein einzelner langer Satz ist erlaubt
        if laenge < NOT_MIN or (laenge > NOT_MAX and teilbar):
            fehler.append(f"Szene {i + 1} dauert {laenge:.1f} s, erlaubt sind höchstens {MAX_SEK:.0f} s und mindestens {MIN_SEK} s")
        if laenge < MIN_SEK:
            weich.append(f"Szene {i + 1} dauert nur {laenge:.1f} s")
        elif laenge > MAX_SEK and teilbar:
            weich.append(f"Szene {i + 1} dauert {laenge:.1f} s, bitte teilen")
        if i + 1 < len(szenen) and p["typ"] == q["typ"]:
            weich.append(f"Szene {i + 1} und {i + 2} haben dieselbe Art ({p['typ']})")
    arten = [p["typ"] for p in szenen]
    for a in sorted(set(arten)):
        if arten.count(a) > (2 if a in ("kernaussage", "uhr") else 3):
            weich.append(f"Die Art {a} kommt zu oft vor ({arten.count(a)}-mal)")
    if len(set(arten)) < min(4, len(arten)):
        fehler.append("Viel zu wenig verschiedene Szenenarten")
    if len(set(arten)) < min(5, len(arten)):
        weich.append("Zu wenig verschiedene Szenenarten")
    if ohne_menschen():
        if any(map(mensch, szenen)):
            fehler.append("Es sind KEINE Menschen erlaubt (haltung, gesicht, begegnung, gruppe, tisch, vergleich mit mimik): ersetze diese Szenen durch Grafiken")
    elif sum(map(mensch, szenen)) * 2 < len(szenen):
        weich.append("Weniger als die Hälfte der Szenen zeigt Menschen")
    return szenen, fehler, weich


def _system(von, bis):
    t = _PROMPT.format(von=von, bis=bis, schild=MAX_SCHILD, punkt=MAX_PUNKT, kern=MAX_KERN)
    if ohne_menschen():
        a = t.index("- Mindestens die Hälfte der Szenen zeigt Menschen")
        b = t.index("- Nie zweimal dieselbe Szenenart")
        t = t[:a] + OHNE_MENSCHEN_REGEL + "\n" + t[b:]
    return t


OHNE_MENSCHEN_REGEL = """- KEINE Menschen (Robin 21.12.2026): haltung, gesicht, begegnung, gruppe, tisch und vergleich mit art "mimik" sind VERBOTEN.
  Arbeite nur mit Grafiken: vergleich (art "symbol"), zahl, uhr, skala, liste, kopf, herz, kernaussage. Szene 1 ist das stärkste Motiv und passt genau zum ersten Satz."""


def ohne_menschen():
    return bool(os.getenv("MOTION_OHNE_MENSCHEN"))


def _frage(client, satz, dauer, hinweis):
    ende = [s[0] for s in satz[1:]] + [dauer]
    text = "\n".join(f"{i}. ({e - s:.1f} s) {t}" for i, ((s, t), e) in enumerate(zip(satz, ende), 1))
    von = max(4, round(dauer / 8.5))
    r = client.messages.create(
        model=config.ANTHROPIC_MODEL, max_tokens=6000,
        system=_system(von, max(von + 1, round(dauer / 5.5))),
        tools=[_TOOL], tool_choice={"type": "tool", "name": "submit_plan"},
        messages=[{"role": "user", "content": f"Der Text ({dauer:.0f} Sekunden):\n{text}{hinweis}"}])
    print(f"  Regie: {r.usage.input_tokens} Token hinein, {r.usage.output_tokens} heraus")
    if r.stop_reason == "max_tokens":
        return None
    return next((b.input.get("szenen") for b in r.content if b.type == "tool_use"), None)


def plane(worte, dauer, client=None, versuche=4):
    """Fertig geprüfter Szenenplan oder None."""
    satz = saetze(worte)
    if len(satz) < 4:
        print(f"  Regie: nur {len(satz)} Sätze erkannt")
        return None
    if client is None:
        import anthropic
        client = anthropic.Anthropic(api_key=config.ANTHROPIC_API_KEY)
    hinweis, beste = "", None
    for n in range(1, versuche + 1):
        try:
            roh = _frage(client, satz, dauer, hinweis)
        except Exception as e:  # noqa: BLE001
            print(f"  Regie Versuch {n}: {type(e).__name__}")
            continue
        szenen, fehler, weich = pruefe(roh, satz, dauer)
        if fehler or weich:
            print(f"  Regie Versuch {n}:", "; ".join(fehler + weich)[:500])
        if not fehler and len(weich) <= NOT_FEHLER and (beste is None or len(weich) < len(beste[1])):
            beste = (szenen, weich)
        if beste and (not beste[1] or n >= 2):                   # nach zwei Versuchen reicht ein inhaltlich richtiger Plan
            break
        hinweis = (f"\n\nDein voriger Plan:\n{roh}\n\nDaran war falsch. Ändere nur diese Stellen, lass alle anderen Szenen unverändert und reiche "
                   "den ganzen Plan neu ein (bitte beheben):\n- " + "\n- ".join(fehler + weich))
    if not beste:
        return None
    print("  Regie:", ", ".join(f"{p['start']:.0f}s {p['typ']}" for p in beste[0]), f"({len(beste[1])} kleine Abweichungen)")
    return beste[0]

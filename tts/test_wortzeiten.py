"""Prüft die echten Wortzeiten an den Hörproben B (Psychologie) und F (Was wäre wenn). Keine Google-Anfrage, kein Upload.
Aufruf: python -m tts.test_wortzeiten (Workflow stimme-test.yml)"""
import time

import numpy as np
import requests

from tts import stimme as S

BASIS = "https://kfiiaqjzzwwacthzrcut.supabase.co/storage/v1/object/public/social/stimmen/probe/"
PROBEN = {
    "psy-algieba": "Kennst du das? Du liegst nachts im Bett, und plötzlich fällt dir diese eine peinliche Situation wieder ein. Sie ist zehn Jahre her. Trotzdem schlägt dein Herz schneller, als wäre sie gerade erst passiert. Dein Gehirn merkt sich unangenehme Momente besonders gut. Die gute Nachricht: Die meisten anderen haben sie längst vergessen.",
    "www-sadaltager": "Leo liegt im Garten und beobachtet eine Ameise, die einen Krümel schleppt, der viel größer ist als sie selbst. Er denkt: Wie fühlt sich wohl die Welt an, wenn man selbst nur fünf Millimeter groß ist? Und genau das spielen wir heute durch, Schritt für Schritt, mit echten Fakten aus der Wissenschaft.",
}

for name, text in PROBEN.items():
    r = requests.get(BASIS + name + ".wav", timeout=60)
    r.raise_for_status()
    pcm = S._pcm(r.content)
    dauer = len(pcm) / S.RATE
    t = time.time()
    gehoert = S._hoere(pcm, 0.0)
    worte, quote = S.ordne(text, gehoert, 0.0, dauer)
    print(f"\n{name}: {dauer:.1f}s Ton, {len(worte)} Wörter, Treffer {quote:.0%}, Rechenzeit {time.time() - t:.0f}s")
    print("  ".join(f"{s:.2f} {w}" for s, _, w in worte))
    assert quote >= 0.9, "zu wenig wiedererkannt"
    assert len(worte) == len(text.split())
    assert worte[0][0] < 1.0 and dauer - worte[-1][1] < 1.5, "Anfang oder Ende passt nicht"
    # Laut-Test: Wortanfänge müssen dort liegen, wo wirklich gesprochen wird
    huelle = np.abs(pcm.astype(np.float32)).reshape(-1)[: len(pcm) // 240 * 240].reshape(-1, 240).mean(axis=1)   # 10-ms-Schritte
    laut = np.percentile(huelle, 90) * 0.06
    stumm = [w for s, e, w in worte if huelle[int(s * 100): max(int(s * 100) + 12, int(e * 100))].max(initial=0) < laut]
    print("Wörter in Stille:", stumm or "keine")
    assert not stumm
    # Gegenprobe: falscher Text muss auffallen
    falsch = S.ordne(PROBEN["www-sadaltager" if name == "psy-algieba" else "psy-algieba"], gehoert, 0.0, dauer)[1]
    print(f"Falscher Text: nur {falsch:.0%} Treffer")
    assert falsch < S.MIN_TREFFER
print("\nALLES OK")

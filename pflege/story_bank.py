"""Inhalte für die tägliche Instagram-Story von „Pflege mit Plan“ (Robin 13.12.2026).

Wochenplan (19:00 Berlin):
  Mo  geld     – Frist oder Geld-Tipp
  Di  quiz     – Azubi-Quiz: Frage mit A/B/C, Antwort in der nächsten Story
  Mi  mythos   – Mythos oder Fakt / häufige Frage von Angehörigen
  Do  tool     – Rechner, Ratgeber oder Pflegebox (Pflegebox als Anzeige)
  Fr  vorlage  – Vorlage der Woche (pflege-mit-plan.com/vorlagen)
  Sa  quiz     – Azubi-Quiz
  So  rueckblick – Themen der Woche aus pflege/dialog_state.json

Beträge NUR wie auf pflege-mit-plan.com (src/lib/leistungen.ts, Stand 2026). Ändern sie sich, hier mit anpassen.
Jede Liste rotiert nach Kalenderwoche – keine Zustandsdatei nötig.
"""

STAND = "Stand 2026"

GELD = [
    {"titel": "Entlastungsbetrag: 131 € im Monat", "zahl": "131 €", "unter": "pro Monat, schon ab Pflegegrad 1",
     "punkte": ["Für Haushaltshilfe, Betreuung oder Tagespflege", "Wird gegen Rechnung erstattet",
                "Nicht genutzt? Verfällt erst am 30. Juni des Folgejahres"]},
    {"titel": "Pflegebox: bis 42 € im Monat", "zahl": "42 €", "unter": "pro Monat, schon ab Pflegegrad 1",
     "punkte": ["Handschuhe, Desinfektion, Bettschutz", "Die Pflegekasse zahlt", "Einmal beantragen, jeden Monat geliefert"]},
    {"titel": "Urlaub von der Pflege: 3.539 € pro Jahr", "zahl": "3.539 €", "unter": "pro Jahr, ab Pflegegrad 2",
     "punkte": ["Für Verhinderungs- und Kurzzeitpflege", "Wenn die Pflegeperson Urlaub macht oder krank ist",
                "Bei der Pflegekasse beantragen – am besten vorher"]},
    {"titel": "Umbau der Wohnung: bis 4.180 €", "zahl": "4.180 €", "unter": "je Maßnahme, z. B. Bad oder Treppenlift",
     "punkte": ["Gilt schon ab Pflegegrad 1", "WICHTIG: vor dem Auftrag beantragen", "Ändert sich die Lage, gibt es erneut Geld"]},
    {"titel": "Steuern sparen als pflegende Angehörige", "zahl": "bis 1.800 €", "unter": "Pflege-Pauschbetrag pro Jahr",
     "punkte": ["Pflegegrad 2: 600 €", "Pflegegrad 3: 1.100 €", "Pflegegrad 4 und 5: 1.800 €"]},
    {"titel": "Antrag sofort stellen!", "zahl": "Monat 1", "unter": "Geld gibt es ab dem Monat des Antrags",
     "punkte": ["Formlos reicht – Anruf oder kurzer Brief", "Nicht rückwirkend vor dem Antrag",
                "Musterbrief: pflege-mit-plan.com/vorlagen"]},
    {"titel": "Hausnotruf: Zuschuss von der Pflegekasse", "zahl": "25,50 €", "unter": "pro Monat, ab Pflegegrad 1",
     "punkte": ["Knopf am Handgelenk oder als Kette", "Hilfe kommt auf Knopfdruck", "Bei der Pflegekasse beantragen"]},
    {"titel": "Plötzlich Pflegefall in der Familie?", "zahl": "10 Tage", "unter": "Arbeit fernbleiben, pro Jahr",
     "punkte": ["Kurzzeitige Arbeitsverhinderung", "Pflegeunterstützungsgeld als Lohnersatz", "Arbeitgeber sofort informieren"]},
]

# Azubi-Quiz: Frage, drei Antworten, Index der richtigen, kurze Erklärung
QUIZ = [
    ("Wie hoch ist der normale Ruhepuls bei Erwachsenen?", ["40–50 pro Minute", "60–100 pro Minute", "110–140 pro Minute"], 1,
     "60–100 Schläge pro Minute gelten als normal. Darunter: Bradykardie, darüber: Tachykardie."),
    ("Wie lange dauert die hygienische Händedesinfektion mindestens?", ["5 Sekunden", "30 Sekunden", "2 Minuten"], 1,
     "Mindestens 30 Sekunden – die Hände müssen die ganze Zeit feucht sein."),
    ("Wofür nutzt man die Braden-Skala?", ["Sturzrisiko", "Dekubitusrisiko", "Schmerzstärke"], 1,
     "Die Braden-Skala schätzt das Risiko für einen Dekubitus ein."),
    ("Wie hoch ist die normale Atemfrequenz Erwachsener in Ruhe?", ["12–20 pro Minute", "25–35 pro Minute", "5–10 pro Minute"], 0,
     "12–20 Atemzüge pro Minute sind normal. Mehr: Tachypnoe, weniger: Bradypnoe."),
    ("Welcher Schnelltest hilft bei Verdacht auf Schlaganfall?", ["FAST", "Barthel", "Braden"], 0,
     "FAST: Face (Gesicht), Arms (Arme), Speech (Sprache), Time (sofort 112)."),
    ("Welche Lagerung hilft bei Atemnot?", ["Flachlagerung", "Oberkörper hoch", "Kopf tief"], 1,
     "Oberkörperhochlagerung erleichtert die Atmung, oft mit aufgestützten Armen."),
    ("Wie viele Momente der Händedesinfektion nennt die WHO?", ["3", "5", "7"], 1,
     "5 Momente: vor Kontakt, vor aseptischen Tätigkeiten, nach Kontakt mit Körperflüssigkeiten, nach Kontakt, nach Kontakt mit der Umgebung."),
    ("Was misst der Barthel-Index?", ["Alltagsfähigkeiten", "Blutdruck", "Schmerzen"], 0,
     "Der Barthel-Index bewertet, wie selbstständig jemand im Alltag ist, z. B. Essen, Waschen, Gehen."),
    ("Ab welchem Blutzucker spricht man meist von Unterzuckerung?", ["unter 70 mg/dl", "unter 140 mg/dl", "unter 200 mg/dl"], 0,
     "Unter etwa 70 mg/dl (3,9 mmol/l). Zeichen: Zittern, Schwitzen, Unruhe, Verwirrtheit."),
    ("Welches Zeichen spricht für Flüssigkeitsmangel (Exsikkose)?", ["Stehende Hautfalte", "Gewichtszunahme", "Ödeme an den Beinen"], 0,
     "Eine stehende Hautfalte, trockene Schleimhäute und dunkler Urin sprechen für Exsikkose."),
    ("Was beugt Kontrakturen vor?", ["Viel Bettruhe", "Bewegungsübungen", "Gelenke ruhigstellen"], 1,
     "Regelmäßige aktive oder passive Bewegungsübungen halten die Gelenke beweglich."),
    ("Wie viele Module hat die Begutachtung für den Pflegegrad?", ["4", "6", "8"], 1,
     "6 Module, z. B. Mobilität, Kognition, Selbstversorgung. Nicht alle zählen gleich stark."),
    ("Ab welcher Körpertemperatur spricht man von Fieber?", ["ab 37,0 °C", "ab 38,1 °C", "ab 39,5 °C"], 1,
     "Ab 38,1 °C spricht man von Fieber, 37,6–38,0 °C gelten als erhöht (subfebril)."),
    ("Was gehört zur Thromboseprophylaxe?", ["Lange Bettruhe", "Bewegung und Mobilisation", "Wenig trinken"], 1,
     "Bewegung, genug Flüssigkeit und – nach ärztlicher Anordnung – Kompression oder Medikamente."),
    ("Welche Skala schätzt Schmerzen bei Menschen mit Demenz ein?", ["BESD", "Braden", "Barthel"], 0,
     "BESD beobachtet Atmung, Laute, Gesicht, Körpersprache und Trost – wenn jemand Schmerzen nicht sagen kann."),
    ("Was gehört zur Pneumonieprophylaxe?", ["Flach liegen lassen", "Atemübungen und Mobilisation", "Mundpflege weglassen"], 1,
     "Atemübungen, Mobilisation, Oberkörperhochlage und gute Mundpflege senken das Risiko."),
]

# Mythos oder Fakt / häufige Fragen von Angehörigen
MYTHOS = [
    ("„Einen Pflegegrad bekommen nur Senioren.“", False, "Falsch. Ein Pflegegrad hängt vom Hilfebedarf ab, nicht vom Alter – auch Kinder können einen bekommen."),
    ("„Wer noch laufen kann, bekommt bei Demenz keinen Pflegegrad.“", False, "Falsch. Bei der Begutachtung zählen auch Gedächtnis, Orientierung und Verhalten."),
    ("„Beim Gutachter sollte man sich von der besten Seite zeigen.“", False, "Falsch. Zeigen Sie den echten Alltag – auch schlechte Tage. Sonst fällt der Pflegegrad zu niedrig aus."),
    ("„Ein Widerspruch gegen den Bescheid kostet Geld.“", False, "Falsch. Der Widerspruch bei der Pflegekasse ist kostenlos. Frist: meist 1 Monat."),
    ("„Die Pflegebox gibt es erst ab Pflegegrad 2.“", False, "Falsch. Pflegehilfsmittel zum Verbrauch gibt es schon ab Pflegegrad 1 – bis 42 € im Monat."),
    ("„Pflegegeld und Pflegedienst gleichzeitig geht nicht.“", False, "Falsch. Mit der Kombinationsleistung lassen sich beide anteilig nutzen."),
    ("„Den Zuschuss für den Wohnungsumbau gibt es nur einmal.“", False, "Falsch. Ändert sich die Pflegesituation, kann es erneut bis 4.180 € je Maßnahme geben."),
    ("„Die Pflegekasse muss in der Regel innerhalb von 25 Arbeitstagen entscheiden.“", True, "Richtig. Dauert es länger ohne Grund, kann eine Zusatzzahlung fällig werden."),
    ("„Den Entlastungsbetrag bekommt man bar ausgezahlt.“", False, "Falsch. Er wird erstattet, wenn Sie Rechnungen anerkannter Angebote einreichen."),
    ("„Beratung im Pflegestützpunkt kostet nichts.“", True, "Richtig. Pflegestützpunkte beraten kostenlos und neutral – auch zu Hause."),
]

TOOL = [
    {"titel": "Welcher Pflegegrad ist möglich?", "text": "Unser kostenloser Pflegegrad-Rechner zeigt es in wenigen Minuten.",
     "link": "pflege-mit-plan.com/pflegegrad-rechner", "anzeige": False},
    {"titel": "Pflegebox kostenlos beantragen", "text": "Bis 42 € im Monat für Handschuhe, Desinfektion & Co. – die Pflegekasse zahlt.",
     "link": "pflege-mit-plan.com/pflegebox-beantragen", "anzeige": True},
    {"titel": "Hausnotruf: 25,50 € Zuschuss", "text": "So beantragen Sie den Hausnotruf bei der Pflegekasse.",
     "link": "pflege-mit-plan.com/hausnotruf-zuschuss", "anzeige": False},
    {"titel": "Welche Hilfsmittel zahlt die Kasse?", "text": "Die Liste der Pflegehilfsmittel – von Pflegebett bis Rollator.",
     "link": "pflege-mit-plan.com/pflegehilfsmittel-liste", "anzeige": False},
]

VORLAGE = [
    ("Widerspruch Pflegegrad (Kurzform)", "Sofort Widerspruch einlegen und die Begründung später nachreichen."),
    ("Antrag auf Pflegegrad", "Formloser Antrag – sichert das Datum, ab dem es Geld gibt."),
    ("Pflegetagebuch für 14 Tage", "Hilfebedarf aufschreiben – der beste Beleg für die Begutachtung."),
    ("Checkliste Begutachtung", "Was vor, während und nach dem Besuch des Medizinischen Dienstes wichtig ist."),
    ("Antrag Verhinderungspflege", "Ersatzpflege beantragen, wenn Sie Urlaub machen oder krank sind."),
    ("Antrag Pflegebox", "Pflegehilfsmittel zum Verbrauch bis 42 € im Monat beantragen."),
    ("Antrag auf Höherstufung", "Wenn sich der Zustand verschlechtert hat: neuen Pflegegrad beantragen."),
    ("Widerspruch Wohnungsumbau", "Wenn der Zuschuss für Bad oder Treppenlift abgelehnt wurde."),
    ("Gutachten anfordern", "Das Gutachten des Medizinischen Dienstes anfordern – Grundlage für jeden Widerspruch."),
]

WOCHENPLAN = {0: "geld", 1: "quiz", 2: "mythos", 3: "tool", 4: "vorlage", 5: "quiz", 6: "rueckblick"}

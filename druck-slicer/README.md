# 3D-Druck: Telegram → Cloud-Slicing → G-Code (Variante A)

Drucker: Anycubic Kobra X, Filament immer PLA. Gedruckt wird nie automatisch.

## Ablauf
1. Robin schickt im Telegram-Chat eine STL/3MF/OBJ/STEP-Datei (max. 20 MB, Telegram-Grenze für Bots).
   Optional als Bildunterschrift: `fein` (0,12) · `schnell` (0,28) · `0.16` · `ohne Stützen` · `Infill 30` · `Brim`.
2. Edge-Funktion `telegram` speichert die Datei im privaten Bucket `druck` (`in/<id>/…`), legt `print_jobs` an
   und ruft `gh_dispatch_druck(job_id, job_token, api)` auf → GitHub-Workflow `druck-slicen.yml`.
3. Workflow lädt OrcaSlicer (v2.5.3) und die Kobra-X-Profile (OrcaSlicer-Repo, Commit in `PROFILE_REF`),
   `druck.py` löst die Profile auf (Stützen: Baum, automatisch nur wo nötig), slict und lädt den G-Code hoch.
4. Edge-Funktion `druck` (`fertig`) schickt den G-Code mit Druckzeit/Filament per Telegram. Robin öffnet ihn
   in der Anycubic-App und schickt ihn selbst an den Drucker.

Ein MakerWorld-Link im Chat bekommt eine Anleitung (Download → Datei teilen), weil MakerWorld eine Anmeldung braucht.
`/druck` zeigt die letzten Aufträge.

## Einrichtung (noch offen)
- `druck-slicen.yml` nach `.github/workflows/` und `druck.py` nach `druck-slicer/` in das Repo, das
  `hq_settings.druck_repo` nennt (Format `owner/name`, Standard-Branch `main`). Der Token
  `hq_secrets.github_dispatch_token` muss dort Workflows starten dürfen (Actions: write).
- Keine Repo-Secrets nötig: Der Workflow bekommt je Auftrag einen einmaligen Schlüssel (3 h gültig).

## Dateien
- `druck.py` – Slicer-Skript (nur Python-Standardbibliothek)
- `druck-slicen.yml` – GitHub-Workflow
- `edge-druck-index.ts` – Quelle der Edge-Funktion `druck` (deployt)
- Tabelle `print_jobs`, Bucket `druck`, SQL `gh_dispatch_druck` – Migration `druck_print_jobs`

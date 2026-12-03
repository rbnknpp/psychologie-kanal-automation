#!/usr/bin/env python3
"""3D-Druck-Slicer für Robins Anycubic Kobra X (immer PLA).

Läuft im GitHub-Workflow druck-slicen.yml. Ablauf:
  1. Auftrag beim HQ holen (Edge-Funktion `druck`, Schlüssel = einmaliger job_token)
  2. Modell (STL/3MF/OBJ/STEP) laden
  3. Kobra-X-Profile aus OrcaSlicer auflösen (inherits) und Wünsche einsetzen (Schicht, Stützen, Infill, Brim)
  4. OrcaSlicer-CLI slicen lassen, Druckzeit und Filament aus dem G-Code lesen
  5. G-Code hochladen und dem HQ melden → Telegram schickt die Datei an Robin

Nur Standardbibliothek (Fächer aus Foto: faecher.py mit numpy + Pillow). Startet nie einen Druck.
"""
import argparse
import glob
import json
import os
import re
import subprocess
import sys
import urllib.request

PRINTER = "Anycubic Kobra X 0.4 nozzle"
PROCESS = "{layer}mm Standard @Anycubic Kobra X"
FILAMENT = "Anycubic PLA @Anycubic Kobra X 0.4 nozzle"
LAYERS = {"0.08", "0.12", "0.16", "0.20", "0.24", "0.28"}
MODEL_EXT = (".stl", ".3mf", ".obj", ".step", ".stp")
PHOTO_EXT = (".jpg", ".jpeg", ".png", ".webp")
# Lithophan: fein, voll gefüllt, ohne Stützen/Brim (Fächer-Lamellen liegen flach)
LITHO = {"layer": "0.12", "supports": "aus", "infill": 100, "brim": "aus"}
STAENDER = {"layer": "0.20", "supports": "aus", "infill": 15, "brim": "auto"}


# ---------- HQ ----------

def call(api, action, payload):
    data = json.dumps({"action": action, **payload}).encode()
    req = urllib.request.Request(api, data=data, headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read() or b"{}")


def download(url, path):
    with urllib.request.urlopen(url, timeout=300) as r, open(path, "wb") as f:
        while True:
            chunk = r.read(1 << 20)
            if not chunk:
                break
            f.write(chunk)


def upload(signed_url, path):
    with open(path, "rb") as f:
        body = f.read()
    req = urllib.request.Request(signed_url, data=body, method="PUT",
                                 headers={"Content-Type": "image/png" if path.endswith(".png") else "text/x-gcode", "x-upsert": "true"})
    with urllib.request.urlopen(req, timeout=300) as r:
        r.read()


# ---------- Profile ----------

def index_profiles(vendor_dir):
    """name -> (typ, dict) für alle JSON-Profile eines Herstellers."""
    idx = {}
    for typ in ("machine", "process", "filament"):
        for p in glob.glob(os.path.join(vendor_dir, typ, "*.json")):
            with open(p, encoding="utf-8") as f:
                d = json.load(f)
            if d.get("name"):
                idx[d["name"]] = (typ, d)
    return idx


def resolve(idx, name, seen=()):
    if name not in idx:
        raise SystemExit(f"Profil fehlt: {name}")
    if name in seen:
        raise SystemExit(f"Profil-Schleife: {name}")
    typ, d = idx[name]
    base = resolve(idx, d["inherits"], seen + (name,))[1] if d.get("inherits") else {}
    merged = {**base, **d}
    merged.pop("inherits", None)
    return typ, merged


def finish(d, typ):
    d = dict(d)
    for k in ("instantiation", "setting_id", "base_id"):
        d.pop(k, None)
    d["from"] = "User"
    d["inherits"] = ""
    d["type"] = typ
    return d


def options(raw):
    """Wünsche aus der Telegram-Beschriftung (vom HQ schon geparst) mit Standardwerten."""
    o = {"layer": "0.20", "supports": "auto", "infill": None, "brim": "auto"}
    o.update({k: v for k, v in (raw or {}).items() if v is not None})
    if o["layer"] not in LAYERS:
        o["layer"] = "0.20"
    return o


def build_profiles(vendor_dir, opts, outdir):
    idx = index_profiles(vendor_dir)
    _, machine = resolve(idx, PRINTER)
    pname = PROCESS.format(layer=opts["layer"])
    if pname not in idx:
        pname = PROCESS.format(layer="0.20")
    _, process = resolve(idx, pname)
    _, filament = resolve(idx, FILAMENT)

    if opts["supports"] == "aus":
        process["enable_support"] = "0"
    else:
        # Baumstützen (auto): Orca setzt Stützen nur dort, wo Überhänge sie brauchen
        process["enable_support"] = "1"
        process["support_type"] = "tree(auto)"
        process["support_on_build_plate_only"] = "0"
    if opts["infill"]:
        process["sparse_infill_density"] = f"{int(opts['infill'])}%"
    if opts["brim"] in ("an", "aus", "auto"):
        process["brim_type"] = {"an": "outer_only", "aus": "no_brim", "auto": "auto_brim"}[opts["brim"]]

    files = {}
    for typ, d in (("machine", machine), ("process", process), ("filament", filament)):
        p = os.path.join(outdir, f"{typ}.json")
        with open(p, "w", encoding="utf-8") as f:
            json.dump(finish(d, typ), f, ensure_ascii=False, indent=1)
        files[typ] = p
    return files, pname


# ---------- Slicen ----------

def gcode_stats(path):
    minutes, grams = None, None
    with open(path, "rb") as f:
        head = f.read(400_000).decode("utf-8", "ignore")
        f.seek(max(0, os.path.getsize(path) - 400_000))
        tail = f.read().decode("utf-8", "ignore")
    text = head + "\n" + tail
    m = re.search(r";\s*(?:model printing time|estimated printing time \(normal mode\))\s*[:=]\s*([^\n;]+)", text)
    if m:
        t = m.group(1)
        parts = {u: int(v) for v, u in re.findall(r"(\d+)\s*([dhms])", t)}
        minutes = parts.get("d", 0) * 1440 + parts.get("h", 0) * 60 + parts.get("m", 0) + round(parts.get("s", 0) / 60)
    g = re.search(r";\s*total filament used \[g\]\s*=\s*([\d.]+)", text) or re.search(r";\s*filament used \[g\]\s*=\s*([\d.]+)", text)
    if g:
        grams = round(float(g.group(1)), 1)
    return minutes, grams


def slice_model(orca, model, files, outdir, orient=None):
    is3mf = model.lower().endswith(".3mf")
    if orient is None:
        orient = not is3mf
    cmd = [orca,
           "--load-settings", f"{files['machine']};{files['process']}",
           "--load-filaments", files["filament"],
           "--load-defaultfila",            # alle Farben/Filamente eines 3MF → PLA
           "--allow-newer-file",
           "--ensure-on-bed",
           "--arrange", "0" if is3mf else "1",   # MakerWorld-3MF: Platten so lassen, STL: anordnen
           "--orient", "1" if orient else "0",   # STL: beste Lage suchen (Fächer: nie drehen)
           "--slice", "0",
           "--outputdir", outdir,
           model]
    print("+", " ".join(cmd), flush=True)
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=1200)
    log = (p.stdout + "\n" + p.stderr)[-6000:]
    print(log)
    gcodes = sorted(glob.glob(os.path.join(outdir, "*.gcode")))
    return p.returncode, gcodes, log


RANGE_RE = re.compile(r"^\s*(\w+):\s*(.+?)\s+not in range \[([-\d.]+),\s*([-\d.]+)\]", re.M)


def clamp_profiles(files, log):
    """Orca-Release prüft Wertebereiche strenger als die Profile im main-Branch:
    gemeldete Werte in unseren Profil-Dateien auf den erlaubten Bereich setzen."""
    fixed = []
    for key, _, lo, hi in RANGE_RE.findall(log):
        lo, hi = float(lo), float(hi)
        for p in files.values():
            with open(p, encoding="utf-8") as f:
                d = json.load(f)
            if key not in d:
                continue

            def cl(v):
                try:
                    x = float(v)
                except (TypeError, ValueError):
                    return v
                y = min(max(x, lo), hi)
                return v if y == x else (str(int(y)) if y == int(y) else str(y))
            d[key] = [cl(v) for v in d[key]] if isinstance(d[key], list) else cl(d[key])
            with open(p, "w", encoding="utf-8") as f:
                json.dump(d, f, ensure_ascii=False, indent=1)
            fixed.append(key)
    return fixed


def slice_once(a, model, opts, work, out, orient=None):
    """Ein Modell mit eigenen Profilen slicen (inkl. Profil-Korrektur)."""
    os.makedirs(work, exist_ok=True)
    os.makedirs(out, exist_ok=True)
    before = set(glob.glob(os.path.join(out, "*.gcode")))
    files, pname = build_profiles(a.profiles, opts, work)
    for _ in range(6):
        code, _g, log = slice_model(a.orca, model, files, out, orient)
        new = sorted(set(glob.glob(os.path.join(out, "*.gcode"))) - before)
        if new or not clamp_profiles(files, log):
            break
        print("Profilwerte angepasst, neuer Versuch", flush=True)
    if not new:
        raise SystemExit(f"OrcaSlicer hat keinen G-Code erzeugt (Code {code}).\n{log[-1500:]}")
    return new, pname, log


def send_file(a, auth, path, name):
    up = call(a.api, "upload", {**auth, "name": name})
    if up.get("error"):
        raise SystemExit(f"HQ upload: {up['error']}")
    upload(up["signed_url"], path)
    return up["path"]


def faecher_job(a, auth, photo, opts, out):
    """Foto → Lithophan-Fächer (Platten + Ständer) → G-Codes."""
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import faecher
    teile = faecher.build(photo, os.path.join(a.work, "faecher"), int(opts.get("lamellen") or 10))
    results, logs = [], []
    jobs = [(p, f"Faecher_Platte{i}_{teile['lamellen']}Lamellen_PLA_0.12mm.gcode", LITHO)
            for i, p in enumerate(teile["platten"], 1)]
    jobs.append((teile["staender"], "Faecher_Staender_PLA_0.20mm.gcode", STAENDER))
    for i, (model, fname, o) in enumerate(jobs):
        o = options(o)
        new, _p, log = slice_once(a, model, o, os.path.join(a.work, f"p{i}"), os.path.join(out, f"p{i}"), orient=False)
        logs.append(log[-800:])
        minutes, grams = gcode_stats(new[0])
        results.append({"name": fname, "path": send_file(a, auth, new[0], fname), "minutes": minutes,
                        "grams": grams, "bytes": os.path.getsize(new[0])})
    pv = send_file(a, auth, teile["vorschau"], "Faecher_Vorschau.png")
    results.insert(0, {"name": "Faecher_Vorschau.png", "path": pv, "bytes": os.path.getsize(teile["vorschau"]),
                       "vorschau": True})
    info = {**opts, "lamellen": teile["lamellen"], "schraube": teile["schraube"]}
    call(a.api, "fertig", {**auth, "ok": True, "outputs": results, "profil": "Lithophan-Fächer",
                            "optionen": info, "log": "\n".join(logs)[-3000:]})


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--api", required=True)
    ap.add_argument("--job", required=True)
    ap.add_argument("--orca", required=True)
    ap.add_argument("--profiles", required=True, help="Pfad zu resources/profiles/Anycubic")
    ap.add_argument("--work", default="work")
    a = ap.parse_args()
    token = os.environ.get("DRUCK_JOB_TOKEN", "")
    if not token:
        raise SystemExit("DRUCK_JOB_TOKEN fehlt")
    auth = {"id": int(a.job), "token": token}

    os.makedirs(a.work, exist_ok=True)
    out = os.path.join(a.work, "out")
    os.makedirs(out, exist_ok=True)
    try:
        job = call(a.api, "job", auth)
        if job.get("error"):
            raise SystemExit(f"HQ: {job['error']}")
        name = os.path.basename(job["file_name"]) or "modell.stl"
        opts = options(job.get("options"))
        if opts.get("typ") == "faecher":
            if not name.lower().endswith(PHOTO_EXT):
                raise SystemExit(f"Für den Fächer wird ein Foto gebraucht (jpg/png), nicht {name}")
            photo = os.path.join(a.work, re.sub(r"[^\w.\-]", "_", name))
            download(job["input_url"], photo)
            faecher_job(a, auth, photo, opts, out)
            return
        if not name.lower().endswith(MODEL_EXT):
            raise SystemExit(f"Dateityp nicht unterstützt: {name}")
        model = os.path.join(a.work, re.sub(r"[^\w.\-]", "_", name))
        download(job["input_url"], model)

        files, pname = build_profiles(a.profiles, opts, a.work)
        for _ in range(6):
            code, gcodes, log = slice_model(a.orca, model, files, out)
            if gcodes or not clamp_profiles(files, log):
                break
            print("Profilwerte angepasst, neuer Versuch", flush=True)
        if not gcodes:
            raise SystemExit(f"OrcaSlicer hat keinen G-Code erzeugt (Code {code}).\n{log[-1500:]}")

        base = re.sub(r"\.(stl|3mf|obj|step|stp)$", "", os.path.basename(model), flags=re.I)
        results = []
        for i, g in enumerate(gcodes, 1):
            plate = re.search(r"plate_(\d+)", os.path.basename(g))
            suffix = f"_platte{plate.group(1)}" if plate and len(gcodes) > 1 else ""
            fname = f"{base}{suffix}_KobraX_PLA_{opts['layer']}mm.gcode"
            minutes, grams = gcode_stats(g)
            up = call(a.api, "upload", {**auth, "name": fname})
            upload(up["signed_url"], g)
            results.append({"name": fname, "path": up["path"], "minutes": minutes, "grams": grams,
                            "bytes": os.path.getsize(g)})
        call(a.api, "fertig", {**auth, "ok": True, "outputs": results,
                                "profil": pname, "optionen": opts, "log": log[-3000:]})
    except SystemExit as e:
        call(a.api, "fertig", {**auth, "ok": False, "error": str(e)[:1500]})
        raise
    except Exception as e:  # noqa: BLE001
        call(a.api, "fertig", {**auth, "ok": False, "error": f"{type(e).__name__}: {e}"[:1500]})
        raise


if __name__ == "__main__":
    main()

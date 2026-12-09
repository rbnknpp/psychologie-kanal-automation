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
import math
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request

PRINTER = "Anycubic Kobra X 0.4 nozzle"
PROCESS = "{layer}mm Standard @Anycubic Kobra X"
FILAMENT = "Anycubic PLA @Anycubic Kobra X 0.4 nozzle"
LAYERS = {"0.08", "0.12", "0.16", "0.20", "0.24", "0.28"}
MODEL_EXT = (".stl", ".3mf", ".obj", ".step", ".stp")
PHOTO_EXT = (".jpg", ".jpeg", ".png", ".webp")
# Lithophan: fein, voll gefüllt, ohne Stützen/Brim (Fächer-Lamellen liegen flach)
# Lichter druckt Robin immer in WEISS (09.12.2026) → Filamentfarbe im G-Code fest auf Weiß, Dateiname mit „weiss“
LITHO = {"layer": "0.12", "supports": "aus", "infill": 100, "brim": "aus", "farbe": "weiss"}
STAENDER = {"layer": "0.20", "supports": "aus", "infill": 15, "brim": "auto"}
# Fächer-Lamellen (Robin 04.12.2026: Testdruck hat sich vom Bett gelöst): lang, schmal, 0,6–2,4 mm dünn → Spitzen heben ab.
# Darum Brim außen (6 mm), langsame erste Schicht und etwas wärmeres Bett nur für die erste Schicht.
FAECHER_LAMELLEN = {**LITHO, "brim": "an", "brim_width": 10, "haftung": True}
# Robin 04.12.2026, 2. Testdruck: löste sich trotzdem, vermutlich erst gegen Ende (texturierte PEI-Platte, unser G-Code).
# Darum zusätzlich: Bett die ganze Zeit wärmer, Düse hebt bei Leerfahrten an, fährt nicht quer über fertige Wände.
# Weitere Lichtprodukte (lithophane.py): Druckprofil je Teil
LITHO_TYPEN = ("rahmen", "nachtlicht", "herz", "gebogen", "zylinder", "laterne", "wuerfel", "mond", "kugel", "kerze")
LITHO_PROFILE = {
    "litho_flach": ({**LITHO, "arc": True}, None),
    "litho_stehend": ({"layer": "0.12", "supports": "aus", "infill": 100, "brim": "an", "arc": True, "farbe": "weiss"}, None),
    "litho_kugel": ({"layer": "0.16", "supports": "auto", "infill": 100, "brim": "auto", "arc": True, "farbe": "weiss"}, None),
    "teil": (STAENDER, None),
}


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
                                 headers={"Content-Type": "image/png" if path.endswith(".png") else "application/octet-stream" if path.endswith(".3mf") else "text/x-gcode", "x-upsert": "true"})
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
    if opts.get("arc"):
        # Lichtprodukte: Bögen statt tausender Mini-Segmente + keine Kommentare → deutlich kleinere G-Codes
        process["enable_arc_fitting"] = "1"
        process["gcode_comments"] = "0"
    if opts["brim"] in ("an", "aus", "auto"):
        process["brim_type"] = {"an": "outer_only", "aus": "no_brim", "auto": "auto_brim"}[opts["brim"]]
    if opts.get("brim_width"):
        process["brim_width"] = str(opts["brim_width"])
    if opts.get("haftung"):
        # erste Schicht langsam und etwas breiter
        process["initial_layer_speed"] = "20"
        process["initial_layer_infill_speed"] = "30"
        process["initial_layer_line_width"] = "0.5"
        # Brim ohne Spalt direkt am Teil; Leerfahrten nicht über fertige Wände (Düse reißt sonst angehobene Spitzen mit)
        process["brim_object_gap"] = "0"
        process["reduce_crossing_wall"] = "1"

        def plus(key, grad, maximum, quelle=filament):
            if key in quelle:
                v = quelle[key]
                f = lambda x: str(min(int(float(x)) + grad, maximum))
                quelle[key] = [f(x) for x in v] if isinstance(v, list) else f(v)

        # Bett: erste Schicht +5 °C (max. 70), danach die GANZE Zeit +5 °C (max. 65) - vorher kühlte es nach Schicht 1 ab
        for key in ("hot_plate_temp_initial_layer", "textured_plate_temp_initial_layer"):
            plus(key, 5, 70)
        for key in ("hot_plate_temp", "textured_plate_temp"):
            plus(key, 5, 65)

        def setze(d, key, wert):
            alt = d.get(key)
            d[key] = [wert] * len(alt) if isinstance(alt, list) and alt else ([wert] if isinstance(alt, list) else wert)

        # Z-Hop bei jeder Leerfahrt (Spirale), damit die Düse nie gegen das hohe Relief am Ende stößt
        setze(machine, "z_hop", "0.4")
        setze(machine, "z_hop_types", "Spiral Lift")
        setze(machine, "retract_lift_enforce", "All Surfaces")

    if opts.get("farbe") == "weiss":
        # Weißes PLA vorgeben: Farbfeld im Slicer und ";filament_colour" im G-Code (Kobra X/ACE ordnet danach den Slot zu)
        filament["filament_colour"] = ["#FFFFFF"]
        if "default_filament_colour" in machine:
            machine["default_filament_colour"] = ["#FFFFFF"]

    # Robin druckt auf der TEXTURIERTEN PEI-Platte (04.12.2026). Ohne Angabe nahm die Orca-Kommandozeile "Cool Plate"
    # mit 35 °C Bett - alle G-Codes bis Job #36 heizten das Bett nur auf 35 °C (Fächer-Testdrucke lösten sich).
    process["curr_bed_type"] = "Textured PEI Plate"
    machine["default_bed_type"] = "Textured PEI Plate"
    # Sicherheitsnetz: falls die Kommandozeile curr_bed_type trotzdem ignoriert, gelten auch für "Cool Plate" die PEI-Werte
    for cool, tex in (("cool_plate_temp", "textured_plate_temp"),
                      ("cool_plate_temp_initial_layer", "textured_plate_temp_initial_layer")):
        if tex in filament:
            filament[cool] = filament[tex]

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


# ---------- Vorschaubild (Anycubic-App) ----------
# Die Orca-Kommandozeile schreibt kein Vorschaubild in den G-Code (export_gcode ohne Thumbnail-Callback).
# Darum zeichnen wir es selbst aus den Druckbahnen und setzen es im Orca-Format hinter HEADER_BLOCK_END.

def render_thumbnail(gcode, w, h):
    from PIL import Image, ImageDraw
    segs, pre = [], []                                # pre = vor der ersten Schicht (Reinigungslinie)
    x = y = z = e = 0.0
    rel_e = False
    started = False
    num = re.compile(r"([XYZE])(-?[\d.]+)")
    with open(gcode, encoding="utf-8", errors="ignore") as f:
        for ln in f:
            if ln.startswith(";LAYER_CHANGE"):
                started = True
            elif ln.startswith("M83"):
                rel_e = True
            elif ln.startswith("M82"):
                rel_e = False
            elif ln.startswith("G92"):
                m = re.search(r"E(-?[\d.]+)", ln)
                if m:
                    e = float(m.group(1))
            elif ln.startswith(("G1 ", "G0 ", "G2 ", "G3 ")):
                v = dict(num.findall(ln.split(";", 1)[0]))
                nx, ny, nz = float(v.get("X", x)), float(v.get("Y", y)), float(v.get("Z", z))
                ext = False
                if "E" in v:
                    ne = float(v["E"])
                    ext = ne > 0 if rel_e else ne > e
                    e = e + ne if rel_e else ne
                if ext and (nx != x or ny != y):
                    (segs if started else pre).append((x, y, nx, ny, nz))
                x, y, z = nx, ny, nz
    if not segs:
        segs = pre
    if not segs:
        return None
    step = max(1, len(segs) // 400_000)               # sehr große Dateien: ausdünnen
    segs = segs[::step]
    c, sn = math.cos(math.radians(30)), math.sin(math.radians(30))
    def pr(px, py, pz):
        return (px - py) * c, -(px + py) * sn - pz
    pts = [pr(a, b, zz) for a, b, _, _, zz in segs] + [pr(a, b, zz) for _, _, a, b, zz in segs]
    us, vs = [p[0] for p in pts], [p[1] for p in pts]
    u0, u1, v0, v1 = min(us), max(us), min(vs), max(vs)
    S = 4
    W, H = w * S, h * S
    k = min((W * 0.9) / max(u1 - u0, 1e-6), (H * 0.9) / max(v1 - v0, 1e-6))
    ou, ov = (W - (u1 - u0) * k) / 2 - u0 * k, (H - (v1 - v0) * k) / 2 - v0 * k
    zs = [sg[4] for sg in segs]
    z0, z1 = min(zs), max(zs)
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    lw = max(1, int(S * 0.8))
    for a, b, a2, b2, zz in segs:                      # Reihenfolge = Schichten von unten nach oben
        t = 0.55 + 0.45 * ((zz - z0) / (z1 - z0) if z1 > z0 else 1)
        col = (int(255 * t), int(140 * t), int(60 * t), 255)
        p1, p2 = pr(a, b, zz), pr(a2, b2, zz)
        d.line((p1[0] * k + ou, p1[1] * k + ov, p2[0] * k + ou, p2[1] * k + ov), fill=col, width=lw)
    return im.resize((w, h), Image.LANCZOS)


def add_thumbnails(gcode, sizes=((230, 110),)):
    """Vorschaubild(er) wie OrcaSlicer einbetten; ohne Pillow oder bei Fehlern bleibt der G-Code unverändert."""
    import base64, io
    try:
        with open(gcode, encoding="utf-8", errors="ignore") as f:
            head = f.read(200_000)
        if "; THUMBNAIL_BLOCK_START" in head or "; HEADER_BLOCK_END" not in head:
            return False
        block = ""
        for w, h in sizes:
            im = render_thumbnail(gcode, w, h)
            if im is None:
                return False
            buf = io.BytesIO(); im.save(buf, "PNG")
            enc = base64.b64encode(buf.getvalue()).decode()
            block += f"; THUMBNAIL_BLOCK_START\n\n;\n; thumbnail begin {w}x{h} {len(enc)}\n"
            block += "".join(f"; {enc[i:i + 78]}\n" for i in range(0, len(enc), 78))
            block += "; thumbnail end\n; THUMBNAIL_BLOCK_END\n\n"
        tmp = gcode + ".tmp"
        marker = "; HEADER_BLOCK_END\n"
        with open(gcode, encoding="utf-8", errors="surrogateescape", newline="") as src, \
             open(tmp, "w", encoding="utf-8", errors="surrogateescape", newline="") as dst:
            done = False
            for ln in src:
                dst.write(ln)
                if not done and ln.replace("\r", "") == marker:
                    nxt = src.readline()
                    if nxt.strip() == "":
                        dst.write(nxt); dst.write(block)
                    else:
                        dst.write("\n"); dst.write(block); dst.write(nxt)
                    done = True
        if not done:
            os.remove(tmp)
            return False
        os.replace(tmp, gcode)
        return True
    except Exception as ex:  # noqa: BLE001
        print("Vorschaubild übersprungen:", ex, flush=True)
        return False


def thumb_sizes(files):
    """Größen aus dem Druckerprofil (Kobra X: 230x110/PNG)."""
    try:
        with open(files["machine"], encoding="utf-8") as f:
            t = json.load(f).get("thumbnails", "230x110/PNG")
        t = ",".join(t) if isinstance(t, list) else str(t)
        out = [tuple(int(n) for n in m) for m in re.findall(r"(\d+)x(\d+)", t)]
        return tuple(out[:3]) or ((230, 110),)
    except Exception:  # noqa: BLE001
        return ((230, 110),)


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
    for g in new:
        add_thumbnails(g, thumb_sizes(files))
    return new, pname, log


SPEICHER_MAX = 48 * 1024 * 1024   # Supabase-Speicher nimmt höchstens 50 MB je Datei


def send_file(a, auth, path, name):
    if os.path.getsize(path) > SPEICHER_MAX and name.endswith(".gcode"):
        # zu groß für den Speicher: gepackt ablegen (G-Code schrumpft auf etwa ein Fünftel); ungepackt liegt er in der Dropbox
        import gzip
        import shutil
        gz = path + ".gz"
        with open(path, "rb") as fi, gzip.open(gz, "wb", compresslevel=6) as fo:
            shutil.copyfileobj(fi, fo)
        path, name = gz, name + ".gz"
    up = call(a.api, "upload", {**auth, "name": name})
    if up.get("error"):
        raise SystemExit(f"HQ upload: {up['error']}")
    upload(up["signed_url"], path)
    return up["path"]


def build_project(a, plates, out):
    """Alle Platten in EIN 3MF-Projekt (Orca --load-assemble-list): Platte je Teil, Ständer mit eigenen
    Einstellungen, gesliced (G-Code je Platte im 3MF) inkl. Vorschaubildern. plates = [(name, stl, extra)]."""
    work = os.path.join(a.work, "projekt")
    os.makedirs(work, exist_ok=True)
    pout = os.path.join(out, "projekt")
    os.makedirs(pout, exist_ok=True)
    files, _ = build_profiles(a.profiles, options(FAECHER_LAMELLEN), work)
    liste = {"plates": [{"plate_name": name, "need_arrange": True,
                         "objects": [{"path": stl, "count": 1, "filaments": [1],
                                      **({"print_params": extra} if extra else {})}]}
                        for name, stl, extra in plates]}
    lp = os.path.join(work, "platten.json")
    with open(lp, "w", encoding="utf-8") as f:
        json.dump(liste, f, ensure_ascii=False)
    target = os.path.join(pout, "projekt.3mf")
    log = ""
    for _ in range(6):
        cmd = [a.orca, "--load-settings", f"{files['machine']};{files['process']}",
               "--load-filaments", files["filament"], "--allow-newer-file",
               "--load-assemble-list", lp, "--slice", "0", "--export-3mf", "projekt.3mf", "--outputdir", pout]
        print("+", " ".join(cmd), flush=True)
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=1800)
        log = (p.stdout + "\n" + p.stderr)[-4000:]
        print(log[-2000:], flush=True)
        if os.path.exists(target) or not clamp_profiles(files, log):
            break
    return (target if os.path.exists(target) and os.path.getsize(target) > 1000 else None), log


def faecher_job(a, auth, photo, opts, out):
    """Foto → Lithophan-Fächer (Platten + Ständer). Robin bekommt je Druckplatte einen fertigen G-Code (vom Handy druckbar);
    nur mit options.projekt = true zusätzlich EIN 3MF-Projekt statt der Einzeldateien."""
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import faecher
    teile = faecher.build(photo, os.path.join(a.work, "faecher"), int(opts.get("lamellen") or 10))
    n = teile["lamellen"]
    gcodes, logs = [], []
    jobs = [(p, f"Faecher_Platte{i}_{n}Lamellen_PLA_weiss_0.12mm.gcode", FAECHER_LAMELLEN, f"Lamellen {i}", None)
            for i, p in enumerate(teile["platten"], 1)]
    jobs.append((teile["staender"], "Faecher_Staender_PLA_0.20mm.gcode", STAENDER, "Ständer",
                 {"layer_height": "0.2", "sparse_infill_density": "15%", "brim_type": "auto_brim",
                  "enable_support": "0"}))
    for i, (model, fname, o, _pn, _x) in enumerate(jobs):
        new, _p, log = slice_once(a, model, options(o), os.path.join(a.work, f"p{i}"), os.path.join(out, f"p{i}"), orient=False)
        logs.append(log[-600:])
        minutes, grams = gcode_stats(new[0])
        gcodes.append({"file": new[0], "name": fname, "minutes": minutes, "grams": grams, "platte": _pn})

    results = []
    proj = None
    # Robin 03.12.: lieber je Druckplatte eine fertige G-Code-Datei (vom Handy aus druckbar) statt EINEM 3MF-Projekt.
    # Das 3MF-Projekt bleibt nur auf Wunsch (options.projekt = true) – z. B. für den PC-Slicer.
    if opts.get("projekt") is True:
        try:
            proj, plog = build_project(a, [(pn, m, x) for m, _f, _o, pn, x in jobs], out)
            logs.append(plog[-600:])
        except Exception as ex:  # noqa: BLE001
            logs.append(f"3MF-Projekt fehlgeschlagen: {ex}")
    if proj:
        name = f"Faecher_{n}Lamellen_Kobra-X_PLA.3mf"
        results.append({"name": name, "path": send_file(a, auth, proj, name), "bytes": os.path.getsize(proj),
                        "projekt": True,
                        "minutes": sum(g["minutes"] or 0 for g in gcodes),
                        "grams": round(sum(g["grams"] or 0 for g in gcodes), 1),
                        "teile": [{"platte": g["platte"], "minutes": g["minutes"], "grams": g["grams"]} for g in gcodes]})
    else:
        for g in gcodes:
            results.append({"name": g["name"], "path": send_file(a, auth, g["file"], g["name"]), "platte": g["platte"],
                            "minutes": g["minutes"], "grams": g["grams"], "bytes": os.path.getsize(g["file"])})
    pv = send_file(a, auth, teile["vorschau"], "Faecher_Vorschau.png")
    results.insert(0, {"name": "Faecher_Vorschau.png", "path": pv, "bytes": os.path.getsize(teile["vorschau"]),
                       "vorschau": True})
    info = {**opts, "lamellen": n, "schraube": teile["schraube"]}
    call(a.api, "fertig", {**auth, "ok": True, "outputs": results, "profil": "Lithophan-Fächer",
                            "optionen": info, "log": "\n".join(logs)[-3000:]})


def dropbox_upload(token, path, local):
    """Datei direkt in Robins Dropbox (Ordner kommt vom HQ, nur unter /Agent-HQ/)."""
    arg = json.dumps({"path": path, "mode": "overwrite", "mute": True}, ensure_ascii=True)
    with open(local, "rb") as f:
        data = f.read()
    # 409/429 = Schreibkonflikt (mehrere Läufe schreiben gleichzeitig in dieselbe Dropbox) → mit Pause wiederholen
    for versuch in range(6):
        req = urllib.request.Request("https://content.dropboxapi.com/2/files/upload", data=data, method="POST",
                                     headers={"Authorization": f"Bearer {token}", "Content-Type": "application/octet-stream",
                                              "Dropbox-API-Arg": arg})
        try:
            with urllib.request.urlopen(req, timeout=600) as r:
                return json.loads(r.read().decode())
        except urllib.error.HTTPError as ex:
            text = ex.read().decode(errors="replace")[:200]
            if ex.code not in (409, 429, 500, 503) or versuch == 5 or "insufficient_space" in text:
                raise RuntimeError(f"HTTP {ex.code}: {text}") from None
            time.sleep(3 * 2 ** versuch)


def litho_job(a, auth, photos, opts, out, job=None):
    """Foto(s) → Lichtprodukt (lithophane.py): je Druckteil ein G-Code + Vorschau „Licht aus / Licht an“."""
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import lithophane
    typ = opts["typ"]
    res = lithophane.build(typ, photos, os.path.join(a.work, "litho"), text=str(opts.get("text") or "")[:24],
                            seiten=opts.get("seiten") if isinstance(opts.get("seiten"), list) else None)
    results, logs = [], []
    for i, t in enumerate(res["teile"]):
        prof, _ = LITHO_PROFILE.get(t["profil"], (LITHO, None))
        new, _p, log = slice_once(a, t["stl"], options(prof), os.path.join(a.work, f"l{i}"), os.path.join(out, f"l{i}"), orient=False)
        logs.append(log[-600:])
        minutes, grams = gcode_stats(new[0])
        layer = prof["layer"]
        fname = re.sub(r"[^\w.\-]", "_", f"{res['name']}_{i + 1}_{t['name'].split(' – ')[-1]}_PLA_{'weiss_' if prof.get('farbe') == 'weiss' else ''}{layer}mm.gcode"
                       .replace("ä", "ae").replace("ö", "oe").replace("ü", "ue").replace("ß", "ss"))
        sp = send_file(a, auth, new[0], fname)
        results.append({"name": os.path.basename(sp), "gcode_name": fname, "path": sp, "platte": t["name"],
                        "minutes": minutes, "grams": grams,
                        "bytes": os.path.getsize(new[0] + ".gz" if sp.endswith(".gz") else new[0])})
    vname = f"{typ}_Vorschau.png"
    results.insert(0, {"name": vname, "path": send_file(a, auth, res["vorschau"], vname),
                       "bytes": os.path.getsize(res["vorschau"]), "vorschau": True})
    dbx = (job or {}).get("dropbox") or {}
    if dbx.get("token") and str(dbx.get("folder", "")).startswith("/Agent-HQ/"):
        print(f"::add-mask::{dbx['token']}", flush=True)
        folder = dbx["folder"].rstrip("/")
        files = [(res["vorschau"], vname)]
        if opts.get("stl"):   # STL nur auf Wunsch (options.stl) – groß, zum Drucken reicht der G-Code
            for i, t in enumerate(res["teile"]):
                files.append((t["stl"], f"{i + 1}_{os.path.basename(t['stl'])}"))
        for g in sorted(glob.glob(os.path.join(out, "l*", "*.gcode"))):
            idx = int(os.path.basename(os.path.dirname(g))[1:])
            files.append((g, results[idx + 1]["gcode_name"]))
        hochgeladen = []
        for local, name in files:
            try:
                dropbox_upload(dbx["token"], f"{folder}/{name}", local)
                hochgeladen.append(name)
            except Exception as ex:  # noqa: BLE001
                logs.append(f"Dropbox {name}: {ex}")
                if "insufficient_space" in str(ex):
                    logs.append("Dropbox ist voll – restliche Dateien übersprungen.")
                    info_voll = True
                    break
        info_dbx = {"ordner": folder, "dateien": hochgeladen, "voll": bool(locals().get("info_voll"))}
    else:
        info_dbx = None
    info = {**opts, "produkt": res["name"], "hinweis": res["hinweis"], "dropbox": info_dbx}
    call(a.api, "fertig", {**auth, "ok": True, "outputs": results, "profil": f"Lichtprodukt: {res['name']}",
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
        if opts.get("typ") in LITHO_TYPEN:
            photos = []
            if name.lower().endswith(PHOTO_EXT):
                photo = os.path.join(a.work, re.sub(r"[^\w.\-]", "_", name))
                download(job["input_url"], photo)
                photos.append(photo)
            for i, u in enumerate(job.get("extra_urls") or []):
                p = os.path.join(a.work, f"extra_{i}.jpg")
                download(u, p)
                photos.append(p)
            if not photos and opts["typ"] != "mond":
                raise SystemExit("Für dieses Lichtprodukt wird ein Foto gebraucht (jpg/png).")
            litho_job(a, auth, photos, opts, out, job)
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
        for g in gcodes:
            add_thumbnails(g, thumb_sizes(files))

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

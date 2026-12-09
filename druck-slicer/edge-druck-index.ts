// 3D-Druck (Variante A, 03.12.2026): Schnittstelle für den Slicer-Workflow (GitHub Actions, druck-slicen.yml).
//   POST /druck {action:"job",    id, token}               → Auftrag + signierte Download-URL des Modells
//   POST /druck {action:"upload", id, token, name}         → signierte Upload-URL für einen G-Code (Bucket druck)
//   POST /druck {action:"fertig", id, token, ok, outputs?, error?, profil?, optionen?, log?}
//                                                          → Auftrag abschließen, G-Code per Telegram an Robin
// Fächer (options.typ = "faecher"): Eingabe ist ein Foto, Ausgaben = Vorschau-PNG + EIN 3MF-Projekt mit allen Platten
//   (outputs[].projekt, teile = Zeit/Gramm je Platte); Ersatz: G-Codes je Platte + Ständer.
//   POST /druck {action:"nochmal", id} + Header x-hq-token → fertige Dateien erneut per Telegram
//   POST /druck {action:"neu", name, base64 oder url (raw.githubusercontent.com), options?} + Header x-hq-token → Auftrag ohne Telegram anlegen + slicen
// Kundenauftrag (options.bestellung = faecher_bestellungen.id): Ausgaben gehen nicht an Robin, sondern als Vorschau an den Kunden (faecher-shop).
// Schlüssel: print_jobs.job_token (einmalig je Auftrag, 3 h gültig, wird beim Abschluss gelöscht).
// Lichtprodukte (options.typ = rahmen|nachtlicht|herz|gebogen|zylinder|laterne|wuerfel|mond|kugel|kerze, lithophane.py):
//   Kerzenständer: options.seiten = [Fotonr. je Seite vorne, rechts, hinten, links | null].
//   Eingabe Foto (+ options.extra_paths für weitere Fotos, z. B. Würfel), options.text (Mond). Ausgaben = Vorschau + G-Code je Teil.
//   options.dropbox = "/Agent-HQ/…": der Workflow bekommt beim Abholen einen kurzlebigen Dropbox-Zugang und legt
//   Vorschau, STL und G-Codes direkt dort ab; Telegram bekommt dann nur eine kurze Nachricht mit Vorschau.
// Startet nie einen Druck – Robin öffnet die Datei selbst in der Anycubic-App bzw. am Drucker.
import { createClient } from "npm:@supabase/supabase-js@2";

const db = createClient(Deno.env.get("SUPABASE_URL")!, Deno.env.get("SUPABASE_SERVICE_ROLE_KEY")!);
const BOT_TOKEN = Deno.env.get("TELEGRAM_BOT_TOKEN") ?? "";
const CHAT_ID = Deno.env.get("TELEGRAM_CHAT_ID") ?? "";
const BUCKET = "druck";
const TG_MAX = 49 * 1024 * 1024;
const LITHO = ["rahmen", "nachtlicht", "herz", "gebogen", "zylinder", "laterne", "wuerfel", "mond", "kugel", "kerze"];
const NAMEN: Record<string, string> = {
  rahmen: "Fotolicht", nachtlicht: "Nachtlicht", herz: "Herz-Licht", gebogen: "Gebogenes Fotolicht", zylinder: "Zylinderlampe",
  laterne: "Laterne", wuerfel: "Fotowürfel", mond: "Mondlampe", kugel: "Weihnachtskugel", kerze: "Kerzenständer",
};
const DBX_KEY = Deno.env.get("DROPBOX_APP_KEY") ?? "";
const DBX_SECRET = Deno.env.get("DROPBOX_APP_SECRET") ?? "";

async function dropboxToken(): Promise<string | null> {
  const { data } = await db.from("hq_secrets").select("value").eq("key", "dropbox_refresh_token").maybeSingle();
  if (!data?.value || !DBX_KEY) return null;
  const r = await fetch("https://api.dropboxapi.com/oauth2/token", {
    method: "POST", headers: { "Content-Type": "application/x-www-form-urlencoded" },
    body: new URLSearchParams({ grant_type: "refresh_token", refresh_token: data.value, client_id: DBX_KEY, client_secret: DBX_SECRET }),
  });
  const j = await r.json().catch(() => ({}));
  return j.access_token ?? null;
}

async function same(a: string, b: string) {
  const k = await crypto.subtle.importKey("raw", crypto.getRandomValues(new Uint8Array(32)), { name: "HMAC", hash: "SHA-256" }, false, ["sign"]);
  const [x, y] = await Promise.all([a, b].map((s) => crypto.subtle.sign("HMAC", k, new TextEncoder().encode(s))));
  const u = new Uint8Array(x), v = new Uint8Array(y);
  let d = 0; for (let i = 0; i < u.length; i++) d |= u[i] ^ v[i];
  return d === 0;
}

// deno-lint-ignore no-explicit-any
async function loadJob(b: any) {
  const id = Number(b.id);
  if (!id || typeof b.token !== "string" || b.token.length < 20) return null;
  const { data } = await db.from("print_jobs").select("*").eq("id", id).maybeSingle();
  if (!data?.job_token || !["wartet", "slicen"].includes(data.status)) return null;
  if (Date.now() - new Date(data.created_at).getTime() > 3 * 3600_000) return null;
  return (await same(b.token, data.job_token)) ? data : null;
}

const esc = (s: string) => s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
const dauer = (m?: number | null) => (m == null ? "?" : m >= 60 ? `${Math.floor(m / 60)} h ${m % 60} min` : `${m} min`);

async function tg(method: string, body: BodyInit | Record<string, unknown>) {
  const isForm = body instanceof FormData;
  const res = await fetch(`https://api.telegram.org/bot${BOT_TOKEN}/${method}`, {
    method: "POST",
    headers: isForm ? undefined : { "Content-Type": "application/json" },
    body: isForm ? body : JSON.stringify(body),
  });
  const json = await res.json().catch(() => ({}));
  if (!json.ok) console.error(`telegram ${method}`, json);
  return json;
}

async function say(text: string) {
  await tg("sendMessage", { chat_id: CHAT_ID, text, parse_mode: "HTML", link_preview_options: { is_disabled: true } });
  await db.from("messages").insert({ direction: "out", agent_id: "druck", text: text.replace(/<[^>]+>/g, "") });
}

// deno-lint-ignore no-explicit-any
function faecherText(opts: any, outputs: any[]) {
  const n = opts?.lamellen ?? 10;
  const g = outputs.filter((o) => !o.vorschau);
  const min = g.reduce((s, o) => s + (o.minutes ?? 0), 0), gr = g.reduce((s, o) => s + (o.grams ?? 0), 0);
  return `🪭 <b>Lithophan-Fächer fertig gesliced</b> (${n} Lamellen + Ständer)\n` +
    `Gesamt: ⏱️ ${dauer(min)} · 🧵 ${Math.round(gr)} g PLA – am besten weißes PLA.\n\n` +
    `<b>Zusammenbau</b>\n1. Lamellen nach Nummer stapeln: 1 unten, Nummern oben (Reliefseite nach oben).\n` +
    `2. ${esc(opts?.schraube ?? "M3-Schraube 30 mm + Mutter")} durch die Löcher, nur so fest, dass der Fächer noch aufgeht.\n` +
    `3. Fächer ganz öffnen und mit dem Drehpunkt nach unten in die Rinne des Ständers stellen – Licht dahinter (LED-Teelicht, Fenster).\n\n` +
    `Tipp: Erst „Lamellen 1“ drucken und gegen das Licht halten, bevor du den Rest druckst. Gestartet wird nichts automatisch.`;
}

// deno-lint-ignore no-explicit-any
async function sendOutputs(job: any, outputs: any[], profil: string, opts: any) {
  const faecher = opts?.typ === "faecher";
  if (faecher) await say(faecherText(opts, outputs));
  outputs = outputs.filter((o) => !o.stl);
  if (LITHO.includes(opts?.typ)) {
    const g = outputs.filter((o) => !o.vorschau);
    const min = g.reduce((s, o) => s + (o.minutes ?? 0), 0), gr = g.reduce((s, o) => s + (o.grams ?? 0), 0);
    const dbx = opts?.dropbox?.ordner ? `\n📁 Dropbox: ${esc(opts.dropbox.ordner)} (${(opts.dropbox.dateien ?? []).length} Dateien: Vorschau, STL, G-Code)` : "";
    await say(`💡 <b>${esc(NAMEN[opts.typ] ?? opts.typ)} fertig gesliced</b> (${g.length} Druckteil${g.length === 1 ? "" : "e"})\n` +
      `Gesamt: ⏱️ ${dauer(min)} · 🧵 ${Math.round(gr)} g PLA – weißes PLA.\n${esc(opts?.hinweis ?? "")}${dbx}\nGestartet wird nichts automatisch.`);
    if (opts?.dropbox?.ordner) outputs = outputs.filter((o) => o.vorschau);   // Dateien liegen in der Dropbox
  }
  const stuetzen = opts?.supports === "aus" ? "keine Stützen" : "Stützen automatisch (Baum, nur wo nötig)";
  for (const o of outputs) {
    if (o.vorschau) {
      const { data: img } = await db.storage.from(BUCKET).download(o.path);
      if (img) {
        const form = new FormData();
        form.append("chat_id", CHAT_ID);
        form.append("caption", faecher ? "So sieht der Fächer im Gegenlicht ungefähr aus (Simulation)." : "Licht aus / Licht an (Simulation).");
        form.append("photo", img, o.name);
        await tg("sendPhoto", form);
      }
      continue;
    }
    // deno-lint-ignore no-explicit-any
    const teile = Array.isArray(o.teile) ? o.teile.map((t: any) => `• ${esc(String(t.platte))}: ${dauer(t.minutes)} · ${t.grams ?? "?"} g`).join("\n") : "";
    const caption = o.projekt
      ? `🗂️ <b>Alle Platten in einer Datei</b> (3MF-Projekt)\n${teile}\n\n` +
        `Öffnen im Anycubic Slicer → Platte wählen → an die Kobra X senden. Einstellungen sind schon drin.`
      : faecher || LITHO.includes(opts?.typ)
      ? `🖨️ <b>${esc(o.name.replace(/_/g, " ").replace(/\.gcode(\.gz)?$/, ""))}</b>\n⏱️ ${dauer(o.minutes)} · 🧵 ${o.grams ?? "?"} g\n` +
        `Zum Drucken: Datei öffnen → „Teilen“ → Anycubic-App → an die Kobra X senden.`
      : `🖨️ <b>Fertig gesliced:</b> ${esc(job.file_name)}\n` +
        `Kobra X · PLA · ${esc(profil ?? "")}\n${stuetzen}${opts?.infill ? ` · Infill ${opts.infill} %` : ""}\n` +
        `⏱️ ${dauer(o.minutes)} · 🧵 ${o.grams ?? "?"} g\n\n` +
        `Zum Drucken: Datei öffnen → „Teilen“ → Anycubic-App → an die Kobra X senden. Gestartet wird nichts automatisch.`;
    const { data: file } = o.bytes && o.bytes <= TG_MAX ? await db.storage.from(BUCKET).download(o.path) : { data: null };
    if (file) {
      const form = new FormData();
      form.append("chat_id", CHAT_ID);
      form.append("caption", caption);
      form.append("parse_mode", "HTML");
      form.append("document", file, o.name);
      const r = await tg("sendDocument", form);
      if (r.ok) continue;
    }
    const { data: link } = await db.storage.from(BUCKET).createSignedUrl(o.path, 7 * 24 * 3600, { download: o.name });
    await say(`${caption}\n\n📥 Datei ist größer als 49 MB – Download (7 Tage gültig):\n${link?.signedUrl ?? "(Link fehlgeschlagen)"}`);
  }
  await db.from("messages").insert({ direction: "out", agent_id: "druck", text: `G-Code für ${job.file_name} geschickt (${outputs.length} Datei(en)).` });
}

// Neuer Auftrag ohne Telegram (Agenten, Tests, später Dashboard): Header x-hq-token = hq_settings.inbox_token
// deno-lint-ignore no-explicit-any
async function neu(req: Request, b: any) {
  const { data: s } = await db.from("hq_settings").select("value").eq("key", "inbox_token").maybeSingle();
  if (!s?.value || !(await same(req.headers.get("x-hq-token") ?? "", String(s.value)))) return Response.json({ error: "forbidden" }, { status: 403 });
  const name = String(b.name ?? "").slice(-150);
  const url = typeof b.url === "string" && /^https:\/\/raw\.githubusercontent\.com\//.test(b.url) ? b.url : null;
  const foto = b.options?.typ === "faecher" || LITHO.includes(b.options?.typ);
  const okName = foto ? /\.(jpe?g|png|webp)$/i.test(name) : /\.(stl|3mf|obj|step|stp)$/i.test(name);
  if (!okName || (typeof b.base64 !== "string" && !url)) {
    return Response.json({ error: "name (.stl/.3mf/… bzw. Foto bei typ faecher) und base64 oder url (raw.githubusercontent.com) nötig" }, { status: 400 });
  }
  let bytes: Uint8Array;
  try {
    if (url) {
      const r = await fetch(url);
      if (!r.ok) return Response.json({ error: `Download ${r.status}` }, { status: 400 });
      bytes = new Uint8Array(await r.arrayBuffer());
    } else {
      bytes = Uint8Array.from(atob(b.base64), (c) => c.charCodeAt(0));
    }
  } catch (e) {
    return Response.json({ error: `Datei ungültig: ${String(e).slice(0, 120)}` }, { status: 400 });
  }
  if (bytes.length > 100 * 1024 * 1024) return Response.json({ error: "Datei über 100 MB" }, { status: 400 });
  const token = Array.from(crypto.getRandomValues(new Uint8Array(24))).map((x) => x.toString(16).padStart(2, "0")).join("");
  const { data: job, error } = await db.from("print_jobs").insert({ file_name: name, input_path: "-", options: b.options ?? {}, job_token: token, source: String(b.source ?? "api").slice(0, 40) }).select("id").single();
  if (error || !job) return Response.json({ error: error?.message }, { status: 500 });
  const path = `in/${job.id}/${name.replace(/[^\w.\-]/g, "_")}`;
  const up = await db.storage.from(BUCKET).upload(path, bytes, { contentType: "application/octet-stream", upsert: true });
  if (up.error) return Response.json({ error: up.error.message }, { status: 500 });
  const extra: string[] = [];
  if (Array.isArray(b.weitere)) {
    for (const [i, w] of b.weitere.slice(0, 3).entries()) {
      try {
        const eb = Uint8Array.from(atob(String(w)), (c) => c.charCodeAt(0));
        const ep = `in/${job.id}/extra-${i + 1}.jpg`;
        const eu = await db.storage.from(BUCKET).upload(ep, eb, { contentType: "image/jpeg", upsert: true });
        if (!eu.error) extra.push(ep);
      } catch { /* weglassen */ }
    }
  }
  const dropbox = typeof b.options?.dropbox === "string" && b.options.dropbox.startsWith("/Agent-HQ/") && !b.options.dropbox.includes("..") ? b.options.dropbox : null;
  await db.from("print_jobs").update({ input_path: path, options: { ...(b.options ?? {}), extra_paths: extra, dropbox } }).eq("id", job.id);
  const { data: rid } = await db.rpc("gh_dispatch_druck", { job_id: job.id, job_token: token, api: `${Deno.env.get("SUPABASE_URL")}/functions/v1/druck` });
  return Response.json({ id: job.id, dispatched: rid != null });
}

// Fertige Dateien eines Auftrags noch einmal per Telegram schicken (Robin 04.12.2026). Header x-hq-token = inbox_token
// deno-lint-ignore no-explicit-any
async function nochmal(req: Request, b: any) {
  const { data: s } = await db.from("hq_settings").select("value").eq("key", "inbox_token").maybeSingle();
  if (!s?.value || !(await same(req.headers.get("x-hq-token") ?? "", String(s.value)))) return Response.json({ error: "forbidden" }, { status: 403 });
  const { data: job } = await db.from("print_jobs").select("*").eq("id", Number(b.id)).maybeSingle();
  if (!job || job.status !== "fertig" || !Array.isArray(job.outputs) || !job.outputs.length) return Response.json({ error: "Auftrag nicht fertig oder ohne Dateien" }, { status: 400 });
  await sendOutputs(job, job.outputs, String(job.options?.profil ?? ""), job.options ?? {});
  return Response.json({ ok: true, dateien: job.outputs.length });
}

Deno.serve(async (req) => {
  if (req.method !== "POST") return new Response("not found", { status: 404 });
  const b = await req.json().catch(() => ({}));
  if (b.action === "neu") return await neu(req, b);
  if (b.action === "nochmal") return await nochmal(req, b);
  const job = await loadJob(b);
  if (!job) return Response.json({ error: "Auftrag unbekannt, abgelaufen oder Schlüssel falsch" }, { status: 403 });

  if (b.action === "job") {
    await db.from("print_jobs").update({ status: "slicen", started_at: new Date().toISOString(), updated_at: new Date().toISOString() }).eq("id", job.id);
    const { data, error } = await db.storage.from(BUCKET).createSignedUrl(job.input_path, 3600);
    if (error) return Response.json({ error: error.message }, { status: 500 });
    const extra_urls: string[] = [];
    for (const p of (job.options?.extra_paths ?? []) as string[]) {
      const { data: u } = await db.storage.from(BUCKET).createSignedUrl(p, 3600);
      if (u?.signedUrl) extra_urls.push(u.signedUrl);
    }
    let dropbox = null;
    if (typeof job.options?.dropbox === "string" && job.options.dropbox.startsWith("/Agent-HQ/")) {
      const t = await dropboxToken();
      if (t) dropbox = { token: t, folder: job.options.dropbox };
    }
    return Response.json({ id: job.id, file_name: job.file_name, options: job.options, input_url: data.signedUrl, extra_urls, dropbox });
  }

  if (b.action === "upload") {
    const name = String(b.name ?? "").replace(/[^\w.\-]/g, "_").slice(0, 150);
    // .gcode.gz: G-Codes über 48 MB (Speicher-Limit 50 MB) legt der Workflow gepackt ab, ungepackt liegen sie in der Dropbox
    if (!/\.(gcode|png|3mf|stl|gcode\.gz)$/.test(name)) return Response.json({ error: "nur .gcode, .gcode.gz, .png, .3mf oder .stl" }, { status: 400 });
    const path = `out/${job.id}/${name}`;
    const { data, error } = await db.storage.from(BUCKET).createSignedUploadUrl(path, { upsert: true });
    if (error) return Response.json({ error: error.message }, { status: 500 });
    return Response.json({ signed_url: data.signedUrl, path });
  }

  if (b.action === "fertig") {
    const now = new Date().toISOString();
    if (b.ok && Array.isArray(b.outputs) && b.outputs.length) {
      // nur Pfade dieses Auftrags übernehmen
      // deno-lint-ignore no-explicit-any
      const outputs = b.outputs.filter((o: any) => typeof o?.path === "string" && o.path.startsWith(`out/${job.id}/`)).slice(0, 20);
      await db.from("print_jobs").update({
        status: "fertig", outputs, job_token: null, finished_at: now, updated_at: now,
        log: String(b.log ?? "").slice(-3000), options: { ...job.options, profil: b.profil ?? null },
      }).eq("id", job.id);
      const best = Number(job.options?.bestellung ?? 0);
      if (best) {
        // Kundenauftrag: erst Vorschau an den Kunden, Datei an Robin erst nach Freigabe (faecher-shop)
        // deno-lint-ignore no-explicit-any
        const vor = outputs.find((o: any) => o.vorschau), pro = outputs.find((o: any) => !o.vorschau && /\.3mf$/.test(o.name)) ?? outputs.find((o: any) => !o.vorschau && !o.stl);
        await db.from("faecher_bestellungen").update({ status: "vorschau", vorschau_path: vor?.path ?? null, projekt_path: pro?.path ?? null, updated_at: now }).eq("id", best).eq("print_job_id", job.id);
        await say(`${job.options?.typ === "faecher" ? "🪭 Fächer" : `💡 ${esc(NAMEN[job.options?.typ] ?? "Licht")}`}-Bestellung #${best}: Vorschau ist beim Kunden. Die Druckdateien kommen, sobald er freigibt.`);
      } else {
        await sendOutputs(job, outputs, String(b.profil ?? ""), b.optionen ?? job.options);
      }
    } else {
      const err = String(b.error ?? "unbekannter Fehler").slice(0, 1500);
      await db.from("print_jobs").update({ status: "fehler", error: err, job_token: null, finished_at: now, updated_at: now }).eq("id", job.id);
      if (job.options?.bestellung) await db.from("faecher_bestellungen").update({ status: "fehler", updated_at: now }).eq("id", Number(job.options.bestellung)).eq("print_job_id", job.id);
      await say(`⚠️ <b>Slicen fehlgeschlagen:</b> ${esc(job.file_name)} (Auftrag #${job.id})\n<code>${esc(err.slice(0, 600))}</code>`);
    }
    return Response.json({ ok: true });
  }

  return Response.json({ error: "erlaubt: job, upload, fertig" }, { status: 400 });
});

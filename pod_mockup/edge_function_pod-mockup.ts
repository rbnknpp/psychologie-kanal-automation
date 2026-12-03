// Raum-Mockups für Poster (Robin 03.12.2026): echtes Motiv im realistischen Wohnraum als Etsy-Bild 1+2.
// Gerendert wird in der GitHub-Action pod-mockups (Repo psychologie-kanal-automation, Ordner pod_mockup/).
//   GET  /pod-mockup?limit=6        (Header x-mockup-token) -> Poster ohne Mockup: {id, listing_id, title, motif}
//   POST /pod-mockup {pod_id, images:[base64 jpg, ...], error?}  -> Raumbilder hochladen und nach vorn stellen
//   POST /pod-mockup {pod_id, append:[b64]} -> Zusatzbilder hinten anhängen
//   POST /pod-mockup {pod_id, fix:true} -> nur Reihenfolge reparieren (alle Bilder neu mit Rang 1..n)
// Reihenfolge: Etsy lässt rank-Änderungen oft nicht zu („inconsistent order“). Deshalb: Raumbilder hochladen,
// dann alle anderen Bilder herunterladen, löschen und hinten neu anhängen – das Listing hat nie 0 Bilder.
// Raumbilder erkennt man am Format 2000 x ~1508 (4:3).
// Token: hq_settings.mockup_token (GitHub-Secret MOCKUP_TOKEN).
import { createClient } from "npm:@supabase/supabase-js@2";

const db = createClient(Deno.env.get("SUPABASE_URL")!, Deno.env.get("SUPABASE_SERVICE_ROLE_KEY")!);
const KEY = Deno.env.get("ETSY_S4S_KEYSTRING") ?? "";
const SECRET = Deno.env.get("ETSY_S4S_SHARED_SECRET") ?? "";

async function val(table: string, key: string) {
  const { data } = await db.from(table).select("value").eq("key", key).maybeSingle();
  return data?.value as string | undefined;
}

async function accessToken() {
  const refresh = await val("hq_secrets", "etsy_refresh_token_s4s");
  if (!refresh) throw new Error("Schritt4Schritt nicht verbunden");
  const res = await fetch("https://api.etsy.com/v3/public/oauth/token", {
    method: "POST", headers: { "Content-Type": "application/x-www-form-urlencoded" },
    body: new URLSearchParams({ grant_type: "refresh_token", client_id: KEY, refresh_token: refresh }),
  });
  const j = await res.json();
  if (!j.access_token) throw new Error(`Etsy-Token: ${JSON.stringify(j).slice(0, 200)}`);
  if (j.refresh_token) await db.from("hq_secrets").upsert({ key: "etsy_refresh_token_s4s", value: j.refresh_token, updated_at: new Date().toISOString() });
  return j.access_token as string;
}

async function etsy(method: string, path: string, token: string, body?: BodyInit) {
  let last: Response | null = null;
  for (const k of SECRET ? [`${KEY}:${SECRET}`, KEY] : [KEY]) {
    last = await fetch(`https://api.etsy.com/v3/application${path}`, { method, headers: { "x-api-key": k, Authorization: `Bearer ${token}` }, body });
    if (last.status !== 401 && last.status !== 403) break;
  }
  const text = await last!.text();
  if (!last!.ok) throw new Error(`Etsy ${method} ${path}: ${last!.status} ${text.slice(0, 250)}`);
  return text ? JSON.parse(text) : {};
}

// deno-lint-ignore no-explicit-any
const isRoom = (i: any) => i.full_width === 2000 && i.full_height > 1400 && i.full_height < 1600;

// deno-lint-ignore no-explicit-any
async function images(listingId: string, token: string): Promise<any[]> {
  const cur = await etsy("GET", `/listings/${listingId}/images`, token);
  // deno-lint-ignore no-explicit-any
  return (cur.results ?? []).sort((a: any, b: any) => a.rank - b.rank);
}

async function upload(lp: string, token: string, bytes: Uint8Array, name: string, type: string, rank?: number) {
  const fd = new FormData();
  if (rank) fd.append("rank", String(rank));
  fd.append("image", new Blob([bytes], { type }), name);
  return await etsy("POST", `${lp}/images`, token, fd);
}

// Reihenfolge komplett neu aufbauen: Raumbilder zuerst, jedes Bild mit eigenem Rang 1..n.
// (Etsy zeigt Bilder mit gleichem Rang in beliebiger Reihenfolge; rank-Änderung per listing_image_id
// scheitert oft an „inconsistent order“, overwrite=true LÖSCHT Bilder.) Das Listing hat nie 0 Bilder.
async function rebuild(lp: string, listingId: string, token: string) {
  const all = await images(listingId, token);
  if (!all.some(isRoom)) throw new Error("keine Raumbilder gefunden");
  const want = [...all.filter(isRoom), ...all.filter((i) => !isRoom(i))];
  const ranksOk = want.every((im, k) => im.listing_image_id === all[k].listing_image_id && im.rank === k + 1);
  if (ranksOk) return want.map((i) => i.listing_image_id);
  const blobs: { b: Uint8Array; t: string }[] = [];
  for (const o of want) {
    const r = await fetch(o.url_fullxfull);
    if (!r.ok) throw new Error(`Bild laden ${o.listing_image_id}: ${r.status}`);
    blobs.push({ b: new Uint8Array(await r.arrayBuffer()), t: r.headers.get("content-type") ?? "image/jpeg" });
  }
  const keep = want[want.length - 1];
  for (const o of want.slice(0, -1)) await etsy("DELETE", `${lp}/images/${o.listing_image_id}`, token);
  for (let k = 0; k < want.length - 1; k++) await upload(lp, token, blobs[k].b, `bild-${k + 1}.jpg`, blobs[k].t, k + 1);
  await etsy("DELETE", `${lp}/images/${keep.listing_image_id}`, token);
  const n = want.length;
  await upload(lp, token, blobs[n - 1].b, `bild-${n}.jpg`, blobs[n - 1].t, n);
  return (await images(listingId, token)).map((i) => i.listing_image_id);
}

Deno.serve(async (req) => {
  if (req.headers.get("x-mockup-token") !== (await val("hq_settings", "mockup_token"))) return Response.json({ error: "forbidden" }, { status: 403 });
  if (req.method === "GET") {
    const limit = Math.min(20, Number(new URL(req.url).searchParams.get("limit") ?? 6));
    const { data } = await db.from("pod_products").select("id, etsy_listing_id, title, image_url, print_url, live_at, mockup_tries")
      .not("etsy_listing_id", "is", null).is("mockup_at", null).lt("mockup_tries", 3).eq("kind", "poster")
      .order("id", { ascending: false }).limit(limit);
    return Response.json((data ?? []).map((p) => ({ id: p.id, listing_id: p.etsy_listing_id, title: p.title, motif: p.print_url || p.image_url })));
  }
  const body = await req.json().catch(() => ({}));
  const { data: p } = await db.from("pod_products").select("*").eq("id", body.pod_id).maybeSingle();
  if (!p) return Response.json({ error: "unbekannt" }, { status: 404 });
  if (body.error) {
    await db.from("pod_products").update({ mockup_tries: (p.mockup_tries ?? 0) + 1, mockup_error: String(body.error).slice(0, 300) }).eq("id", p.id);
    return Response.json({ ok: true });
  }
  try {
    const shopId = await val("hq_settings", "etsy_shop_id_s4s");
    const token = await accessToken();
    const lp = `/shops/${shopId}/listings/${p.etsy_listing_id}`;
    if (body.list) return Response.json((await images(p.etsy_listing_id, token)).map((i) => ({ id: i.listing_image_id, rank: i.rank, w: i.full_width, h: i.full_height, room: isRoom(i) })));
    if (body.append) {  // Zusatzbilder hinten anhängen (z. B. Ersatz für verlorene Bilder)
      for (const [i, b64] of (body.append as string[]).entries()) {
        await upload(lp, token, Uint8Array.from(atob(b64), (c) => c.charCodeAt(0)), `extra-${i + 1}.jpg`, "image/jpeg");
      }
      return Response.json({ ok: true, appended: body.append.length });
    }
    if (!body.fix) {
      const cur = await images(p.etsy_listing_id, token);
      if (!cur.some(isRoom)) {
        const todo = (body.images ?? []).slice(0, Math.max(0, 10 - cur.length));
        for (const [i, b64] of todo.entries()) {
          await upload(lp, token, Uint8Array.from(atob(b64), (c) => c.charCodeAt(0)), `raum-${i + 1}.jpg`, "image/jpeg", i + 1);
        }
      }
    }
    const order = await rebuild(lp, p.etsy_listing_id, token);
    const chk = await images(p.etsy_listing_id, token);
    if (!isRoom(chk[0]) || new Set(chk.map((i) => i.rank)).size !== chk.length) throw new Error("Reihenfolge nicht sauber: " + JSON.stringify(chk.map((i) => [i.rank, isRoom(i)])));
    await db.from("pod_products").update({ mockup_at: new Date().toISOString(), mockup_error: null }).eq("id", p.id);
    return Response.json({ ok: true, count: order.length });
  } catch (e) {
    const msg = String((e as Error).message ?? e).slice(0, 300);
    await db.from("pod_products").update({ mockup_tries: (p.mockup_tries ?? 0) + 1, mockup_error: msg }).eq("id", p.id);
    return Response.json({ error: msg }, { status: 502 });
  }
});

// Banana Batch image worker for Cloudflare Workers AI (free tier).
// Based on the idea in github.com/saurav-z/free-image-generation-api, rebuilt with currently available
// models (SDXL / SDXL Lightning / DreamShaper were retired by Cloudflare on 2026-11-20), size support,
// a connection check, and clear quota errors.
//
// Setup (details in SETUP-CLOUDFLARE.md):
//   1. Deploy this file as a Worker (or from the GitHub repo using wrangler.jsonc).
//   2. Settings > Variables and Secrets: add a SECRET named API_KEY (a long random string).
//   3. Settings > Bindings: a Workers AI binding named AI (wrangler.jsonc already declares it).

const MODELS = {
  // key sent by the app -> Cloudflare model id and how it takes input
  'flux2-klein-4b': { id: '@cf/black-forest-labs/flux-2-klein-4b', kind: 'flux2' },   // multipart, any size
  'flux2-klein-9b': { id: '@cf/black-forest-labs/flux-2-klein-9b', kind: 'flux2' },   // multipart, highest quality
  'flux-schnell':   { id: '@cf/black-forest-labs/flux-1-schnell',  kind: 'flux1' },   // JSON, square only
};

export default {
  async fetch(request, env) {
    if (!env.API_KEY) return json({ error: 'not_configured', details: 'Add a secret named API_KEY to this Worker.' }, 500);
    if (!env.AI) return json({ error: 'not_configured', details: 'Add a Workers AI binding named AI to this Worker.' }, 500);

    const auth = request.headers.get('Authorization') || '';
    if (!safeEqual(auth, `Bearer ${env.API_KEY}`)) return json({ error: 'unauthorized' }, 401);

    // Connection check used by the app's "Save & test" button.
    if (request.method === 'GET') return json({ ok: true, models: Object.keys(MODELS) });
    if (request.method !== 'POST') return json({ error: 'method_not_allowed' }, 405);

    let b;
    try { b = await request.json(); } catch { return json({ error: 'bad_json' }, 400); }
    const prompt = typeof b.prompt === 'string' ? b.prompt.trim() : '';
    if (!prompt) return json({ error: 'prompt_required' }, 400);

    const m = MODELS[b.model || 'flux2-klein-4b'];
    if (!m) return json({ error: 'unknown_model', details: `Use one of: ${Object.keys(MODELS).join(', ')}` }, 400);

    try {
      let out;
      if (m.kind === 'flux2') {
        // FLUX.2 models take multipart form data: prompt + optional width/height (multiples of 16).
        const form = new FormData();
        form.append('prompt', prompt.slice(0, 2000));
        form.append('width', String(clampDim(b.width)));
        form.append('height', String(clampDim(b.height)));
        const packed = new Response(form);
        out = await env.AI.run(m.id, { multipart: { body: packed.body, contentType: packed.headers.get('content-type') } });
      } else {
        const input = { prompt: prompt.slice(0, 2000), steps: clampInt(b.steps, 1, 8, 4) };
        if (Number.isInteger(b.seed)) input.seed = b.seed;
        out = await env.AI.run(m.id, input);
      }
      const bytes = out && typeof out.image === 'string' ? fromBase64(out.image) : new Uint8Array(await new Response(out).arrayBuffer());
      return new Response(bytes, { headers: { 'Content-Type': sniff(bytes), 'Cache-Control': 'no-store' } });
    } catch (err) {
      const msg = String((err && err.message) || err);
      if (/neuron|allocation|quota|4006/i.test(msg)) return json({ error: 'daily_quota', details: msg }, 429);
      return json({ error: 'generation_failed', details: msg }, 500);
    }
  },
};

function json(data, status = 200) {
  return new Response(JSON.stringify(data), { status, headers: { 'Content-Type': 'application/json' } });
}
function clampInt(v, lo, hi, dflt) { v = Number.isFinite(+v) ? Math.round(+v) : dflt; return Math.min(hi, Math.max(lo, v)); }
function clampDim(v) { return Math.round(clampInt(v, 256, 2048, 1024) / 16) * 16; }
function fromBase64(s) { const bin = atob(s), u = new Uint8Array(bin.length); for (let i = 0; i < bin.length; i++) u[i] = bin.charCodeAt(i); return u; }
function sniff(u) { return u[0] === 0x89 && u[1] === 0x50 ? 'image/png' : u[0] === 0xff && u[1] === 0xd8 ? 'image/jpeg' : 'application/octet-stream'; }
function safeEqual(a, b) {   // constant-time string compare
  if (a.length !== b.length) return false;
  let d = 0;
  for (let i = 0; i < a.length; i++) d |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return d === 0;
}

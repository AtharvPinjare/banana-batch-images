# Cloudflare setup (about 5 minutes, free)

You do these steps yourself because they use your own Cloudflare account.

1. Sign up (or log in) at https://dash.cloudflare.com. No card is needed for the free plan.
2. Go to **Workers & Pages → Create → Create Worker**. Name it `banana-batch-images` and click **Deploy**.
3. Click **Edit code**. Delete the sample code, paste in the whole of `cloudflare-worker.js` from this folder, and click **Deploy**.
4. Open the Worker's **Settings → Variables and Secrets → Add**:
   - Type **Secret**, name `API_KEY`, value = any long random string (for example 40 random characters). Save it somewhere, you will paste it into the app.
5. Still in **Settings → Bindings → Add → Workers AI**: set the variable name to `AI`. Save and deploy.
6. Copy the Worker URL (looks like `https://banana-batch-images.<your-subdomain>.workers.dev`).
7. Run `python server.py` (or `start.bat`), open the page, and in step 1 open **Cloudflare worker settings**. Paste the URL and the API key, then click **Save & test**.

## Alternative: deploy from GitHub

This repo already contains `wrangler.jsonc` (worker name, entry file and the `AI` binding). In Cloudflare, go to **Workers & Pages → Create application → Import a repository**, pick this repo, and keep the defaults (deploy command `npx wrangler deploy`). Then add the `API_KEY` secret under **Settings → Variables and Secrets** (secrets are never kept in the repo). The worker name must stay `banana-batch-images`, or the build will fail with a name mismatch.

## Limits to know

- The free allowance is **10,000 Neurons per day** for Workers AI (not 100,000 calls, as the original repo's README says). It resets at 00:00 UTC.
- Models in the worker: **FLUX.2 klein 4B** (best free quality, any shape, roughly 90 images/day at 1K), **FLUX.2 klein 9B** (premium, roughly 7/day), and **FLUX.1 schnell** (fast, square only, roughly 170/day). These are estimates from Cloudflare's price list; check your real usage in the dashboard under Workers AI.
- SDXL, SDXL Lightning and DreamShaper were retired by Cloudflare on 2026-11-20, so the original repo's worker no longer works with them.
- These models cannot make true transparency. The page asks for a flat magenta or green background and cuts it out, same as before.

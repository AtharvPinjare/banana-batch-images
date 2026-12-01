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
- FLUX.1 schnell costs very roughly 40 to 60 Neurons per image, so expect on the order of 100+ images a day. Check your real usage in the Cloudflare dashboard under Workers AI.
- FLUX.1 schnell on Cloudflare only makes square images. Pick an SDXL model for other shapes.
- These models cannot make true transparency. The page asks for a flat magenta or green background and cuts it out, same as before.

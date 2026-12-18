# Automatic Azure deploys (stop restarting by hand)

## Why a manual restart was needed

GitHub Actions builds the image and pushes it to GHCR as
`ghcr.io/omar512876/classcheck:latest` (see `.github/workflows/build.yml`).
Azure App Service does **not** detect a new image under the same
`latest` tag. It only runs `docker pull` when the app restarts, so
merged code stayed invisible until Stop/Start or Restart in the portal.

## The fix (one-time, ~5 minutes, Omar in the portal)

1. Azure portal → your ClassCheck Web App → **Deployment Center** →
   **Settings**.
2. Registry source: **Private registry** (GHCR), image
   `omar512876/classcheck:latest` (already set).
3. **Continuous deployment: On**, then **Save**. Azure shows a
   **Webhook URL** — click **Copy**.
   - If the toggle is missing for a private registry, enable it with
     Azure Cloud Shell instead:
     `az webapp deployment container config --resource-group <your-rg> --name <your-app> --enable-cd true`
     The command prints the webhook URL.
   - The webhook needs **Basic Auth Publishing Credentials** enabled:
     Web App → **Settings → Configuration → General settings** →
     Platform settings → turn it **On**, Save.
4. GitHub → ClassCheck repo → **Settings → Secrets and variables →
   Actions → New repository secret**:
   - Name: `AZURE_CD_WEBHOOK_URL`
   - Value: paste the webhook URL. (It contains credentials — never
     commit it to the repo.)
5. Merge the PR that adds `.github/workflows/azure-deploy.yml`.

After that: merge to `main` → tests → image pushed → webhook called →
Azure restarts itself and pulls the new image. No portal clicks.
The container still needs a few minutes to pull layers and load the
detector models before the site answers with the new version.

## Verify a deploy

- GitHub **Actions** tab: "Build and publish" green, then
  "Deploy to Azure" green.
- `https://www.classcheck.me/manifest.webmanifest` returns JSON
  (after the PWA release) and `/sw.js` returns JavaScript.
- Azure → Web App → **Deployment Center → Logs** shows the pull and
  container start; **Log stream** shows gunicorn listening.

## If it still does not update

- Webhook returns 401: Basic Auth Publishing Credentials is off (step 3).
- Secret missing: the deploy workflow logs a notice and skips — add
  the secret (step 4), then re-run it from the Actions tab
  (**Run workflow**).
- Registry pull fails: the classic `read:packages` token saved in
  Azure may have expired (see `DEPLOY.md` step 1).

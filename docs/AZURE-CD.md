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

## The workflow file (add once)

The Muse GitHub App cannot create files under `.github/workflows/`
(GitHub blocks workflow edits without the `workflows` permission), so
add this file once yourself: GitHub repo → **Add file → Create new
file** → name it `.github/workflows/azure-deploy.yml` → paste:

```yaml
name: Deploy to Azure (restart to pull latest image)

# Azure App Service does NOT notice a new image pushed under the same
# `latest` tag. It only runs `docker pull` on restart. This workflow
# runs after "Build and publish" succeeds on main and calls the Azure
# continuous-deployment webhook, which restarts the app so it pulls
# the new image. See docs/AZURE-CD.md for the one-time portal setup.
# Until the AZURE_CD_WEBHOOK_URL secret is set, this is a no-op.

on:
  workflow_run:
    workflows: ["Build and publish"]
    types: [completed]
    branches: [main]
  workflow_dispatch:

permissions:
  contents: read

jobs:
  notify-azure:
    if: >-
      github.event_name == 'workflow_dispatch' ||
      (github.event.workflow_run.conclusion == 'success' &&
       github.event.workflow_run.event == 'push')
    runs-on: ubuntu-latest
    steps:
      - name: Call Azure continuous-deployment webhook
        env:
          AZURE_CD_WEBHOOK_URL: ${{ secrets.AZURE_CD_WEBHOOK_URL }}
        run: |
          if [ -z "$AZURE_CD_WEBHOOK_URL" ]; then
            echo "::notice::AZURE_CD_WEBHOOK_URL secret not set yet - skipping."
            echo "Set it up once via docs/AZURE-CD.md, then merges deploy themselves."
            exit 0
          fi
          curl --fail --silent --show-error --retry 3 --max-time 60 \
            -X POST "$AZURE_CD_WEBHOOK_URL"
          echo "Azure webhook called - app will restart and pull the new image."
```

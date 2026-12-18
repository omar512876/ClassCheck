# Automatic Azure deploys (stop restarting by hand)

## Hosting (corrected 2026-12-18)

ClassCheck runs on **Azure Container Apps**, not App Service:

- Container App: `classcheck` in resource group `classcheck-rg`
- Custom domain: `www.classcheck.me` (secured, on the Container App)
- Image: `ghcr.io/omar512876/classcheck:latest`, pushed by
  `.github/workflows/build.yml` ("Build and publish")

There is no Web App in the subscription, so the earlier Web App /
Deployment Center webhook plan does not apply (Container Apps have no
Basic Auth Publishing Credentials or deployment webhook).

## How auto-deploy works now

`.github/workflows/azure-deploy.yml` ("Deploy to Azure"):

1. Triggers on `workflow_dispatch` or when "Build and publish" completes
   successfully on `main`.
2. Logs in to Azure with OIDC (`azure/login@v2`, federated credential
   `classcheck-github-production` on app registration
   `classcheck-github-deploy`, subject
   `repo:omar512876/ClassCheck:environment:Production`).
3. Deploys with `azure/container-apps-deploy-action@v1`, which creates a
   new Container Apps revision pulling the latest GHCR image.

GitHub environment secrets (Production environment):
`AZURE_CLIENT_ID`, `AZURE_TENANT_ID`, `AZURE_SUBSCRIPTION_ID`.
The service principal has the **Container Apps Contributor** role scoped
to the `classcheck` Container App only.

## Manual redeploy (if ever needed)

Azure portal -> Container App `classcheck` -> Revisions and replicas ->
**Create new revision** (pulls the current `:latest` image), or run the
"Deploy to Azure" workflow from the Actions tab.

## Verify

- `https://www.classcheck.me/manifest.webmanifest` returns 200
- `https://www.classcheck.me/sw.js` returns 200

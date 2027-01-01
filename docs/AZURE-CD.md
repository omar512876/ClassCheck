# Azure Container Apps deployment

ClassCheck runs on **Azure Container Apps**, not App Service:

- Container App: `classcheck` in resource group `classcheck-rg`
- Custom domain: `www.classcheck.me` (HTTPS, on the Container App)
- Ingress target port: `8000`
- Image: `ghcr.io/omar512876/classcheck:latest`, pushed by
  `.github/workflows/build.yml` ("Build and publish")

The source repository is **public** (PolyForm Noncommercial License 1.0.0),
but the GHCR container package `classcheck` remains **private**. The Container
App is configured with registry credentials for `ghcr.io` so it can pull the
private image. Making the source public does not change the package
visibility; keep the package private and keep the Container App registry
credential current. Do not commit registry tokens to the repository.

## How auto-deploy works

`.github/workflows/azure-deploy.yml` ("Deploy to Azure"):

1. Triggers on `workflow_dispatch`, or when "Build and publish" completes
   successfully for a **push** on `main` in `omar512876/ClassCheck`.
   Pull-request builds and fork pull requests never publish an image or deploy.
2. Logs in to Azure with OIDC (`azure/login@v2`, pinned to a commit SHA) using
   the federated credential `classcheck-github-production` on app
   registration `classcheck-github-deploy` (GitHub ID-based subject for the
   `Production` environment).
3. Deploys with the Azure CLI (`az containerapp update`) using the OIDC
   login session, creating a new Container Apps revision tagged with the
   commit suffix and pulling the latest GHCR image. The workflow does not use
   `azure/container-apps-deploy-action` because that action internally calls
   unpinned actions, which the repository's SHA-pinning policy rejects.

GitHub environment secrets (Production environment):
`AZURE_CLIENT_ID`, `AZURE_TENANT_ID`, `AZURE_SUBSCRIPTION_ID`.
The service principal has the **Container Apps Contributor** role scoped
to the `classcheck` Container App only.

## Public-repository hardening

- GitHub Actions in this repository must use full-commit-SHA-pinned actions,
  and every action in both workflows is pinned.
- The `Production` environment only permits deployments from the `main`
  branch.
- The deploy workflow additionally checks that the triggering build was a
  `push` to `main` from this same repository, so fork pull requests cannot
  trigger a deployment.
- Secret scanning, push protection, Dependabot alerts and security updates,
  and private vulnerability reporting are enabled on the public repository.
- Standard GitHub-hosted runners on a public repository do not consume the
  private-repository Actions minutes allowance.

## Manual redeploy (if ever needed)

Azure portal -> Container App `classcheck` -> Revisions and replicas ->
**Create new revision** (pulls the current `:latest` image), or run the
"Deploy to Azure" workflow from the Actions tab.

## Verify

- `https://www.classcheck.me/healthz` returns `ok`
- `https://www.classcheck.me/manifest.webmanifest` returns 200
- `https://www.classcheck.me/sw.js` returns 200

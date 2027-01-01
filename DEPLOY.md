# Deploying ClassCheck to Azure Container Apps

ClassCheck runs as one Linux container on **Azure Container Apps** behind
HTTPS at <https://www.classcheck.me>. Deployment is automatic from GitHub
Actions; you should not need to run any Azure command by hand.

What gets deployed:

- one Linux container with Python, CPU-only PyTorch, Tesseract and both
  detector models baked in (see `Dockerfile`);
- the image is published to GitHub Container Registry (GHCR) as
  `ghcr.io/omar512876/classcheck:latest`;
- Azure Container App `classcheck` in resource group `classcheck-rg` runs it
  with the custom domain `www.classcheck.me`;
- Supabase stays the database and authentication provider.

The first build takes a while (it downloads PyTorch and both models). Later
builds reuse the GitHub Actions cache.

## Repository and package visibility

- **The source repository is public** and released under the PolyForm
  Noncommercial License 1.0.0 (see `LICENSE`).
- **The GHCR container package `classcheck` stays private.** Public repository
  visibility does not make the package public. The Container App is configured
  with registry credentials for `ghcr.io` so it can pull the private image.
  Keeping the package private is recommended.
- If you ever change the package to public (GitHub profile -> Packages ->
  `classcheck` -> Package settings), the Container App can pull it without
  registry credentials; you may then remove the stored registry token. Never
  commit that token to the repository.

Because the repository is public, standard GitHub-hosted Actions minutes for
builds and tests are not billed against the private-repository allowance. The
workflows still run on `ubuntu-latest` and only trusted pushes to `main` can
publish the image or deploy.

## Automatic build and deploy

`.github/workflows/build.yml` ("Build and publish") runs on pushes to `main`,
pull requests, and manual dispatch:

1. Runs the test suite.
2. Runs gitleaks.
3. Builds the Docker image and, only for non-pull-request pushes, publishes
   `ghcr.io/omar512876/classcheck:latest` and the commit SHA tag.

`.github/workflows/azure-deploy.yml` ("Deploy to Azure") runs after a
successful **push** build on `main` in this repository, or manually:

1. Signs in to Azure with OIDC using the GitHub `Production` environment
   secrets `AZURE_CLIENT_ID`, `AZURE_TENANT_ID`, `AZURE_SUBSCRIPTION_ID`.
2. Deploys the new image revision to the `classcheck` Container App.

The `Production` environment is restricted to the `main` branch and the
Azure app registration's federated credential is tied to that environment.
Fork pull requests cannot push an image or trigger a deployment. Workflow
actions are pinned to full commit SHAs, and the repository requires
SHA-pinned actions.

See [docs/AZURE-CD.md](docs/AZURE-CD.md) for the exact resource names and the
manual redeploy/verification steps.

## Azure Container App settings

These are configured on the Container App in the Azure portal (or by whatever
IaC you use). Values marked secret should be stored as Container App secrets,
not as plain environment values in the repository.

| Name | Value |
| --- | --- |
| Ingress target port | `8000` |
| `APP_ENV` | `production` |
| `SECRET_KEY` | a long random value (see below) |
| `DETECTOR_SECRET_KEY` | a Fernet key (see below) |
| `DATABASE_URL` | Supabase **pooler** connection string, with `sslmode=require` |
| `SUPABASE_URL` | `https://<project-ref>.supabase.co` |
| `SUPABASE_ANON_KEY` | the Supabase anon/public key (or `SUPABASE_PUBLISHABLE_KEY`) |
| `APP_BASE_URL` | `https://www.classcheck.me` |
| `SUPABASE_AUTH_REDIRECT_URL` | `https://www.classcheck.me/login` |
| `COOKIE_SECURE` | `1` |
| `SUPABASE_SERVICE_ROLE_KEY` | optional: enables account deletion; keep it server-side |
| `LEGAL_OPERATOR_NAME` | operator name shown on policy pages |
| `LEGAL_CONTACT_EMAIL` | privacy/security contact shown on policy pages |
| `LEGAL_OPERATOR_ADDRESS` | optional operator address |
| `ALLOW_INSECURE_DETECTOR_URLS` | `0` in production |

Generate the two secrets locally (never commit them):

```powershell
python -c "import secrets; print(secrets.token_hex(32))"
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

The first command is `SECRET_KEY`; the second is `DETECTOR_SECRET_KEY`.
`APP_ENV=production` makes the app refuse to start if a required variable is
missing, so a misconfigured revision fails fast with a clear log message
instead of failing on the first request. `COOKIE_SECURE` is also forced on
automatically when `APP_ENV=production`.

`DATABASE_URL` should be the Supabase **connection pooler** URL (Project
Settings -> Database -> Connection string -> URI), with `sslmode=require`
appended. Do not use the direct connection string in a container platform.

Run the SQL files in `migrations/` in order against the database before
deploying a version that needs them (they are documented in
[docs/TECHNICAL.md](docs/TECHNICAL.md)).

## Health checks

- `/healthz` returns plain `ok` without touching the database or the models.
  Use it for the Container App liveness/readiness probe.
- `/db-healthz` runs one `SELECT 1` query and keeps the Supabase free-plan
  database active. It is public so an external daily keep-alive check can call
  it without logging in; successful checks are cached briefly to prevent
  connection flooding. Do not use it as the container liveness probe.

## Supabase URL configuration

Email confirmation and password-reset links must point at the deployed site.

1. Supabase dashboard -> **Authentication** -> **URL Configuration**.
2. **Site URL**: `https://www.classcheck.me`.
3. **Redirect URLs**: add
   - `https://www.classcheck.me/login`
   - `https://www.classcheck.me/password-reset`

Keep the localhost URLs as well if you still develop locally. Keep
**Confirm email** enabled. Set `APP_BASE_URL` and
`SUPABASE_AUTH_REDIRECT_URL` to the same public HTTPS values.

## Updating and redeploying

Push a commit to `main`. Wait for **Build and publish** and then **Deploy to
Azure** in the GitHub Actions tab to finish; the deploy workflow creates a new
Container Apps revision pulling the new `latest` image. Check
<https://www.classcheck.me/healthz>.

Manual redeploy: run **Deploy to Azure** from the Actions tab, or in Azure
portal open Container App `classcheck` -> Revisions and replicas -> **Create
new revision** (pulls the current `:latest` image).

## Troubleshooting

| Symptom | What to check |
| --- | --- |
| Container does not start | Container App logs, ingress target port `8000`, missing production environment variables in the log message, `SESSION`/secret values present |
| Image pull fails | The GHCR package is private and the Container App's registry credentials are missing or expired (`read:packages`), or the image tag is wrong; verify with a manual new revision |
| App restarts under load / 502 after a while | Memory: keep one gunicorn worker (models load once); raise Container App CPU/memory if needed |
| Database connection errors | Use the Supabase **pooler** URL with `sslmode=require`; verify the password is URL-encoded |
| Login works but email links go to localhost | Supabase **Site URL** and **Redirect URLs**; `APP_BASE_URL` and `SUPABASE_AUTH_REDIRECT_URL` must use `https://www.classcheck.me` |
| Login succeeds but the session does not stick | `COOKIE_SECURE=1` requires HTTPS; use the `https://` URL, not `http://` |
| Password reset says it is not configured | Set `APP_BASE_URL`, allowlist `/password-reset` in Supabase, and set `SUPABASE_AUTH_REDIRECT_URL` |
| Account deletion unavailable | Set `SUPABASE_SERVICE_ROLE_KEY` (optional feature) |
| Photo upload says OCR failed | The image must contain Tesseract; the provided Dockerfile installs `tesseract-ocr` and `tesseract-ocr-eng` |
| Deploy did not run after a build | It only runs for successful **push** builds on `main` in this repository, or via manual workflow dispatch |

## Run the same image locally

If Docker Desktop is installed:

```powershell
docker build -t classcheck .
docker run --rm --env-file .env -p 8000:8000 classcheck
```

Then open `http://localhost:8000`.

- `.env` must contain all the values the app needs (`SECRET_KEY`,
  `DETECTOR_SECRET_KEY`, `DATABASE_URL`, `SUPABASE_URL`, the Supabase anon key,
  `APP_BASE_URL`, `SUPABASE_AUTH_REDIRECT_URL`). Set `COOKIE_SECURE=0` for local
  `http://`.
- The build downloads both models, so the first build needs internet and can
  take several minutes. The image already contains them; runtime is offline.
- The container starts gunicorn with one worker and four threads, which matches
  the Azure setup.

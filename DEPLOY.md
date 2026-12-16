# Deploying ClassCheck to Azure App Service

This guide is written for a first deployment through the Azure portal. You do
not need to run any Azure command: everything is clicked in the portal. The
application image is built by GitHub Actions, so the only commands you run are
locally (or not at all).

What gets deployed:

- one Linux container with Python, CPU-only PyTorch, Tesseract and both detector
  models baked in;
- the image is published to GitHub Container Registry as
  `ghcr.io/<your-github-username>/classcheck:latest`;
- Azure App Service (Basic **B2**) runs it behind Azure's HTTPS;
- Supabase stays the database and the authentication provider.

The first build takes a while (it downloads PyTorch and both models). Later
builds reuse the GitHub Actions cache.

---

## 1. Pull the image from a private registry

This repository and its container package are **private**. Azure pulls the
image with registry credentials instead of relying on a public package:

1. Create a **classic** GitHub personal access token with only the
   `read:packages` scope. Note its expiry date and add a reminder to renew it
   before it lapses — when it expires, Azure can no longer pull new images.
2. In the Azure Web App container settings (step 3) enter registry
   `ghcr.io`, your GitHub username, and that token.
3. Only switch the package to **private** after Azure has the credentials,
   has restarted successfully with them, and the site is verified working
   (GitHub profile → **Packages** → `classcheck` → **Package settings** →
   **Change visibility**). Until then the pull may still work anonymously;
   switching too early would break it.

The `.dockerignore` file keeps `.env` and every other local file out of the
image, so the package itself contains no secrets.

## 2. Create the Web App in Azure

1. Sign in to the [Azure portal](https://portal.azure.com) with the account that
   has the "Azure for Students" subscription.
2. **Create a resource** → search for **Web App** → **Create**.
3. Fill in the **Basics** tab:
   - **Subscription**: `Azure for Students`.
   - **Resource group**: **Create new**, for example `classcheck-rg`.
   - **Name**: something unique, for example `classcheck-omar`. This becomes
     `https://classcheck-omar.azurewebsites.net`.
   - **Publish**: **Container**.
   - **Operating System**: **Linux**.
   - **Region**: a region allowed by the student subscription and close to your
     users (for example `West Europe`).
   - **Pricing plan**: **Basic B2** (2 vCPU, 3.5 GB RAM). The two models need
     roughly 1.5 GB, so B1 (1.75 GB) is risky; you can try B1 later after
     measuring memory (step 8).
4. Continue to the **Container** tab (or create the app and open
   **Deployment Center** → **Settings**).

## 3. Container settings

1. **Image Source**: **Other container registries**.
2. **Access type**: **Private**.
3. **Registry server**: `https://ghcr.io`.
4. **Username**: your GitHub username. **Password**: the classic
   `read:packages` token from step 1.
5. **Image and tag**: `<your-github-username>/classcheck:latest`
   (for example `omar512876/classcheck:latest`). The username must be lowercase.
6. Save, then open **Overview** → **Restart** to start pulling the image.
   Verify the site loads, and only then make the package private (step 1).

## 4. Environment variables (app settings)

Open **Settings** → **Environment variables** (older portals: **Configuration** →
**Application settings**) and add each row as a separate app setting. These
values are typed into the portal; never commit them to the repository.

| Name | Value |
| --- | --- |
| `WEBSITES_PORT` | `8000` |
| `WEBSITES_CONTAINER_START_TIME_LIMIT` | `600` |
| `APP_ENV` | `production` |
| `SECRET_KEY` | a long random value (see below) |
| `DETECTOR_SECRET_KEY` | a Fernet key (see below) |
| `DATABASE_URL` | Supabase **pooler** connection string, with `sslmode=require` |
| `SUPABASE_URL` | `https://<project-ref>.supabase.co` |
| `SUPABASE_ANON_KEY` | the Supabase anon/public key (or `SUPABASE_PUBLISHABLE_KEY`) |
| `APP_BASE_URL` | `https://<your-app-name>.azurewebsites.net` |
| `SUPABASE_AUTH_REDIRECT_URL` | `https://<your-app-name>.azurewebsites.net/login` |
| `COOKIE_SECURE` | `1` |
| `SUPABASE_SERVICE_ROLE_KEY` | optional: enables account deletion; keep it server-side |

Generate the two secrets locally (do not paste them into a file that is
committed):

```powershell
python -c "import secrets; print(secrets.token_hex(32))"
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

The first command is `SECRET_KEY`; the second is `DETECTOR_SECRET_KEY`.
`APP_ENV=production` makes the app refuse to start if a required variable is
missing, so a misconfigured container fails fast with a clear log message
instead of failing on the first request.

`DATABASE_URL` should be the Supabase **connection pooler** URL (Project
Settings → Database → Connection string → URI), with `sslmode=require`
appended. Do not use the direct connection string in a container platform.

## 5. General settings

Open **Settings** → **Configuration** → **General settings**:

- **Always On**: **On** (otherwise the app is unloaded and has to reload the
  models on the next request).
- **HTTPS Only**: **On**.
- **Minimum inbound TLS version**: **1.2**.
- **Health check path**: `/healthz`.

Save. The health check returns plain `ok` without touching the database or the
models.

## 6. Supabase URL configuration

Email confirmation and password-reset links must point at the deployed site.

1. Supabase dashboard → **Authentication** → **URL Configuration**.
2. **Site URL**: `https://<your-app-name>.azurewebsites.net`.
3. **Redirect URLs**: add
   - `https://<your-app-name>.azurewebsites.net/login`
   - `https://<your-app-name>.azurewebsites.net/password-reset`

Keep the localhost URLs as well if you still develop locally.

## 7. Logs and updates

**See the logs.** Web App → **Monitoring** → **Log stream**. This shows the
container output. On startup you should see the models loading, then gunicorn
listening on `0.0.0.0:8000`. If the container never starts, check
`WEBSITES_PORT` (must be `8000`) and `WEBSITES_CONTAINER_START_TIME_LIMIT`.

**Read startup problems.** Open **Deployment Center** → **Logs** to see image
pull and container start errors. A missing environment variable appears in the
log stream as `Missing required production environment variables: ...`.

**Update the app.** Push a commit to `main`, wait for the **Build and publish**
workflow in the GitHub **Actions** tab to finish, then in Azure open the Web App
and click **Restart** so it pulls the new `latest` image.

**First deployment.** After creating the Web App, the first workflow run must
finish and the registry credentials from step 1 must be saved, otherwise the
pull fails with an authentication or "manifest unknown" error.

**Actions minutes.** Private repositories have a limited pool of GitHub
Actions minutes. The Student Developer Pack plan raises that limit; keep an
eye on the Actions usage page if builds start being cancelled.

## 8. Memory check

1. Web App → **Monitoring** → **Metrics**.
2. Metric: **Memory working set**. Aggregation: **Max**. Watch it for a few
   days under normal use.
3. If it stays below about 60% of the plan, try **B1** (1.75 GB) to save cost.
   If the app restarts on its own under load, move up to **B3** or reduce the
   gunicorn threads (currently 4).
4. A memory restart usually appears as a restart in **Activity log** and a gap
   in the log stream. The app intentionally runs **one** gunicorn worker so the
   models are loaded once; do not raise the worker count.

## 9. Cost safety

1. **Cost Management + Billing** → **Budgets** → **Add**. Create a budget for
   the resource group with alerts at 50% and 80% of your credit.
2. Stopping the Web App does **not** stop the App Service **plan** from billing.
   When you are not demoing, scale the plan down or delete the plan (check
   Azure's current billing documentation before relying on this).
3. The student credit expires; note the expiry date.

## 10. Troubleshooting

| Symptom | What to check |
| --- | --- |
| Container does not start | `WEBSITES_PORT=8000`, log stream, `WEBSITES_CONTAINER_START_TIME_LIMIT=600`, image name/tag lowercase, registry credentials present and the `read:packages` token not expired |
| App restarts under load / 502 after a while | Memory: check **Memory working set**, move B2 → B3, keep one worker |
| Database connection errors | Use the Supabase **pooler** URL with `sslmode=require`; verify the password is URL-encoded |
| Login works but email links go to localhost | Supabase **Site URL** and **Redirect URLs** (step 6); `APP_BASE_URL` and `SUPABASE_AUTH_REDIRECT_URL` must use the Azure HTTPS URL |
| Login succeeds but the session does not stick | `COOKIE_SECURE=1` requires HTTPS; use the `https://` URL, not `http://` |
| Page works but styles or mascot are missing | The app must be served at the site root; check `/static/styles.css` in the browser and the log stream |
| Password reset says it is not configured | Set `APP_BASE_URL` and allowlist `/password-reset` in Supabase |
| Account deletion unavailable | Set `SUPABASE_SERVICE_ROLE_KEY` (optional feature) |
| Photo upload says OCR failed | The image must contain Tesseract; the provided Dockerfile installs `tesseract-ocr` and `tesseract-ocr-eng` |

## 11. Optional: custom domain

The GitHub Student Developer Pack includes a free domain from Name.com or
Namecheap.

1. Register the domain through the pack and point it at Azure (the provider
   gives you the DNS records; in Azure, Web App → **Custom domains** → **Add
   custom domain** shows the exact values).
2. Add the `CNAME` (or `A`/`TXT` for the root) records at the registrar.
3. In Azure, Web App → **Custom domains** → **Add custom domain** → verify.
4. Web App → **TLS/SSL settings** → **Create App Service Managed Certificate**
   (free) → bind it to the domain.
5. Update `APP_BASE_URL` and `SUPABASE_AUTH_REDIRECT_URL` to the new domain and
   add it to Supabase's Site URL and Redirect URLs.

---

## Run the same image locally

If Docker Desktop is installed:

```powershell
docker build -t classcheck .
docker run --rm --env-file .env -p 8000:8000 classcheck
```

Then open `http://localhost:8000`.

Notes:

- `.env` must contain all the values the app needs (`SECRET_KEY`,
  `DETECTOR_SECRET_KEY`, `DATABASE_URL`, `SUPABASE_URL`, the Supabase anon key,
  `APP_BASE_URL`, `SUPABASE_AUTH_REDIRECT_URL`). Set `COOKIE_SECURE=0` for local
  `http://`.
- The build downloads both models, so the first build needs internet and can
  take several minutes. The image already contains them; runtime is offline.
- The container starts gunicorn with one worker and four threads, which matches
  the Azure setup.

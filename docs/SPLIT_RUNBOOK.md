# Split runbook (owner only, historical)

> **Status (1 January 2027):** The split was done while this repository was
> private. ClassCheck is now a public repository under the PolyForm
> Noncommercial License 1.0.0 (see `LICENSE`), while the GHCR image package
> stays private and the Azure Container App pulls it with registry
> credentials. Keep this file as a record of the split; do not re-run steps 4
> or 5 now that the repository is public.

Do these in order. Nothing here is automated; each step is performed by the
owner in the browser. Stop and verify the site after each risky step before
continuing.

1. **Rotate exposed secrets (if any).** Open `docs/SECRET_SCAN.md`. The scan
   found only placeholders and fake test values, so no rotation is strictly
   required; rotate the Supabase service-role key / database password only if
   you have any doubt.
2. **Review the public repo locally.** Open `../ai-all-in-one-detector`,
   read its `README.md`, run its tests, and confirm
   `git ls-files` shows no `.env` and the brand-scan test passes.
3. **Azure registry credentials.** Follow `DEPLOY.md` step 1: create a
   classic GitHub token with only `read:packages`, note its expiry (set a
   renewal reminder), and enter registry `ghcr.io`, your username and the
   token in the Azure Web App container settings. Restart the app and
   **verify the live site works**.
4. **Make the package private.** Only now switch the GHCR package to
   private, restart Azure again, and verify the site. If the pull fails,
   switch the package back to public, fix the credentials, and retry.
5. **Make this repository private.** GitHub → Settings → Danger Zone →
   Change repository visibility. (Private repositories have limited Actions
   minutes; the Student Pack plan raises them.)
6. **Create the public repository.** On GitHub create
   `ai-all-in-one-detector` (if that name is taken, pick a close variant and
   update the README/docs), then in `../ai-all-in-one-detector` add it as
   `origin` and push the single `Initial public release` commit.
7. **Repository dressing.** Set the description (“Two AI-text detectors plus
   bring-your-own-AI and plugins, self-hosted”), add topics (for example
   `ai-detector`, `flask`, `distilbert`, `perplexity`), and confirm the MIT
   `LICENSE` file/badge shows correctly.

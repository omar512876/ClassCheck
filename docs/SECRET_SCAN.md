# Secret scan (git history)

Method: `gitleaks` is not installed on the development machine, so the full
history (`git log --all -p`) was scanned with patterns for JWT-like strings
(`eyJ...`), `sk-` style keys, credential-bearing Postgres URLs,
`SECRET_KEY=` / Supabase key assignments, private key blocks, AWS access key
ids and generic `api_key` assignments. Only file, commit, type and hit counts
are recorded here — never a matched value. `.env`-style files ever added were
listed separately (names only).

## Findings

| File | Type | Hits | Commits | Classification |
|---|---|---|---|---|
| `.env.example` | `SECRET_KEY` assignment | 1 | `de1089ae2b6d` | Placeholder text only (the current file ships empty values). |
| `.env.example` | Supabase key assignment | 1 | `de1089ae2b6d` | Placeholder (`YOUR_...` values / project-ref URL). |
| `.github/workflows/build.yml` | Postgres URL with password | 2 | `4c48125ba74d`, `5cc7e1a064b8` | Fake CI values (`user:pass@db.example.com`). |
| `tests/test_api_detectors.py` | Postgres URL with password | 1 | `2c840de198fc` | Fake test fixture URL. |
| `tests/test_deploy.py` | Postgres URL with password | 1 | `4c48125ba74d` | Fake test fixture URL. |

- `.env` files ever added: **none**.
- No JWT-shaped, `sk-`-shaped, private-key or AWS-shaped material was found
  anywhere in the history.

## Values to rotate

**None.** Every hit is a documented placeholder or a fake test/CI value, so
there is nothing exposed to rotate from this scan. As a precaution the owner
may still rotate the Supabase service-role key and the database password on
their normal schedule, but the scan found no evidence they were ever
committed.

A `.gitleaks.toml` (default rules, test/example paths allowlisted) and a
gitleaks CI job now guard future pushes and pull requests.

## Pre-public re-scan (1 January 2027)

Before changing repository visibility, every blob reachable from all local
refs (156 paths, 137 text blobs) was scanned again for JWT-shaped strings,
`sk-`/`sk_live`-style keys, private key blocks, AWS access key ids, GitHub and
Slack tokens, credential-bearing Postgres URLs and generic secret assignments.
No suspicious values were found. The only env/key-like path ever tracked is
`.env.example`; no `.env`, `.pem`, `.key` or credential file has ever been
committed. After the repository became public, GitHub secret scanning and
push protection were confirmed enabled, along with Dependabot alerts/security
updates and private vulnerability reporting.

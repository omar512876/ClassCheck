# Editions: inventory and deviation log

This repository holds the flagship **ClassCheck** product. A lean public
edition, **AI All-in-One Detector**, is built from this codebase in a sibling
directory. The two stay as close as possible so fixes can be carried over;
every deliberate difference is listed under *Deviations* below.

## Inventory (every tracked file)

| File | Class | Notes |
|---|---|---|
| `.dockerignore` | Core | Keeps secrets/local files out of the image. |
| `.env.example` | Core | Documented environment placeholders. |
| `.github/copilot-instructions.md` | Private-only | Agent instructions (private only). |
| `.github/workflows/build.yml` | Private-only | Private CI + image publish (public ci.yml never pushes). |
| `.gitignore` | Core | Standard ignores. |
| `.gitleaks.toml` | Private-only | Split/housekeeping documentation. |
| `.vscode/settings.json` | Private-only | Local editor settings. |
| `DEPLOY.md` | Private-only | Azure deployment guide naming the live site. |
| `Dockerfile` | Core | Container build (public drops Tesseract when OCR is removed). |
| `LICENSE` | Diverges | MIT text in public; PolyForm Noncommercial 1.0.0 with name/logo clause here (see NOTICE.md). |
| `NOTICE.md` | Private-only | Split/housekeeping documentation. |
| `README.md` | Private-only | Private product README (public one is rewritten). |
| `analysis_runs.py` | Private-only | Versioned analysis runs for stored submissions. |
| `api_detectors.py` | Core | Custom-detector transport/validation patterns reused by the public LLM judge. |
| `app.py` | Private-only | Monolith: core analyze routes plus teacher/classroom/assignment/report routes (split in public). |
| `assignments.py` | Private-only | Assignments blueprint incl. OCR capture flow. |
| `detector_settings.py` | Private-only | Per-teacher custom detector settings blueprint. |
| `detectors/__init__.py` | Core | Package marker. |
| `detectors/base.py` | Core | Shared detector result format. |
| `detectors/bert_classifier.py` | Core | DistilBERT detector (both editions). |
| `detectors/perplexity.py` | Core | GPT-2 perplexity detector (both editions). |
| `docs/SECRET_SCAN.md` | Private-only | Split/housekeeping documentation. |
| `docs/SPLIT_RUNBOOK.md` | Private-only | Split/housekeeping documentation. |
| `docs/images/login.png` | Private-only | README screenshot. |
| `docs/images/quick-check.png` | Private-only | README screenshot. |
| `helpers.py` | Core | DB helpers, login guard, error responses (core; DB only used by gated_auth). |
| `i18n.py` | Core | Translations for all pages (public strips private-only keys). |
| `images.py` | Private-only | Photo upload validation/OCR staging. |
| `migrations/001_assignments.sql` | Private-only | Assignments schema. |
| `migrations/002_api_detectors.sql` | Private-only | Custom detector tables. |
| `migrations/002_temporary_ocr.sql` | Private-only | Temporary OCR schema. |
| `migrations/003_reports.sql` | Private-only | Reports schema. |
| `migrations/004_onboarding_appearance.sql` | Private-only | Onboarding flag (public needs no DB). |
| `ocr.py` | Private-only | Tesseract OCR pipeline. |
| `reporting.py` | Private-only | Report queries. |
| `reports.py` | Private-only | Monthly review blueprint. |
| `requirements.txt` | Core | Dependencies (public drops OCR-only ones). |
| `rollups.py` | Private-only | Report rollups cache. |
| `scoring.py` | Core | Summary, bands and chunking shared by both editions. |
| `scripts/backfill_analysis_runs.py` | Private-only | Operator script for stored runs. |
| `scripts/seed_demo_reports.py` | Private-only | Demo seed script. |
| `static/img/favicon.svg` | Private-only | Private apple favicon (public gets its own). |
| `static/img/logo-mark.svg` | Private-only | Private logo mark. |
| `static/img/logo.svg` | Private-only | Private logo asset. |
| `static/img/mascot-caution.svg` | Private-only | Checky mascot asset. |
| `static/img/mascot-thinking.svg` | Private-only | Checky mascot asset. |
| `static/img/mascot.svg` | Private-only | Checky mascot asset. |
| `static/js/forms.js` | Core | Form enhancements (confirm dialogs, banner ack). |
| `static/js/motion.js` | Core | Reveal/meter motion kept in both editions. |
| `static/js/reports.js` | Private-only | Reports page behaviour. |
| `static/styles.css` | Core | All styles; token values differ per edition. |
| `supabase_auth.py` | Gate (auth) | Supabase Auth client; optional in the public edition. |
| `templates/BRAND_GUIDE.md` | Private-only | Brand guide (private only). |
| `templates/PAGE_DESIGN_GUIDE.md` | Private-only | Design guide (private only). |
| `templates/_components.html` | Core | Verdict, detector rows, how-to-read macros. |
| `templates/_mascot.html` | Private-only (kept stub in public) | Mascot macros; public keeps signatures rendering nothing. |
| `templates/about.html` | Core | About the scores / limits page (both editions). |
| `templates/add_classroom.html` | Private-only | Add classroom form. |
| `templates/add_students.html` | Private-only | Add students form. |
| `templates/analyze.html` | Core | Scan form (public drops the custom-detector picker). |
| `templates/apology.html` | Core | Error pages. |
| `templates/assignment_detail.html` | Private-only | Assignment detail/OCR review. |
| `templates/assignment_new.html` | Private-only | New assignment form. |
| `templates/assignment_report.html` | Private-only | Per-assignment report. |
| `templates/assignments.html` | Private-only | Assignments list. |
| `templates/capture.html` | Private-only | Photo capture upload. |
| `templates/classroom_detail.html` | Private-only | Classroom page. |
| `templates/dashboard.html` | Private-only | Classrooms home. |
| `templates/detector_edit.html` | Private-only | Custom detector edit form. |
| `templates/detector_settings.html` | Private-only | Custom detectors list. |
| `templates/forgot_password.html` | Gate (auth) | Logged-out password reset request. |
| `templates/layout.html` | Core | Shell, nav, footer (brand differs per edition). |
| `templates/login.html` | Gate (auth) | Login page. |
| `templates/password_reset.html` | Gate (auth) | Complete password reset. |
| `templates/profile.html` | Gate (auth) | Account page (appearance, language, danger zone). |
| `templates/register.html` | Gate (auth) | Register page. |
| `templates/report_frozen.html` | Private-only | Shared frozen report. |
| `templates/reports.html` | Private-only | Class report grid. |
| `templates/reports_index.html` | Private-only | Monthly review index. |
| `templates/resend.html` | Gate (auth) | Resend confirmation page. |
| `templates/results.html` | Core | Results page with the accuracy note. |
| `templates/student_report.html` | Private-only | Per-student report. |
| `templates/welcome.html` | Gate (auth) | First-login appearance onboarding. |
| `tests/test_accuracy_notice.py` | Core | Notice placement/open-state tests. |
| `tests/test_analyze_results.py` | Core | Analyze/results flow tests. |
| `tests/test_api_detectors.py` | Core | API detector transport tests. |
| `tests/test_assignments.py` | Private-only | Assignments/OCR tests. |
| `tests/test_auth_email_flows.py` | Gate (auth) | Forgot/resend flow tests. |
| `tests/test_brand.py` | Private-only | Private brand/mascot tests. |
| `tests/test_classroom_detail.py` | Private-only | Classroom tests. |
| `tests/test_deploy.py` | Core | Docker/CI contract tests (adapted per edition). |
| `tests/test_detector_settings.py` | Private-only | Custom detector settings tests. |
| `tests/test_frontend_templates.py` | Core | Template contract tests (adapted per edition). |
| `tests/test_helpers_auth.py` | Core | Auth error-response tests (gate). |
| `tests/test_i18n_password.py` | Gate (auth) | Language + password-policy tests. |
| `tests/test_motion.py` | Core | Motion classes still exist in both editions. |
| `tests/test_ocr.py` | Private-only | OCR tests. |
| `tests/test_onboarding.py` | Gate (auth) | Onboarding tests. |
| `tests/test_profile.py` | Gate (auth) | Profile route tests. |
| `tests/test_reports.py` | Private-only | Reports tests. |
| `tests/test_results_template.py` | Core | Results template tests. |
| `tests/test_scoring.py` | Core | Scoring unit tests. |
| `tests/test_security_controls.py` | Gate (auth) | Login/session security tests. |
| `tests/test_supabase_auth.py` | Core | Supabase client tests (gate). |
| `warm_models.py` | Core | Pre-downloads both models for the Docker image. |

## Deviations (public edition vs this repo)

Generated from the actual file diff: 55 removed, 26 modified, 10 added in the public edition.

### Removed in the public edition

| File | Reason |
|---|---|
| `.github/copilot-instructions.md` | Private-only feature/module. |
| `.github/workflows/build.yml` | Private-only feature/module. |
| `.gitleaks.toml` | Private-only documentation/config. |
| `.vscode/settings.json` | Private-only feature/module. |
| `DEPLOY.md` | Private-only documentation/config. |
| `NOTICE.md` | Private-only documentation/config. |
| `analysis_runs.py` | Private-only feature/module. |
| `assignments.py` | Private-only feature/module. |
| `detector_settings.py` | Private-only feature/module. |
| `docs/EDITIONS.md` | Private-only documentation/config. |
| `docs/SECRET_SCAN.md` | Private-only documentation/config. |
| `docs/SPLIT_RUNBOOK.md` | Private-only documentation/config. |
| `docs/images/login.png` | Private-only documentation/config. |
| `docs/images/quick-check.png` | Private-only documentation/config. |
| `images.py` | Private-only feature/module. |
| `migrations/001_assignments.sql` | Private database schema; the public edition needs no database. |
| `migrations/002_api_detectors.sql` | Private database schema; the public edition needs no database. |
| `migrations/002_temporary_ocr.sql` | Private database schema; the public edition needs no database. |
| `migrations/003_reports.sql` | Private database schema; the public edition needs no database. |
| `migrations/004_onboarding_appearance.sql` | Private database schema; the public edition needs no database. |
| `ocr.py` | Private-only feature/module. |
| `reporting.py` | Private-only feature/module. |
| `reports.py` | Private-only feature/module. |
| `rollups.py` | Private-only feature/module. |
| `scripts/backfill_analysis_runs.py` | Private-only feature/module. |
| `scripts/seed_demo_reports.py` | Private-only feature/module. |
| `static/img/logo-mark.svg` | Private brand/mascot asset. |
| `static/img/logo.svg` | Private brand/mascot asset. |
| `static/img/mascot-caution.svg` | Private brand/mascot asset. |
| `static/img/mascot-thinking.svg` | Private brand/mascot asset. |
| `static/img/mascot.svg` | Private brand/mascot asset. |
| `static/js/reports.js` | Private-only feature/module. |
| `templates/BRAND_GUIDE.md` | Template for a removed private feature. |
| `templates/PAGE_DESIGN_GUIDE.md` | Template for a removed private feature. |
| `templates/add_classroom.html` | Template for a removed private feature. |
| `templates/add_students.html` | Template for a removed private feature. |
| `templates/assignment_detail.html` | Template for a removed private feature. |
| `templates/assignment_new.html` | Template for a removed private feature. |
| `templates/assignment_report.html` | Template for a removed private feature. |
| `templates/assignments.html` | Template for a removed private feature. |
| `templates/capture.html` | Template for a removed private feature. |
| `templates/classroom_detail.html` | Template for a removed private feature. |
| `templates/dashboard.html` | Template for a removed private feature. |
| `templates/detector_edit.html` | Template for a removed private feature. |
| `templates/detector_settings.html` | Template for a removed private feature. |
| `templates/report_frozen.html` | Template for a removed private feature. |
| `templates/reports.html` | Template for a removed private feature. |
| `templates/reports_index.html` | Template for a removed private feature. |
| `templates/student_report.html` | Template for a removed private feature. |
| `tests/test_assignments.py` | Tests for a removed private feature. |
| `tests/test_brand.py` | Tests for a removed private feature. |
| `tests/test_classroom_detail.py` | Tests for a removed private feature. |
| `tests/test_detector_settings.py` | Tests for a removed private feature. |
| `tests/test_ocr.py` | Tests for a removed private feature. |
| `tests/test_reports.py` | Tests for a removed private feature. |

### Modified in the public edition

| File | Reason |
|---|---|
| `.env.example` | Placeholders for LLM judge, plugin flag and optional-auth variables; no private values. |
| `Dockerfile` | Tesseract packages removed (no OCR pipeline). |
| `LICENSE` | Restored MIT text (this edition uses PolyForm Noncommercial with a name/logo clause; see NOTICE.md). |
| `README.md` | Rewritten for developers (quick start, BYO AI, plugins, limitations). |
| `app.py` | Classroom/assignment/report routes removed; analyze gated on optional auth; judge and plugins wired into DETECTORS; `python app.py` entry point; production-env check reduced to SECRET_KEY. |
| `i18n.py` | Private-only keys stripped; brand/teacher wording neutralised; analyze.tagline added. |
| `requirements.txt` | Pillow and pytesseract removed (nothing in the public edition imports them). |
| `scoring.py` | Verdict wording neutralised (student -> author). |
| `static/img/favicon.svg` | Replaced with the two-rings public favicon. |
| `static/js/forms.js` | Private notice-banner code removed; confirmation dialogs kept. |
| `static/styles.css` | Plain Lab tokens (light and dark), --radius/--shadow tokens; hand-drawn radius, hard shadows, rotations, paper texture and mascot animation removed; .hl is plain bold. |
| `templates/_components.html` | Detector notes (judge/plugin reasons) are rendered. |
| `templates/_mascot.html` | Stub: macro signatures kept, mascot renders nothing; empty_state without artwork. |
| `templates/analyze.html` | Custom-detector picker and private first-use banner removed; home tagline added. |
| `templates/layout.html` | Web fonts removed; two-rings mark + wordmark; nav reduced to the check page (login/register only when auth is enabled); footer signature line. |
| `templates/profile.html` | Custom-detector settings section removed. |
| `templates/results.html` | Separate custom-detector rows removed (judge/plugins appear as regular results). |
| `tests/test_accuracy_notice.py` | Adapted to removed features, the public brand and optional auth. |
| `tests/test_analyze_results.py` | Adapted to removed features, the public brand and optional auth. |
| `tests/test_deploy.py` | Adapted to removed features, the public brand and optional auth. |
| `tests/test_frontend_templates.py` | Adapted to removed features, the public brand and optional auth. |
| `tests/test_helpers_auth.py` | Adapted to removed features, the public brand and optional auth. |
| `tests/test_motion.py` | Adapted to removed features, the public brand and optional auth. |
| `tests/test_onboarding.py` | Adapted to removed features, the public brand and optional auth. |
| `tests/test_profile.py` | Adapted to removed features, the public brand and optional auth. |
| `tests/test_security_controls.py` | Adapted to removed features, the public brand and optional auth. |

### Added in the public edition

| File | Reason |
|---|---|
| `.github/workflows/ci.yml` | New: test + Docker build CI (never pushes). |
| `detectors/llm_judge.py` | New: environment-configured LLM judge detector (experimental). |
| `docs/self-hosting.md` | New: generic self-hosting notes. |
| `plugin_loader.py` | New: local plugin discovery and result adapter. |
| `plugins/example_plugin.py` | New: example plugin. |
| `static/img/mark.svg` | New: two-rings public mark. |
| `templates/DESIGN_GUIDE.md` | New: Plain Lab style guide. |
| `tests/test_llm_judge.py` | New: mocked-HTTP tests for the LLM judge. |
| `tests/test_no_private_brand.py` | New: forbidden-strings scan for private brand leakage. |
| `tests/test_plugins.py` | New: plugin discovery tests (valid/invalid/crashing). |

import os
import re
import threading
import time
from datetime import timedelta
import uuid
from dotenv import load_dotenv

from flask import Flask, Response, flash, g, render_template, redirect, abort, request, session
from flask_wtf.csrf import CSRFProtect
from werkzeug.middleware.proxy_fix import ProxyFix
import psycopg2

import i18n
from helpers import query, execute_many, login_required, apology, auth_error_response
import scoring
import legal_content
from datetime import datetime, timezone
from assignments import bp as assignments_bp
from api_detectors import ApiDetector, allow_teacher_call, parse_detector_url, validate_secret_key
from detector_settings import bp as detector_settings_bp
from images import MAX_FILE_BYTES, MAX_PAGES_PER_STUDENT, cleanup_legacy_uploads
from reports import bp as reports_bp
from room import bp as room_bp
from pwa import bp as pwa_bp
from supabase_auth import (
    SupabaseAuthError,
    auth_request,
    delete_auth_user,
    update_auth_user,
)
from detectors.perplexity import Perplexity
from detectors.bert_classifier import DistilBertDetector

# reads .env and loads it into your program's environment variables.
load_dotenv()
validate_secret_key()

REQUIRED_PRODUCTION_ENV = ("SECRET_KEY", "DATABASE_URL", "SUPABASE_URL")


def validate_production_env():
    """Fail at startup, not on the first request, when a container is misconfigured."""
    if os.environ.get("APP_ENV", "").strip().lower() != "production":
        return
    missing = [
        name for name in REQUIRED_PRODUCTION_ENV
        if not os.environ.get(name, "").strip()
    ]
    if not (
        os.environ.get("SUPABASE_ANON_KEY", "").strip()
        or os.environ.get("SUPABASE_PUBLISHABLE_KEY", "").strip()
    ):
        missing.append("SUPABASE_ANON_KEY or SUPABASE_PUBLISHABLE_KEY")
    if missing:
        raise RuntimeError(
            "Missing required production environment variables: " + ", ".join(missing)
        )


validate_production_env()

app = Flask(__name__)
app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)
secret_key = os.environ.get("SECRET_KEY", "")
if len(secret_key.encode("utf-8")) < 32:
    raise RuntimeError(
        "Set SECRET_KEY to at least 32 bytes of cryptographically random data."
    )
app.secret_key = secret_key

app.config["DEBUG"] = False
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"


def env_flag(name):
    """Read a boolean environment variable; empty/unset means False."""
    return os.environ.get(name, "").strip().lower() in {"1", "true", "yes", "on"}


# Azure terminates HTTPS; COOKIE_SECURE=1 keeps local http development working.
# Production always uses Secure cookies, even if COOKIE_SECURE was forgotten.
app.config["SESSION_COOKIE_SECURE"] = env_flag("COOKIE_SECURE") or (
    os.environ.get("APP_ENV", "").strip().lower() == "production"
)
# A stolen session cookie must not work forever: cap its lifetime.
app.config["PERMANENT_SESSION_LIFETIME"] = timedelta(hours=12)
app.config["APP_BASE_URL"] = os.environ.get("APP_BASE_URL", "").strip().rstrip("/")
# Uploads need room for the maximum page batch plus multipart overhead; each image
# has its own 5 MB limit. Plain text/JSON requests are capped at 1 MB below.
app.config["MAX_CONTENT_LENGTH"] = MAX_PAGES_PER_STUDENT * MAX_FILE_BYTES + 1024 * 1024
MAX_TEXT_BODY_BYTES = 1024 * 1024
cleanup_legacy_uploads(os.path.join(app.instance_path, "uploads"))


@app.before_request
def limit_text_request_body():
    """Protect memory and time: only photo uploads may send more than 1 MB."""
    if (
        request.mimetype != "multipart/form-data"
        and (request.content_length or 0) > MAX_TEXT_BODY_BYTES
    ):
        abort(413)


CSRFProtect(app)


@app.context_processor
def inject_language():
    lang = i18n.get_current_language()
    return {"current_lang": lang, "is_rtl": i18n.is_rtl(lang)}


# Appearance preferences (font + color palette), stored in cookies like the
# language. "default" is always the original ClassCheck look; the other
# values are applied via data-font / data-palette in layout.html + styles.css.
APPEARANCE_PALETTES = ("default", "ocean", "forest", "grape")
APPEARANCE_FONTS = ("default", "serif", "sans", "readable")
APPEARANCE_COOKIE_MAX_AGE = 60 * 60 * 24 * 365


def _appearance_choice(param, allowed):
    requested = request.args.get(param)
    if requested in allowed:
        return requested
    from_cookie = request.cookies.get(f"classcheck_{param}")
    return from_cookie if from_cookie in allowed else "default"


@app.before_request
def select_appearance():
    g.palette = _appearance_choice("palette", APPEARANCE_PALETTES)
    g.font = _appearance_choice("font", APPEARANCE_FONTS)


ONBOARDING_EXEMPT_ENDPOINTS = {
    "welcome", "logout", "static", "legal_page", "security_txt",
    # PWA shell assets must load even mid-onboarding (install/offline).
    "pwa.manifest", "pwa.service_worker", "pwa.offline", "pwa.icon",
}


@app.before_request
def require_appearance_onboarding():
    """Keep a newly verified account on the welcome step until it is completed."""
    if not session.get("needs_appearance_onboarding"):
        return None
    if not session.get("user_id"):
        session.pop("needs_appearance_onboarding", None)
        return None
    if request.endpoint in ONBOARDING_EXEMPT_ENDPOINTS:
        return None
    return redirect("/welcome")


def _set_appearance_cookies(response, palette, font):
    response.set_cookie(
        "classcheck_palette", palette,
        max_age=APPEARANCE_COOKIE_MAX_AGE, path="/", samesite="Lax",
    )
    response.set_cookie(
        "classcheck_font", font,
        max_age=APPEARANCE_COOKIE_MAX_AGE, path="/", samesite="Lax",
    )
    return response


def _appearance_onboarded(teacher_id):
    rows = query(
        "SELECT appearance_onboarded FROM teachers WHERE id = %s",
        (teacher_id,),
    )
    return bool(rows and rows[0].get("appearance_onboarded"))


@app.context_processor
def inject_appearance():
    return {
        "current_palette": getattr(g, "palette", "default"),
        "current_font": getattr(g, "font", "default"),
        "appearance_palettes": APPEARANCE_PALETTES,
        "appearance_fonts": APPEARANCE_FONTS,
    }


# t must be a Jinja global (not only a context processor) so macros imported
# from other templates, e.g. _components.html, can call it. i18n.t resolves
# the language per request via flask.g, so a static global is safe.
app.jinja_env.globals["t"] = i18n.t
app.jinja_env.globals["format_date"] = i18n.format_date


@app.before_request
def select_language():
    g.lang = i18n.get_current_language()


@app.after_request
def set_security_headers(response):
    """Baseline browser hardening on every response."""
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "same-origin")
    response.headers.setdefault(
        "Permissions-Policy", "camera=(self), microphone=(), geolocation=()"
    )
    if request.is_secure:
        response.headers.setdefault(
            "Strict-Transport-Security", "max-age=31536000; includeSubDomains"
        )
    # Student data and signed-in pages must never sit in a shared-browser cache.
    if session.get("user_id") or request.endpoint == "reports.snapshot":
        response.headers.setdefault("Cache-Control", "no-store")
    return response


@app.after_request
def remember_language(response):
    requested = i18n.normalize_language(request.args.get("lang"))
    if requested:
        response.set_cookie(
            i18n.LANGUAGE_COOKIE, requested,
            max_age=i18n.LANGUAGE_COOKIE_MAX_AGE, path="/", samesite="Lax",
        )
    return response

# Pragmatic email pattern: local part, "@", domain with at least one dot
EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}$")
SUPABASE_AUTH_PASSWORD_MARKER = "!supabase-auth-managed!"

PASSWORD_MIN_LENGTH = 8


def password_validation_error(password):
    """Return the i18n key for the first unmet password rule, else None.

    Rules: at least 8 characters, one uppercase letter, one lowercase
    letter, one digit and one symbol.
    """
    password = password or ""
    if len(password) < PASSWORD_MIN_LENGTH:
        return "password.too_short"
    if not any(c.isupper() for c in password):
        return "password.no_uppercase"
    if not any(c.islower() for c in password):
        return "password.no_lowercase"
    if not any(c.isdigit() for c in password):
        return "password.no_digit"
    if not any(not c.isalnum() and not c.isspace() for c in password):
        return "password.no_symbol"
    return None


def _password_error_message(password):
    key = password_validation_error(password)
    return i18n.t(key) if key else None

DETECTORS = [Perplexity(), DistilBertDetector()]
app.config["DETECTORS"] = DETECTORS  # used by the assignments blueprint
app.register_blueprint(assignments_bp)
app.register_blueprint(detector_settings_bp)
app.register_blueprint(reports_bp)
app.register_blueprint(room_bp)
app.register_blueprint(pwa_bp)
MAX_CHARS = 30000
MAX_STUDENTS_PER_BATCH = 200
MAX_NAME_LENGTH = 100


@app.route("/about")
def about():
    """Explain the scores, their limits and responsible use. No login needed."""
    return render_template("about.html")


@app.route("/privacy")
@app.route("/terms")
@app.route("/cookies")
@app.route("/accessibility")
def legal_page():
    """Public policy pages; text lives in legal_content.py, versioned there."""
    slug = request.path.strip("/")
    title, sections = legal_content.PAGES[slug]
    return render_template(
        "legal.html",
        page_title=title,
        sections=sections(),
        policy_version=legal_content.POLICY_VERSION,
        policy_updated=legal_content.POLICY_UPDATED,
    )


@app.route("/.well-known/security.txt")
def security_txt():
    """Responsible-disclosure contact (RFC 9116)."""
    body = (
        f"Contact: mailto:{legal_content.contact_email()}\n"
        "Preferred-Languages: en, fr, ar\n"
        f"Policy: {app.config['APP_BASE_URL']}/privacy\n"
    )
    return Response(body, mimetype="text/plain")


@app.route("/healthz")
def healthz():
    """Liveness probe for the container platform: no login, database or models."""
    return "ok", 200, {"Content-Type": "text/plain; charset=utf-8"}


DB_HEALTHZ_CACHE_SECONDS = 30
_db_healthz_lock = threading.Lock()
_db_healthz_ok_until = 0.0


@app.route("/db-healthz")
def db_healthz():
    """Keep-alive probe: one real database query, no login, no data returned.

    Supabase's free-plan pause rule counts user database activity, not page
    loads, so the daily keep-alive check hits this instead of /login.
    Kept separate from /healthz so a database outage never fails the
    container liveness probe. Successful checks are cached briefly so a
    public flood cannot open one database connection per request.
    """
    global _db_healthz_ok_until
    with _db_healthz_lock:
        if time.monotonic() < _db_healthz_ok_until:
            return "ok", 200, {"Content-Type": "text/plain; charset=utf-8"}
        try:
            query("SELECT 1")
        except Exception:
            return "db unavailable", 503, {"Content-Type": "text/plain; charset=utf-8"}
        _db_healthz_ok_until = time.monotonic() + DB_HEALTHZ_CACHE_SECONDS
    return "ok", 200, {"Content-Type": "text/plain; charset=utf-8"}


@app.errorhandler(413)
def too_large(_error):
    return apology(i18n.t("errors.413"), 413)


@app.errorhandler(404)
def not_found(_error):
    return apology(i18n.t("errors.404"), 404)


@app.errorhandler(500)
def internal_error(_error):
    return apology(i18n.t("errors.500"), 500)


def parse_names(raw):
    """One name per line -> cleaned, de-duplicated (case-insensitive) list."""
    seen, names = set(), []
    for line in (raw or "").splitlines():
        name = " ".join(line.split())
        key = name.casefold()
        if name and key not in seen:
            seen.add(key)
            names.append(name)
    return names


def get_or_create_teacher_id(user):
    user_id = user.get("id")
    try:
        supabase_user_id = str(uuid.UUID(user_id))
    except (AttributeError, TypeError, ValueError):
        return None

    email = user.get("email")
    if not isinstance(email, str) or not email.strip():
        return None
    email = email.strip().lower()

    metadata = user.get("user_metadata")
    metadata = metadata if isinstance(metadata, dict) else {}
    name = metadata.get("name")
    name = name.strip() if isinstance(name, str) else ""
    insert_name = name or email.split("@", 1)[0]

    # password_hash is a legacy NOT NULL column; it is no longer used for authentication.
    rows = query(
        """
        INSERT INTO teachers (supabase_user_id, email, name, password_hash)
        VALUES (%s, %s, %s, %s)
        ON CONFLICT (supabase_user_id) DO UPDATE
        SET name = COALESCE(%s, teachers.name)
        RETURNING id
        """,
        (supabase_user_id, email, insert_name, SUPABASE_AUTH_PASSWORD_MARKER, name or None),
    )
    return rows[0]["id"] if rows else None



@app.route("/")
@login_required
def dashboard():
    classrooms = query("""
        SELECT c.id, c.name, c.school_year, COUNT(s.id) AS student_count
        FROM classrooms c
        LEFT JOIN students s ON s.classroom_id = c.id
        WHERE c.teacher_id = %s
        GROUP BY c.id
        ORDER BY c.created_at DESC
    """, (session["user_id"],))
    return render_template("dashboard.html", classrooms=classrooms)

@app.route("/classrooms/add", methods=["GET", "POST"])
@login_required
def add_classroom():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        school_year = request.form.get("school_year", "").strip()

        if not name:
            flash(i18n.t("msg.classroom_name_required"))
            return render_template("add_classroom.html"), 400

        query(
            "INSERT INTO classrooms (teacher_id, name, school_year) VALUES (%s, %s, %s)",
            (session["user_id"], name, school_year or None),
            fetch=False,
        )
        return redirect("/")

    return render_template("add_classroom.html")

def get_owned_classroom_or_404(classroom_id):
    rows = query(
        "SELECT * FROM classrooms WHERE id = %s AND teacher_id = %s",
        (classroom_id, session["user_id"]),
    )
    if not rows:
        abort(404)
    return rows[0]


@app.route("/classrooms/<int:classroom_id>")
@login_required
def classroom_detail(classroom_id):
    classroom = get_owned_classroom_or_404(classroom_id)
    students = query(
        "SELECT id, name FROM students WHERE classroom_id = %s ORDER BY name, id",
        (classroom_id,),
    )
    return render_template("classroom_detail.html", classroom=classroom, students=students)


@app.route("/classrooms/<int:classroom_id>/students/add", methods=["GET", "POST"])
@login_required
def add_students(classroom_id):
    classroom = get_owned_classroom_or_404(classroom_id)

    if request.method == "POST":
        names = parse_names(request.form.get("names", ""))

        error = None
        if not names:
            error = "Enter at least one student name."
        elif len(names) > MAX_STUDENTS_PER_BATCH:
            error = f"Add at most {MAX_STUDENTS_PER_BATCH} students at a time."
        elif any(len(n) > MAX_NAME_LENGTH for n in names):
            error = f"Each name can be at most {MAX_NAME_LENGTH} characters."
        if error:
            flash(error)
            return render_template("add_students.html", classroom=classroom), 400

        existing = {
            row["name"].casefold()
            for row in query("SELECT name FROM students WHERE classroom_id = %s", (classroom_id,))
        }
        new_names = [n for n in names if n.casefold() not in existing]
        skipped = len(names) - len(new_names)
        if not new_names:
            flash(i18n.t("msg.students_already_in"))
            return render_template("add_students.html", classroom=classroom), 400

        placeholders = ", ".join(["(%s, %s)"] * len(new_names))
        params = [value for n in new_names for value in (classroom_id, n)]
        query(
            f"INSERT INTO students (classroom_id, name) VALUES {placeholders}",
            params,
            fetch=False,
        )
        message = f"Added {len(new_names)} student{'s' if len(new_names) != 1 else ''} to {classroom['name']}."
        if skipped:
            message += f" Skipped {skipped} already in the class."
        flash(message)
        return redirect("/")

    return render_template("add_students.html", classroom=classroom)


@app.route("/analyze", methods=["GET", "POST"])
@login_required
def analyze():
    """Quick check. Standalone: nothing is saved and nothing is tied to a classroom or student."""
    custom_detectors = query(
        """
        SELECT id, name, url, enabled, description, auth_type, auth_header_name,
               secret_encrypted, request_format, text_field, extra_body, score_path,
               score_scale, invert, max_chars, timeout_s
        FROM custom_detectors
        WHERE teacher_id = %s AND enabled = TRUE
        ORDER BY created_at DESC, id DESC
        """,
        (session["user_id"],),
    )
    for detector in custom_detectors:
        try:
            _parsed, host, _port, _local = parse_detector_url(detector["url"])
        except ValueError:
            host = "invalid host"
        detector["host"] = host

    if request.method == "POST":
        input_text = (request.form.get("input_text") or "").strip()
        if not input_text:
            return apology(i18n.t("analyze.empty_text"))
        if len(input_text) > MAX_CHARS:
            return apology(i18n.t("analyze.too_long", max=MAX_CHARS))

        results, truncated = scoring.run_detectors(DETECTORS, input_text)
        selected_ids = request.form.getlist("custom_detector_ids")
        if any(
            not identifier.isascii()
            or not identifier.isdecimal()
            or len(identifier) > 19
            for identifier in selected_ids
        ):
            return apology(i18n.t("analyze.choose_detectors"))
        requested_ids = [int(identifier) for identifier in selected_ids]
        if any(identifier < 1 or identifier > 9223372036854775807 for identifier in requested_ids):
            return apology(i18n.t("analyze.choose_detectors"))
        if len(set(requested_ids)) != len(requested_ids):
            return apology(i18n.t("analyze.choose_detectors"))
        custom_results = []
        if requested_ids:
            selected = query(
                """
                SELECT id, name, description, url, auth_type, auth_header_name,
                       secret_encrypted, request_format, text_field, extra_body,
                       score_path, score_scale, invert, max_chars, timeout_s
                FROM custom_detectors
                WHERE teacher_id = %s AND enabled = TRUE AND id = ANY(%s)
                """,
                (session["user_id"], requested_ids),
            )
            if len(selected) != len(requested_ids):
                return apology(i18n.t("analyze.choose_detectors"))
            by_id = {int(detector["id"]): detector for detector in selected}
            for identifier in requested_ids:
                detector = ApiDetector(by_id[identifier])
                if allow_teacher_call(session["user_id"]):
                    custom_results.append(detector.safe_analyze(input_text))
                else:
                    custom_results.append(detector.result(error="rate limited"))
                    custom_results[-1]["truncated"] = len(input_text) > detector.max_chars

        built_in_has_score = any(
            not result.get("error") and scoring.usable(result.get("score"))
            for result in results
        )
        summary_results = results if built_in_has_score else custom_results
        summary = scoring.summarize(summary_results, input_text, truncated=truncated)
        return render_template(
            "results.html",
            text=input_text,
            results=results,
            custom_results=custom_results,
            summary=summary,
        )

    return render_template("analyze.html", custom_detectors=custom_detectors)


@app.route("/register", methods=["GET", "POST"])
def register():
    """Register user"""
    if request.method == "POST":
        # variables
        name = (request.form.get("username") or "").strip()
        email = (request.form.get("email") or "").strip().lower()
        password = request.form.get("password")
        pass_conf = request.form.get("confirmation")

        # verify input (blanck and paswoord match)
        if not name or not email or not password or not pass_conf:
            return apology(i18n.t("msg.fill_boxes"))
        if not password == pass_conf:
            return apology(i18n.t("msg.password_mismatch"))

        # verify email with RE
        if len(email) > 254 or not EMAIL_RE.fullmatch(email):
            return apology(i18n.t("msg.invalid_email"))

        password_error = _password_error_message(password)
        if password_error:
            return apology(password_error, 400)

        # Consent is enforced on the server, not just by the checkbox UI:
        # Terms/Privacy acceptance plus teacher authority for student data.
        if request.form.get("consent_terms") != "yes" or \
                request.form.get("consent_authority") != "yes":
            return apology(i18n.t("legal.consent_required"), 400)

        redirect_url = os.environ.get("SUPABASE_AUTH_REDIRECT_URL", "").strip()
        if not redirect_url:
            return auth_error_response(
                SupabaseAuthError("redirect_not_configured"),
                "register",
            )

        try:
            response = auth_request(
                "signup",
                {
                    "email": email,
                    "password": password,
                    "data": {
                        "name": name.strip(),
                        # Consent record: what was accepted, which version, when.
                        "terms_version": legal_content.POLICY_VERSION,
                        "privacy_version": legal_content.POLICY_VERSION,
                        "consent_at": datetime.now(timezone.utc).isoformat(),
                        "teacher_authority_confirmed": True,
                    },
                },
                redirect_to=redirect_url,
            )
        except SupabaseAuthError as error:
            return auth_error_response(error, "register")

        flash(i18n.t("msg.check_email_flash"))
        return redirect("/login")

    return render_template("register.html")

@app.route("/login", methods=["GET", "POST"])
def login():
    """Log user in"""

    session.clear()

    # User reached route via POST (as by submitting a form via POST)
    if request.method == "POST":
                
        email = (request.form.get("email") or "").strip().lower()
        password = request.form.get("password") or ""

        if not email or not password:
            return (
                render_template(
                    "login.html",
                    notice=i18n.t(
                        "msg.must_email" if not email else "msg.must_password"
                    ),
                    password_reset=False,
                    account_deleted=False,
                ),
                400,
            )

        try:
            response = auth_request(
                "token?grant_type=password",
                {"email": email, "password": password},
            )
        except SupabaseAuthError as error:
            return auth_error_response(error, "login")

        user = response.get("user")
        if not response.get("access_token") or not isinstance(user, dict):
            return auth_error_response(
                SupabaseAuthError("invalid_credentials"),
                "login",
            )
        if not (user.get("email_confirmed_at") or user.get("confirmed_at")):
            return render_template(
                "login.html",
                notice=i18n.t("msg.confirm_email_notice"),
                password_reset=False,
                account_deleted=False,
            )

        try:
            teacher_id = get_or_create_teacher_id(user)
            onboarded = (
                _appearance_onboarded(teacher_id)
                if teacher_id is not None
                else True
            )
        except psycopg2.Error:
            return apology(i18n.t("msg.profile_unavailable"), 503)
        if teacher_id is None:
            return apology(i18n.t("supabase.profile_unusable"), 502)

        session.clear()
        session.permanent = True
        session["user_id"] = teacher_id

        # A newly confirmed account chooses its palette and font once before
        # continuing to the app.
        if not onboarded:
            session["needs_appearance_onboarding"] = True
            return redirect("/welcome")

        # Redirect user to home page
        flash(i18n.t("msg.logged_in_flash"))
        return redirect("/")

    return render_template(
        "login.html",
        password_reset=request.args.get("password_reset") == "complete",
        account_deleted=request.args.get("account_deleted") == "complete",
    )


def _is_generic_auth_outcome(error):
    """Return True for Supabase rejections that must not reveal account state.

    Password recovery and confirmation resend answer with one generic notice
    whether the address is unknown, already confirmed or otherwise rejected.
    Configuration, connectivity and rate-limit failures are still surfaced.
    """
    code = (error.code or "").lower()
    if code in (
        "not_configured",
        "invalid_configuration",
        "reset_redirect_not_configured",
        "redirect_not_configured",
        "connection_error",
        "over_request_rate_limit",
        "over_email_send_rate_limit",
    ):
        return False
    if error.status == 429:
        return False
    return error.status is not None and 400 <= error.status < 500


@app.route("/recover", methods=["GET", "POST"])
@app.route("/forgot-password", methods=["GET", "POST"])
def forgot_password():
    """Email a password reset link to a signed-out user."""
    if request.method == "POST":
        email = (request.form.get("email") or "").strip().lower()
        if len(email) > 254 or not EMAIL_RE.fullmatch(email):
            return apology(i18n.t("msg.invalid_email"), 400)

        app_base_url = app.config["APP_BASE_URL"]
        if not app_base_url:
            return auth_error_response(
                SupabaseAuthError("reset_redirect_not_configured"),
                "password_reset",
            )

        try:
            auth_request(
                "recover",
                {"email": email},
                redirect_to=f"{app_base_url}/password-reset",
            )
        except SupabaseAuthError as error:
            if not _is_generic_auth_outcome(error):
                return auth_error_response(error, "password_reset")

        return render_template(
            "forgot_password.html",
            notice=i18n.t("msg.forgot_email_sent"),
        ), 200

    return render_template("forgot_password.html")


@app.route("/resend", methods=["GET", "POST"])
def resend_confirmation():
    """Resend the sign-up confirmation email without revealing account state."""
    if request.method == "POST":
        email = (request.form.get("email") or "").strip().lower()
        if len(email) > 254 or not EMAIL_RE.fullmatch(email):
            return apology(i18n.t("msg.invalid_email"), 400)

        redirect_url = os.environ.get("SUPABASE_AUTH_REDIRECT_URL", "").strip()
        if not redirect_url:
            return auth_error_response(
                SupabaseAuthError("redirect_not_configured"),
                "resend_confirmation",
            )

        try:
            auth_request(
                "resend",
                {"type": "signup", "email": email},
                redirect_to=redirect_url,
            )
        except SupabaseAuthError as error:
            if not _is_generic_auth_outcome(error):
                return auth_error_response(error, "resend_confirmation")

        return render_template(
            "resend.html",
            notice=i18n.t("msg.resend_email_sent"),
        ), 200

    return render_template("resend.html")


@app.route("/logout", methods=["POST"])
def logout():
    """Log user out"""
    if request.form.get("confirm_logout") != "yes":
        flash(i18n.t("profile.confirm_sign_out_required"))
        return redirect("/profile")

    # Forget any user_id
    session.clear()

    # Redirect user to login form
    flash(i18n.t("msg.logout_flash"))
    return redirect("/")


def get_signed_in_teacher():
    rows = query(
        "SELECT name, email, supabase_user_id, appearance_onboarded "
        "FROM teachers WHERE id = %s",
        (session["user_id"],),
    )
    return rows[0] if rows else None


def _validated_appearance_fields():
    palette = (request.form.get("palette") or "default").strip()
    if palette not in APPEARANCE_PALETTES:
        palette = "default"
    font = (request.form.get("font") or "default").strip()
    if font not in APPEARANCE_FONTS:
        font = "default"
    return palette, font


@app.route("/welcome", methods=["GET", "POST"])
@login_required
def welcome():
    """Ask a new teacher to choose their favorite color and font once."""
    teacher = get_signed_in_teacher()
    if teacher is None:
        session.clear()
        return apology(i18n.t("msg.profile_not_found"), 404)

    if teacher.get("appearance_onboarded"):
        session.pop("needs_appearance_onboarding", None)
        return redirect("/")

    if request.method == "POST":
        palette, font = _validated_appearance_fields()
        try:
            query(
                "UPDATE teachers SET appearance_onboarded = TRUE WHERE id = %s",
                (session["user_id"],),
                fetch=False,
            )
        except psycopg2.Error:
            return apology(i18n.t("msg.profile_unavailable"), 503)

        session.pop("needs_appearance_onboarding", None)
        flash(i18n.t("onboarding.saved"))
        response = redirect("/")
        return _set_appearance_cookies(response, palette, font)

    return render_template("welcome.html")


@app.route("/profile")
@login_required
def profile():
    teacher = get_signed_in_teacher()
    if teacher is None:
        session.clear()
        return apology(i18n.t("msg.profile_not_found"), 404)
    return render_template("profile.html", teacher=teacher)


@app.post("/profile/appearance")
@login_required
def appearance():
    teacher = get_signed_in_teacher()
    if teacher is None:
        session.clear()
        return apology(i18n.t("msg.profile_not_found"), 404)

    palette, font = _validated_appearance_fields()

    flash(i18n.t("profile.appearance_saved"))
    response = redirect("/profile")
    return _set_appearance_cookies(response, palette, font)


@app.route("/profile/password-reset", methods=["POST"])
@login_required
def reset_password():
    teacher = get_signed_in_teacher()
    if teacher is None:
        session.clear()
        return apology(i18n.t("msg.profile_not_found"), 404)

    if request.form.get("confirm_password_reset") != "yes":
        flash(i18n.t("profile.confirm_password_reset_required"))
        return redirect("/profile")

    app_base_url = app.config["APP_BASE_URL"]
    if not app_base_url:
        return auth_error_response(
            SupabaseAuthError("reset_redirect_not_configured"),
            "password_reset",
        )

    try:
        auth_request(
            "recover",
            {"email": teacher["email"]},
            redirect_to=f"{app_base_url}/password-reset",
        )
    except SupabaseAuthError as error:
        return auth_error_response(error, "password_reset")

    flash(i18n.t("msg.reset_email_sent"))
    return redirect("/profile")


@app.route("/password-reset", methods=["GET", "POST"])
def complete_password_reset():
    if request.method == "GET":
        token_hash = request.args.get("token_hash", "").strip()
        if request.args.get("type") != "recovery" or not token_hash or len(token_hash) > 1024:
            return apology(i18n.t("msg.reset_invalid_link"), 400)
        return render_template("password_reset.html", token_hash=token_hash)

    token_hash = request.form.get("token_hash", "").strip()
    password = request.form.get("password") or ""
    confirmation = request.form.get("confirmation") or ""
    if not token_hash or len(token_hash) > 1024:
        return apology(i18n.t("msg.reset_invalid_link"), 400)
    if not password or password != confirmation:
        flash(i18n.t("msg.reset_matching"))
        return render_template("password_reset.html", token_hash=token_hash), 400

    password_error = _password_error_message(password)
    if password_error:
        flash(password_error)
        return render_template("password_reset.html", token_hash=token_hash), 400

    try:
        verification = auth_request(
            "verify",
            {"token_hash": token_hash, "type": "recovery"},
        )
        access_token = verification.get("access_token")
        if not isinstance(access_token, str) or not access_token:
            raise SupabaseAuthError("invalid_response")
        update_auth_user(access_token, {"password": password})
    except SupabaseAuthError as error:
        return auth_error_response(error, "password_reset")

    session.clear()
    return redirect("/login?password_reset=complete")


@app.route("/profile/export")
@login_required
def export_my_data():
    """Data portability: JSON copy of everything tied to this teacher."""
    teacher_id = session["user_id"]
    data = {
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "teacher": query(
            "SELECT id, name, email FROM teachers WHERE id = %s",
            (teacher_id,),
        ),
        "classrooms": query(
            "SELECT * FROM classrooms WHERE teacher_id = %s", (teacher_id,)
        ),
        "students": query(
            """
            SELECT s.* FROM students s
            JOIN classrooms c ON c.id = s.classroom_id
            WHERE c.teacher_id = %s
            """,
            (teacher_id,),
        ),
        "assignments": query(
            "SELECT * FROM assignments WHERE teacher_id = %s", (teacher_id,)
        ),
        "submissions": query(
            """
            SELECT sub.* FROM submissions sub
            JOIN assignments a ON a.id = sub.assignment_id
            WHERE a.teacher_id = %s
            """,
            (teacher_id,),
        ),
    }
    import json as _json
    response = Response(
        _json.dumps(data, default=str, ensure_ascii=False, indent=2),
        mimetype="application/json",
    )
    response.headers["Content-Disposition"] = (
        "attachment; filename=classcheck-my-data.json"
    )
    return response


@app.route("/profile/delete", methods=["POST"])
@login_required
def delete_account():
    if request.form.get("confirm_delete") != "yes":
        flash(i18n.t("profile.confirm_delete_required"))
        return redirect("/profile")

    teacher = get_signed_in_teacher()
    if teacher is None:
        session.clear()
        return apology(i18n.t("msg.profile_not_found"), 404)

    typed_username = (request.form.get("confirm_username") or "").strip()
    if typed_username != (teacher.get("name") or ""):
        flash(i18n.t("profile.confirm_delete_required"))
        return redirect("/profile")

    try:
        supabase_user_id = str(uuid.UUID(str(teacher["supabase_user_id"])))
    except (AttributeError, TypeError, ValueError):
        return apology(
            "This profile is not linked to a Supabase account and cannot be deleted here.",
            409,
        )

    teacher_id = session["user_id"]
    try:
        execute_many(
            [
                (
                    """
                    DELETE FROM report_rollups
                    WHERE (scope = 'student' AND scope_id IN (
                              SELECT s.id FROM students s
                              JOIN classrooms c ON c.id = s.classroom_id
                              WHERE c.teacher_id = %s))
                       OR (scope = 'assignment' AND scope_id IN (
                              SELECT id FROM assignments WHERE teacher_id = %s))
                       OR (scope = 'class' AND scope_id IN (
                              SELECT id FROM classrooms WHERE teacher_id = %s))
                    """,
                    (teacher_id, teacher_id, teacher_id),
                ),
                (
                    """
                    DELETE FROM students
                    WHERE classroom_id IN (
                        SELECT id FROM classrooms WHERE teacher_id = %s
                    )
                    """,
                    (teacher_id,),
                ),
                ("DELETE FROM classrooms WHERE teacher_id = %s", (teacher_id,)),
                ("DELETE FROM teachers WHERE id = %s", (teacher_id,)),
            ]
        )
    except psycopg2.Error:
        app.logger.exception("Local account cleanup failed")
        return apology(
            "We could not delete your account data. Nothing was changed; please try again.",
            503,
        )

    # Delete local data first: if this half fails, the teacher can still sign in
    # and retry instead of leaving orphaned student data behind a dead login.
    try:
        delete_auth_user(supabase_user_id)
    except SupabaseAuthError as error:
        if error.status != 404:
            session.clear()
            return auth_error_response(error, "delete_account")

    session.clear()
    return redirect("/login?account_deleted=complete")


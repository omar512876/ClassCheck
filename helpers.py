import os
import psycopg2
import psycopg2.extras
from contextlib import contextmanager
from flask import current_app, redirect, render_template, session
from functools import wraps

from i18n import t

def get_connection():
    return psycopg2.connect(os.environ["DATABASE_URL"])

def login_required(f):
    """
    Decorate routes to require login.

    https://flask.palletsprojects.com/en/latest/patterns/viewdecorators/
    """

    @wraps(f)
    def decorated_function(*args, **kwargs):
        if session.get("user_id") is None:
            return redirect("/login")
        return f(*args, **kwargs)

    return decorated_function


def query(sql, params=None, fetch=True):
    conn = get_connection()
    try:
        with conn:
            with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
                cur.execute(sql, params)
                if fetch and cur.description is not None:
                    return cur.fetchall()
    finally:
        conn.close()

@contextmanager
def query_session():
    """Yield a query function that reuses one connection for several reads.

    A report runs a handful of related queries. Opening a new TLS connection
    for each one is slow against a hosted database, so the report routes use
    this inside one short request-scoped session.
    """
    conn = get_connection()
    try:
        with conn:
            with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
                def run(sql, params=None, fetch=True):
                    cur.execute(sql, params)
                    if fetch and cur.description is not None:
                        return cur.fetchall()

                yield run
    finally:
        conn.close()


def execute_many(statements):
    """Run several (sql, params) statements in ONE transaction: all succeed or none do."""
    conn = get_connection()
    try:
        with conn:
            with conn.cursor() as cur:
                for sql, params in statements:
                    cur.execute(sql, params)
    finally:
        conn.close()


def apology(message, code=400):
    """Render an apology message to the  user."""

    return render_template("apology.html", message=message, code=code), code


def _login_auth_failure():
    # Friendly inline error on the login form, not a 403 error page.
    # Same message for wrong email or password (no account enumeration).
    return (
        render_template(
            "login.html",
            notice=t("auth.login_failure"),
            password_reset=False,
            account_deleted=False,
        ),
        401,
    )


def auth_error_response(error, operation):
    code = error.code.lower()
    current_app.logger.warning(
        "Supabase Auth %s failed (code=%s, status=%s)",
        operation,
        code,
        error.status,
    )
    if code in (
        "not_configured",
        "invalid_configuration",
        "service_key_not_configured",
        "reset_redirect_not_configured",
    ):
        if operation == "password_reset" and code == "reset_redirect_not_configured":
            return apology(t("supabase.reset_not_configured"), 503)
        if operation == "delete_account":
            return apology(t("supabase.delete_unavailable"), 503)
        return apology(t("supabase.not_configured"), 503)
    if code == "redirect_not_configured":
        return apology(t("supabase.redirect_not_configured"), 503)
    if code == "connection_error":
        return apology(t("supabase.connection"), 503)
    if error.status == 429 or code in (
        "over_request_rate_limit",
        "over_email_send_rate_limit",
    ):
        return apology(t("supabase.rate_limited"), 429)
    if code == "email_not_confirmed":
        return (
            render_template(
                "login.html",
                notice=t("msg.confirm_email_notice"),
                password_reset=False,
                account_deleted=False,
            ),
            200,
        )
    if code in ("invalid_credentials", "invalid_grant"):
        if operation == "login":
            return _login_auth_failure()
        return apology(t("supabase.rejected"), 400)
    if code in ("user_already_exists", "user_already_registered", "email_exists"):
        return apology(t("supabase.account_exists"), 400)
    if code == "weak_password":
        return apology(t("supabase.weak_password"), 400)
    if error.status == 400:
        if operation == "login":
            return _login_auth_failure()
        if operation == "password_reset":
            return apology(t("supabase.reset_process"), 400)
        return apology(t("supabase.rejected_details"), 400)
    if operation == "register":
        return apology(t("supabase.create_failed"), 502)
    if operation == "password_reset":
        return apology(t("supabase.reset_email_failed"), 502)
    if operation == "resend_confirmation":
        return apology(t("supabase.resend_failed"), 502)
    if operation == "delete_account":
        return apology(t("supabase.delete_failed"), 502)
    return apology(t("supabase.login_failed"), 502)


"""Immutable, versioned analysis runs.

Every successful analysis writes a new run instead of overwriting the old one.
The legacy columns on submissions/submission_results are still written so the
existing pages keep working; these tables are the report source of truth.
"""
import scoring
import reporting
from helpers import execute_many as default_execute_many
from helpers import query as default_query
from helpers import query_session

# Pinned model identifiers behind the built-in detectors. Custom APIs are
# versioned by their snapshotted host.
DETECTOR_VERSIONS = {
    "Perplexity (perplexity-based indicator)": "gpt2",
    "DistilBert classifier": "rasbt/ai-text-detector-distilbert",
}


def detector_version(result):
    source = result.get("source") or "Built-in"
    if source.startswith("Your API:"):
        return "custom:" + source[len("Your API:"):].strip()
    return DETECTOR_VERSIONS.get(result.get("name") or "", "v1")


def _session_execute_many(q):
    """Run statements on the same session/transaction as the run insert."""
    def run_many(statements):
        for sql, params in statements:
            q(sql, params, fetch=False)
    return run_many


def record_run(submission_id, summary, results, segments, truncated=False,
               query_fn=None, execute_many_fn=None):
    """Append a new run with its detector and segment rows. Returns the run id.

    With the default query helpers, the run row and all child rows are written
    in one transaction, so a failure cannot leave an immutable run without its
    detector or segment rows. The submission row is locked for the duration so
    two concurrent analyses cannot pick the same next version.
    """
    using_defaults = (
        (query_fn is None or query_fn is default_query)
        and (execute_many_fn is None or execute_many_fn is default_execute_many)
    )
    if using_defaults:
        with query_session() as q:
            q("SELECT id FROM submissions WHERE id = %s FOR UPDATE", (submission_id,))
            return record_run(
                submission_id, summary, results, segments, truncated,
                query_fn=q, execute_many_fn=_session_execute_many(q),
            )
    q = query_fn or default_query
    many = execute_many_fn or default_execute_many
    rows = q(
        """
        INSERT INTO analysis_runs
            (submission_id, version, overall_score, band, confidence, spread, agree, words, truncated)
        VALUES (
            %s,
            (SELECT COALESCE(MAX(version), 0) + 1 FROM analysis_runs WHERE submission_id = %s),
            %s, %s, %s, %s, %s, %s, %s
        )
        RETURNING id
        """,
        (
            submission_id, submission_id,
            summary.get("average"),
            reporting.report_band(summary.get("average")),
            summary.get("confidence"),
            summary.get("spread"),
            summary.get("agree"),
            summary.get("words"),
            bool(truncated),
        ),
    )
    if not rows:
        return None
    run_id = rows[0]["id"]
    statements = []
    for result in results:
        statements.append((
            "INSERT INTO analysis_run_detectors "
            "(run_id, detector, detector_version, description, score, error, source) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s)",
            (
                run_id,
                result.get("name") or "Detector",
                detector_version(result),
                result.get("description"),
                result.get("score") if not result.get("error") else None,
                result.get("error"),
                result.get("source") or "Built-in",
            ),
        ))
    for segment in segments or []:
        statements.append((
            "INSERT INTO analysis_run_segments "
            "(run_id, segment_no, excerpt, score, detector_count) "
            "VALUES (%s, %s, %s, %s, %s)",
            (
                run_id,
                segment["segment_no"],
                segment["excerpt"],
                segment.get("score"),
                segment.get("detector_count") or 0,
            ),
        ))
    if statements:
        many(statements)
    return run_id


def backfill_legacy_runs(query_fn=None, execute_many_fn=None):
    """Create run v1 for analyzed submissions that predate run versioning.

    Uses the stored overall score and submission_results; segment scores cannot
    be reconstructed, so the backfilled run has none. Idempotent.
    """
    using_defaults = (
        (query_fn is None or query_fn is default_query)
        and (execute_many_fn is None or execute_many_fn is default_execute_many)
    )
    if using_defaults:
        with query_session() as q:
            return backfill_legacy_runs(
                query_fn=q, execute_many_fn=_session_execute_many(q),
            )
    q = query_fn or default_query
    many = execute_many_fn or default_execute_many
    pending = q(
        """
        SELECT sub.id, sub.overall_score, sub.band, sub.confidence, sub.word_count,
               sub.notes, sub.analyzed_at
        FROM submissions sub
        WHERE sub.status = 'analyzed'
          AND sub.overall_score IS NOT NULL
          AND NOT EXISTS (SELECT 1 FROM analysis_runs r WHERE r.submission_id = sub.id)
        ORDER BY sub.id
        """
    )
    created = 0
    for sub in pending:
        results = q(
            "SELECT detector, description, score, error, source FROM submission_results "
            "WHERE submission_id = %s ORDER BY detector",
            (sub["id"],),
        )
        notes = [line for line in (sub["notes"] or "").splitlines() if line]
        scores = [
            float(r["score"]) for r in results
            if r.get("score") is not None and not r.get("error")
        ]
        spread = round(max(scores) - min(scores), 1) if len(scores) > 1 else 0.0
        summary = {
            "average": float(sub["overall_score"]),
            "confidence": sub["confidence"],
            "spread": spread,
            "agree": spread <= scoring.DISAGREE_SPREAD,
            "words": sub["word_count"],
        }
        rows = q(
            """
            INSERT INTO analysis_runs
                (submission_id, version, overall_score, band, confidence, spread, agree, words, created_at)
            VALUES (%s, 1, %s, %s, %s, %s, %s, %s, COALESCE(%s, now()))
            ON CONFLICT (submission_id, version) DO NOTHING
            RETURNING id
            """,
            (
                sub["id"], summary["average"], reporting.report_band(summary["average"]),
                summary["confidence"], spread, summary["agree"], summary["words"],
                sub["analyzed_at"],
            ),
        )
        if not rows:
            continue
        run_id = rows[0]["id"]
        statements = [
            (
                "INSERT INTO analysis_run_detectors "
                "(run_id, detector, detector_version, description, score, error, source) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s)",
                (
                    run_id, r["detector"], detector_version(r), r.get("description"),
                    r.get("score"), r.get("error"), r.get("source") or "Built-in",
                ),
            )
            for r in results
        ]
        if statements:
            many(statements)
        created += 1
    return created

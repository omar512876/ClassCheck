"""Create an isolated demo class for trying the Reports feature.

Usage:
    python scripts/seed_demo_reports.py [--teacher-email EMAIL] [--keep]

The demo is a single classroom owned by the chosen teacher (defaults to the
teacher with the most recently created classroom). Re-running replaces only
that demo classroom, never other classes, students or analysis runs.
"""
import argparse
import os
import random
import sys
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv

load_dotenv(ROOT / ".env")

import psycopg2

import rollups

DEMO_CLASS_NAME = "Reports demo class"
DEMO_SCHOOL_YEAR = "2026-2027"

STUDENT_NAMES = [
    "Amara Bennett", "Noah Castillo", "Priya Desai", "Leo Fontaine", "Maya Garcia",
    "Ethan Haddad", "Sofia Ivanova", "Malik Johnson", "Hana Kimura", "Lucas Moreau",
    "Nadia Osei", "Owen Patel", "Camila Reyes", "Jonah Schmidt", "Aisha Rahman",
    "Diego Torres", "Elena Vasquez", "Finn Walsh", "Grace Zhang", "Idris Bello",
    "Julia Kowalski", "Kenji Watanabe", "Layla Mansour", "Mateo Silva", "Zara Okafor",
]

ASSIGNMENT_TITLES = [
    "Personal narrative",
    "Source analysis",
    "Persuasive letter",
    "Lab report",
    "Poetry response",
    "Final reflection",
]

PERPLEXITY = "Perplexity (perplexity-based indicator)"
DISTILBERT = "DistilBert classifier"
PERPLEXITY_VERSION = "gpt2"
DISTILBERT_VERSION = "rasbt/ai-text-detector-distilbert"
PERPLEXITY_DESC = "Token predictability indicator from GPT-2."
DISTILBERT_DESC = "Classifier fine-tuned to spot AI-style text."

JUMP_STUDENT_INDEX = 24  # Zara Okafor; earlier work is low, final reflection jumps

# Fixed odd submission states so every filter has something to show.
NOT_ANALYZED = (6, 2)   # student index, assignment index
EXCLUDED = (17, 3)
LATE = {(1, 0), (9, 2), (14, 4), (20, 1)}


def find_teacher(cur, email):
    if email:
        cur.execute("SELECT id, email FROM teachers WHERE lower(email) = lower(%s)", (email,))
        row = cur.fetchone()
        if not row:
            raise SystemExit(f"No teacher found with email {email!r}.")
        return row
    cur.execute(
        """
        SELECT t.id, t.email
        FROM teachers t
        LEFT JOIN classrooms c ON c.teacher_id = t.id
        GROUP BY t.id, t.email
        ORDER BY MAX(c.created_at) DESC NULLS LAST, t.id
        LIMIT 1
        """
    )
    row = cur.fetchone()
    if not row:
        raise SystemExit("No teachers exist yet. Register a teacher in the app first.")
    return row


def delete_demo_class(cur, teacher_id):
    cur.execute(
        "SELECT id FROM classrooms WHERE teacher_id = %s AND name = %s",
        (teacher_id, DEMO_CLASS_NAME),
    )
    classroom_ids = [row[0] for row in cur.fetchall()]
    if not classroom_ids:
        return
    cur.execute(
        """
        SELECT DISTINCT a.id
        FROM assignments a
        WHERE a.teacher_id = %s
          AND (a.classroom_id = ANY(%s)
               OR EXISTS (SELECT 1 FROM assignment_classrooms ac
                          WHERE ac.assignment_id = a.id AND ac.classroom_id = ANY(%s)))
        """,
        (teacher_id, classroom_ids, classroom_ids),
    )
    assignment_ids = [row[0] for row in cur.fetchall()]
    cur.execute(
        "SELECT id FROM students WHERE classroom_id = ANY(%s)", (classroom_ids,)
    )
    student_ids = [row[0] for row in cur.fetchall()]

    # Only demo rows are touched. Deleting the submissions cascades to their
    # results, runs, detector rows and segment rows.
    if assignment_ids:
        cur.execute(
            "DELETE FROM report_snapshots WHERE teacher_id = %s AND scope = 'assignment' AND scope_id = ANY(%s)",
            (teacher_id, assignment_ids),
        )
        cur.execute("DELETE FROM report_rollups WHERE scope = 'assignment' AND scope_id = ANY(%s)", (assignment_ids,))
        cur.execute("DELETE FROM submissions WHERE assignment_id = ANY(%s)", (assignment_ids,))
        cur.execute("DELETE FROM assignment_classrooms WHERE assignment_id = ANY(%s)", (assignment_ids,))
        cur.execute("DELETE FROM assignments WHERE id = ANY(%s)", (assignment_ids,))
    if student_ids:
        cur.execute(
            "DELETE FROM report_snapshots WHERE teacher_id = %s AND scope = 'student' AND scope_id = ANY(%s)",
            (teacher_id, student_ids),
        )
        cur.execute("DELETE FROM report_rollups WHERE scope = 'student' AND scope_id = ANY(%s)", (student_ids,))
        cur.execute("DELETE FROM students WHERE id = ANY(%s)", (student_ids,))
    cur.execute(
        "DELETE FROM report_snapshots WHERE teacher_id = %s AND scope = 'class' AND scope_id = ANY(%s)",
        (teacher_id, classroom_ids),
    )
    cur.execute("DELETE FROM report_rollups WHERE scope = 'class' AND scope_id = ANY(%s)", (classroom_ids,))
    cur.execute("DELETE FROM classrooms WHERE id = ANY(%s)", (classroom_ids,))


def legacy_band(score):
    if score is None:
        return None
    if score < 35:
        return "low"
    if score < 65:
        return "mid"
    return "high"


def confidence_for(spread):
    return "moderate" if spread <= 20 else "low"


def synthetic_text(student_name, title, variant=0, length=3):
    openings = [
        "In this piece I want to explain what I noticed and why it matters to me.",
        "The first thing to say is that the question turned out to be more complicated than I expected.",
        "When I started this assignment I thought the answer would be simple.",
        "This response looks closely at the evidence and explains my reasoning step by step.",
    ]
    middles = [
        "I used the notes from class to build my argument and checked each claim against the text.",
        "My first draft was too general, so I rewrote the middle section with specific examples.",
        "A classmate pointed out that one of my examples did not support the point, which helped me revise.",
        "I tried to keep my own voice clear while I organised the paragraphs around one main idea.",
        "The evidence suggests that context changes how we read the passage, and I show that with two examples.",
        "Looking back at my earlier work, I can see that my sentences are clearer and my examples are tighter now.",
    ]
    endings = [
        "Next time I would give myself more time to revise the conclusion and ask for feedback earlier.",
        "Overall, this assignment helped me understand how to connect evidence with my own interpretation.",
        "I am still not completely sure about my final point, but I think the reasoning is honest and clear.",
        "This is my own work, and I have listed the sources I used at the end.",
    ]
    sentences = [f"{student_name.split()[0]} writes: {openings[(variant + 0) % len(openings)]}"]
    for index in range(length * 2):
        sentences.append(middles[(variant + index) % len(middles)])
    sentences.append(endings[variant % len(endings)])
    text = f"{title}: " + " ".join(sentences)
    return text, len(text.split())


def build_segments(text, overall, rng, strong=False):
    words = text.split()
    chunk = max(18, len(words) // (3 if strong else 2))
    segments = []
    cursor = 0
    index = 1
    while cursor < len(words):
        excerpt = " ".join(words[cursor:cursor + chunk])[:280]
        if strong:
            offset = (5 if index == 1 else -4 if index == 2 else 0)
        else:
            offset = rng.choice([-6, -3, 0, 3, 6])
        score = round(max(0.0, min(100.0, overall + offset)), 1)
        segments.append({
            "segment_no": index,
            "excerpt": excerpt or text[:280],
            "score": score,
            "detector_count": 2,
        })
        cursor += chunk
        index += 1
    return segments


def insert_run(cur, submission_id, version, overall, results, segments, words,
               created_at, truncated=False):
    spread = round(max(r["score"] for r in results) - min(r["score"] for r in results), 1)
    cur.execute(
        """
        INSERT INTO analysis_runs
            (submission_id, version, overall_score, band, confidence, spread, agree,
             words, truncated, created_at)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        RETURNING id
        """,
        (
            submission_id, version, overall,
            "low" if overall < 30 else "mixed" if overall <= 60 else "high",
            confidence_for(spread), spread, spread <= 30, words, truncated, created_at,
        ),
    )
    run_id = cur.fetchone()[0]
    for result in results:
        cur.execute(
            """
            INSERT INTO analysis_run_detectors
                (run_id, detector, detector_version, description, score, error, source)
            VALUES (%s, %s, %s, %s, %s, %s, 'Built-in')
            """,
            (run_id, result["name"], result["version"], result["description"],
             result["score"], None),
        )
    for segment in segments:
        cur.execute(
            """
            INSERT INTO analysis_run_segments
                (run_id, segment_no, excerpt, score, detector_count)
            VALUES (%s, %s, %s, %s, %s)
            """,
            (run_id, segment["segment_no"], segment["excerpt"], segment["score"],
             segment["detector_count"]),
        )
    return run_id


def detector_results(overall, rng, disagree=False):
    if disagree:
        low = round(max(2.0, overall - 24), 1)
        high = round(min(98.0, overall + 24), 1)
        if low == high:
            high = min(98.0, low + 40)
    else:
        spread = rng.choice([3.0, 5.0, 7.0, 9.0, 12.0])
        low = round(max(0.0, min(100.0, overall - spread)), 1)
        high = round(max(0.0, min(100.0, overall + spread)), 1)
    return [
        {"name": PERPLEXITY, "version": PERPLEXITY_VERSION,
         "description": PERPLEXITY_DESC, "score": low},
        {"name": DISTILBERT, "version": DISTILBERT_VERSION,
         "description": DISTILBERT_DESC, "score": high},
    ]


def seed(teacher_email=None):
    rng = random.Random(20261214)
    conn = psycopg2.connect(os.environ["DATABASE_URL"])
    try:
        with conn:
            with conn.cursor() as cur:
                teacher_id, email = find_teacher(cur, teacher_email)
                delete_demo_class(cur, teacher_id)

                cur.execute(
                    "INSERT INTO classrooms (teacher_id, name, school_year) VALUES (%s, %s, %s) RETURNING id",
                    (teacher_id, DEMO_CLASS_NAME, DEMO_SCHOOL_YEAR),
                )
                classroom_id = cur.fetchone()[0]

                student_ids = []
                for name in STUDENT_NAMES:
                    cur.execute(
                        "INSERT INTO students (classroom_id, name) VALUES (%s, %s) RETURNING id",
                        (classroom_id, name),
                    )
                    student_ids.append(cur.fetchone()[0])

                today = date.today()
                first_due = today - timedelta(days=42)
                assignments = []
                for index, title in enumerate(ASSIGNMENT_TITLES):
                    due = first_due + timedelta(days=7 * index)
                    given = due - timedelta(days=7)
                    created = datetime.combine(given, time(9, 0), tzinfo=timezone.utc)
                    cur.execute(
                        """
                        INSERT INTO assignments
                            (teacher_id, classroom_id, title, date_given, due_date, created_at)
                        VALUES (%s, %s, %s, %s, %s, %s)
                        RETURNING id
                        """,
                        (teacher_id, classroom_id, title, given, due, created),
                    )
                    assignment_id = cur.fetchone()[0]
                    cur.execute(
                        "INSERT INTO assignment_classrooms (assignment_id, classroom_id) VALUES (%s, %s)",
                        (assignment_id, classroom_id),
                    )
                    assignments.append({"id": assignment_id, "title": title, "due": due})

                # Latent levels: most students in the low/mixed range, one
                # consistently high-signal student, one sudden jump at the end.
                levels = [14 + (index * 1.3) % 28 for index in range(len(STUDENT_NAMES))]
                levels[3] = 34
                levels[11] = 40
                levels[19] = 37
                levels[7] = 63  # consistently in the High signal band

                scored_count = 0
                missing_count = 0
                pending_count = 0
                for s_index, (student_id, name) in enumerate(zip(student_ids, STUDENT_NAMES)):
                    jump = s_index == JUMP_STUDENT_INDEX
                    for a_index, assignment in enumerate(assignments):
                        if (s_index, a_index) == EXCLUDED:
                            text, words = synthetic_text(name, assignment["title"], s_index + a_index)
                            cur.execute(
                                """
                                INSERT INTO submissions
                                    (assignment_id, student_id, status, text_source, ocr_text, word_count)
                                VALUES (%s, %s, 'excluded', 'manual', %s, %s)
                                """,
                                (assignment["id"], student_id, text, words),
                            )
                            continue
                        if (s_index, a_index) == NOT_ANALYZED:
                            pending_count += 1
                            text, words = synthetic_text(name, assignment["title"], s_index + a_index)
                            cur.execute(
                                """
                                INSERT INTO submissions
                                    (assignment_id, student_id, status, text_source, ocr_text,
                                     ocr_confidence, word_count)
                                VALUES (%s, %s, 'captured', 'manual', %s, NULL, %s)
                                """,
                                (assignment["id"], student_id, text, words),
                            )
                            continue

                        # Missing work: roughly 8%, never the jump student's final piece.
                        skip = rng.random() < 0.08
                        if jump and a_index == len(assignments) - 1:
                            skip = False
                        if skip:
                            missing_count += 1
                            continue

                        scored_count += 1
                        if jump and a_index == len(assignments) - 1:
                            earlier = [rng.uniform(15, 25) for _ in range(3)]
                            text, words = synthetic_text(name, assignment["title"], 9, length=4)
                            submitted = datetime.combine(assignment["due"], time(10, 0), tzinfo=timezone.utc)
                            submitted += timedelta(hours=2 * a_index)
                            created = submitted + timedelta(minutes=30)
                            cur.execute(
                                """
                                INSERT INTO submissions
                                    (assignment_id, student_id, status, text_source, ocr_text, word_count,
                                     overall_score, band, confidence, notes, submitted_at, analyzed_at, created_at)
                                VALUES (%s, %s, 'analyzed', 'manual', %s, %s, %s, %s, %s, %s, %s, %s, %s)
                                RETURNING id
                                """,
                                (
                                    assignment["id"], student_id, text, words, 84.0, "high", "moderate",
                                    "Sudden change from earlier work; talk with the student.",
                                    submitted, created, created,
                                ),
                            )
                            submission_id = cur.fetchone()[0]

                            # Version 1: the earlier analysis of the same submission.
                            v1_created = created - timedelta(days=2)
                            v1_results = detector_results(21.0, rng)
                            v1_overall = round((v1_results[0]["score"] + v1_results[1]["score"]) / 2, 1)
                            insert_run(
                                cur, submission_id, 1, v1_overall, v1_results,
                                build_segments(text, v1_overall, rng), words, v1_created,
                            )

                            # Version 2 (current): the high-signal result the grid shows.
                            results = [
                                {"name": PERPLEXITY, "version": PERPLEXITY_VERSION,
                                 "description": PERPLEXITY_DESC, "score": 76.0},
                                {"name": DISTILBERT, "version": DISTILBERT_VERSION,
                                 "description": DISTILBERT_DESC, "score": 92.0},
                            ]
                            insert_run(
                                cur, submission_id, 2, 84.0, results,
                                build_segments(text, 84.0, rng, strong=True), words, created,
                            )
                            cur.execute(
                                "INSERT INTO submission_results (submission_id, detector, description, score, error, source) "
                                "VALUES (%s, %s, %s, %s, NULL, 'Built-in'), (%s, %s, %s, %s, NULL, 'Built-in')",
                                (
                                    submission_id, PERPLEXITY, PERPLEXITY_DESC, 76.0,
                                    submission_id, DISTILBERT, DISTILBERT_DESC, 92.0,
                                ),
                            )
                            continue

                        # Regular scored work.
                        trend = a_index * 0.6 + rng.uniform(-8, 8)
                        if s_index == 7:
                            score = 63 + rng.uniform(-5, 9)
                        else:
                            score = levels[s_index] + trend
                        score = round(max(2.0, min(96.0, score)), 1)
                        disagree = rng.random() < 0.11 and not (s_index == 7 and score > 60)
                        results = detector_results(score, rng, disagree=disagree)
                        overall = round((results[0]["score"] + results[1]["score"]) / 2, 1)
                        text, words = synthetic_text(name, assignment["title"], s_index + a_index)
                        submitted = datetime.combine(assignment["due"], time(9, 0), tzinfo=timezone.utc)
                        submitted += timedelta(hours=(s_index + a_index) % 9)
                        if (s_index, a_index) in LATE:
                            submitted += timedelta(days=2, hours=3)
                        created = submitted + timedelta(minutes=25)
                        spread = round(abs(results[0]["score"] - results[1]["score"]), 1)
                        cur.execute(
                            """
                            INSERT INTO submissions
                                (assignment_id, student_id, status, text_source, ocr_text, word_count,
                                 overall_score, band, confidence, notes, submitted_at, analyzed_at, created_at)
                            VALUES (%s, %s, 'analyzed', 'manual', %s, %s, %s, %s, %s, %s, %s, %s, %s)
                            RETURNING id
                            """,
                            (
                                assignment["id"], student_id, text, words, overall,
                                legacy_band(overall), confidence_for(spread),
                                "Seeded demo analysis for reports.",
                                submitted, created, created,
                            ),
                        )
                        submission_id = cur.fetchone()[0]
                        for r in results:
                            cur.execute(
                                "INSERT INTO submission_results "
                                "(submission_id, detector, description, score, error, source) "
                                "VALUES (%s, %s, %s, %s, NULL, 'Built-in')",
                                (submission_id, r["name"], r["description"], r["score"]),
                            )
                        insert_run(
                            cur, submission_id, 1, overall, results,
                            build_segments(text, overall, rng), words, created,
                        )

        # Refresh the derived caches from the raw runs that were just written.
        rollups.rebuild_class(classroom_id, teacher_id)
        for assignment in assignments:
            rollups.rebuild_assignment(assignment["id"], teacher_id)
        for student_id in student_ids:
            rollups.rebuild_student(student_id, teacher_id)

        print(f"Seeded '{DEMO_CLASS_NAME}' for teacher {email} (id {teacher_id}).")
        print(f"  classroom_id: {classroom_id}")
        print(f"  students: {len(student_ids)}, assignments: {len(assignments)}")
        print(f"  scored submissions: {scored_count}, missing: {missing_count}, not analyzed: {pending_count}")
        print(f"  open /reports/class/{classroom_id} after logging in as that teacher.")
        return classroom_id
    finally:
        conn.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--teacher-email", help="Teacher who will own the demo class.")
    args = parser.parse_args()
    seed(args.teacher_email)


if __name__ == "__main__":
    main()

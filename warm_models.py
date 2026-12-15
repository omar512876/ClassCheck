"""Download and smoke-test the detectors' models at Docker build time.

Run from the project root. It imports the detector classes directly so it needs
no Supabase or database credentials, and exits non-zero if anything fails.
"""
import sys
import time

from detectors.bert_classifier import DistilBertDetector
from detectors.perplexity import Perplexity

SAMPLE_TEXT = (
    "The quick brown fox jumps over the lazy dog while the teacher writes a "
    "short paragraph about the school garden and the students who planted "
    "tomatoes, beans and sunflowers there last spring."
)


def main():
    detectors = [Perplexity(), DistilBertDetector()]
    for detector in detectors:
        started = time.perf_counter()
        result = detector.safe_analyze(SAMPLE_TEXT)
        elapsed = time.perf_counter() - started
        if result.get("error"):
            print(f"{detector.name}: FAILED ({result['error']})", flush=True)
            return 1
        print(
            f"{detector.name}: score={result['score']} in {elapsed:.2f}s",
            flush=True,
        )
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as error:  # noqa: BLE001 - any failure must fail the build
        print(f"warm_models failed: {type(error).__name__}: {error}", flush=True)
        sys.exit(1)

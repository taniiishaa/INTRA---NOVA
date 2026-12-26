"""Evaluate TF-IDF vs semantic vs hybrid retrieval on the supplied VALIDATION/TEST splits.

    python -m scripts.evaluate_retrieval [--save-params] [--out reports]

--save-params writes the tuned fusion weights and decision thresholds that NOVA then uses at runtime
(backend/retrieval/tuned_weights.json, tuned_params.json). Reads the database given by DATABASE_URL.
"""
import argparse

from backend.config import Config
from backend.retrieval.evaluation import run_evaluation
from database.session import init_engine, session_scope


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="reports")
    ap.add_argument("--save-params", action="store_true")
    ap.add_argument("--embedding-backend", default=Config.load()["EMBEDDING_BACKEND"])
    a = ap.parse_args()
    init_engine(Config.load()["DATABASE_URL"])
    with session_scope() as db:
        r = run_evaluation(db, a.out, a.embedding_backend, save_params=a.save_params)
    print(open(f"{a.out}/retrieval_evaluation.md").read())


if __name__ == "__main__":
    main()

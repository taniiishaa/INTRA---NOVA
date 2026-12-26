"""Build the cleaned, derived evaluation set (originals in seed_data/ are never modified).

    python -m scripts.build_evaluation_set [--dataset-dir seed_data] [--out evaluation]
"""
import argparse
import json

from backend.config import ROOT
from backend.knowledge.eval_dataset import build_evaluation_set, write_evaluation_set


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dataset-dir", default=str(ROOT / "seed_data"))
    ap.add_argument("--out", default=str(ROOT / "evaluation"))
    a = ap.parse_args(argv)
    from pathlib import Path
    res = build_evaluation_set(a.dataset_dir, Path(a.out) / "human_reviews.csv")
    paths = write_evaluation_set(res, a.out)
    print(json.dumps(res["summary"], indent=2, default=str))
    print("\nwritten:", *(f"\n  {p}" for p in paths.values()))


if __name__ == "__main__":
    main()

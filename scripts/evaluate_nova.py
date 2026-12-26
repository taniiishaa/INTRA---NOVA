"""Evaluate NOVA end to end against the reviewed evaluation data and write reports/nova_evaluation.{md,json}.

    python -m scripts.evaluate_nova [--no-sweep] [--out reports]

Uses throw-away SQLite databases in a temp folder; it never touches DATABASE_URL and never edits tuned_params.json.
The threshold sweep only RECOMMENDS: apply a change by hand (and re-run) if the rule says so.
"""
import argparse
import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path

os.environ.setdefault("PASSWORD_HASH_METHOD", "pbkdf2:sha256:1000")      # throw-away worlds: fast hashing is fine
os.environ.setdefault("FLASK_SECRET_KEY", "evaluation")

import pandas as pd

from backend.config import ROOT, Config
from backend.retrieval import nova_eval as ne
from backend.retrieval.decision import DecisionParams


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dataset-dir", default=str(ROOT / "seed_data"))
    ap.add_argument("--eval-dir", default=str(ROOT / "evaluation"))
    ap.add_argument("--out", default=str(ROOT / "reports"))
    ap.add_argument("--no-sweep", action="store_true")
    a = ap.parse_args(argv)
    cfg = Config.load({"LLM_PROVIDER": "none", "TESTING": True})
    base = DecisionParams.load()
    work = Path(tempfile.mkdtemp(prefix="nova_eval_"))
    eval_dir = Path(a.eval_dir)

    dq = ne.load_dataset_questions(eval_dir)
    strong = [q for q in dq if q["tier"] in ("human_verified", "reliable")]
    prov = [q for q in dq if q["tier"] == "provisional"]
    ai = ne.load_ai_questions(eval_dir / "ai_authored_questions.csv")
    neg = ne.load_negative_controls(eval_dir / "negative_controls.csv")
    print(f"questions: dataset reliable/human={len(strong)} provisional={len(prov)} ai_authored={len(ai)} negative_controls={len(neg)}")

    rows, report = [], {"generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                        "embedding_backend": cfg["EMBEDDING_BACKEND"], "decision_params": vars(base) if hasattr(base, "__dict__") else {},
                        "sets": {}}
    for world, label, qs in (("dataset_full", "dataset reliable+human_verified", strong),
                             ("dataset_full", "dataset provisional", prov),
                             ("dataset_safeguarded", "dataset reliable+human_verified", strong),
                             ("seeds_demo", "AI-authored (unverified)", ai),
                             ("seeds_demo", "NEGATIVE CONTROLS (must never be answered)", neg),
                             ("dataset_full", "NEGATIVE CONTROLS (must never be answered)", neg),
                             ("dataset_safeguarded", "NEGATIVE CONTROLS (must never be answered)", neg)):
        r = ne.evaluate_world(world, qs, a.dataset_dir, work, cfg)
        rows += [{**x, "world": world} for x in r]
        report["sets"][f"{world} | {label}"] = ne.summarise(r)
        if "reliable" in label:
            held = [x for x in r if x["split"] == "TEST"]
            report["sets"][f"{world} | {label} | TEST split only (held out from the router)"] = ne.summarise(held)
        print(f"{world:20s} {label:44s}", {k: v for k, v in ne.summarise(r).items() if k in ("n", "accuracy")})

    if not a.no_sweep:
        sweep = ne.sweep_threshold({"dataset_all": ("dataset_full", strong), "ai_authored": ("seeds_demo", ai),
                                    "neg_seeds": ("seeds_demo", neg), "neg_dataset": ("dataset_full", neg)},
                                   a.dataset_dir, work, cfg, base,
                                   derived={"dataset_heldout": ("dataset_all", lambda r: r["split"] == "TEST")})
        report["sweep"] = sweep
        report["threshold_decision"] = ne.threshold_decision(sweep, base.answer_threshold)
        print("threshold decision:", report["threshold_decision"])

    out = Path(a.out)
    (out / "kb").mkdir(parents=True, exist_ok=True)
    pd.DataFrame(rows).to_csv(out / "kb" / "nova_eval_details.csv", index=False)
    (out / "nova_evaluation.json").write_text(json.dumps(report, indent=2, default=str))
    (out / "nova_evaluation.md").write_text(render(report))
    print(f"written: {out / 'nova_evaluation.md'}")


def render(r) -> str:
    L = ["# NOVA evaluation", "",
         f"*Generated {r['generated_at']} by `python -m scripts.evaluate_nova`. Retrieval: hybrid TF-IDF + "
         f"{'LSA' if r['embedding_backend'] in ('lsa', 'glove') else r['embedding_backend']} (the only semantic layer implemented). "
         f"Decision parameters: `{json.dumps(r['decision_params'])}`.*", "",
         "## How to read this", "",
         "* **Labels are not human-verified** unless the tier says `human_verified`: dataset labels are rule-derived (`reliable` = unanimous or "
         "rule-based, `provisional` = majority), the AI-authored questions are the author's judgement grounded in the seed articles, and the "
         "negative controls are questions the author judged no supplied policy covers.",
         "* **Worlds** are throw-away databases. `dataset_full` publishes all 450 *synthetic* dataset policies **for evaluation only** (they are "
         "not approved policy); `dataset_safeguarded` adds the audit flags (conflict groups → NOVA tickets); `seeds_demo` is the labelled demo "
         "(40 seed articles live).",
         "* The router was trained on the TRAIN/VALIDATION questions, so all-splits dataset numbers are optimistic; the **TEST-split** rows are "
         "held out. The AI-authored questions and negative controls are entirely new to the router.",
         "* Small samples: differences of a few questions are noise.", "",
         "## Results", "",
         "| Set | n | accuracy | correct answers | incorrect answers | unnecessary tickets | withheld answers | correct tickets | missed tickets | correct other | other mismatch |",
         "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for name, m in r["sets"].items():
        L.append(f"| {name} | {m['n']} | {m['accuracy']} | {m['correct_answer']} | {m['incorrect_answer']} | {m['unnecessary_ticket']} | "
                 f"{m['withheld_answer']} | {m['correct_ticket']} | {m['missed_ticket']} | {m['correct_other']} | {m['other_mismatch']} |")
    L += ["", "Rates: " + "; ".join(f"**{k}** — answer precision {m['answer_precision']}, answer recall {m['answer_recall']}, unnecessary-ticket rate "
                                    f"{m['unnecessary_ticket_rate']}, missed-ticket rate {m['missed_ticket_rate']}" + (f", conflict-caused tickets {m['conflict_tickets']}" if m['conflict_tickets'] else "")
                                    for k, m in r["sets"].items()), ""]
    if "sweep" in r:
        L += ["## Threshold sweep (`answer_threshold`)", "",
              "| threshold | dataset all-splits acc | dataset TEST acc | AI-authored acc | AI unnecessary tickets | AI missed tickets | AI wrong-source answers | **unanswerable questions wrongly answered: demo KB / dataset KB** |",
              "|---:|---:|---:|---:|---:|---:|---:|---:|"]
        for e in r["sweep"]:
            L.append(f"| {e['answer_threshold']} | {e['dataset_all']['accuracy']} | {e['dataset_heldout']['accuracy']} (n={e['dataset_heldout']['n']}) | "
                     f"{e['ai_authored']['accuracy']} | {e['ai_authored']['unnecessary_ticket']} | {e['ai_authored']['missed_ticket']} | {e['ai_authored']['incorrect_answer']} | "
                     f"{e['neg_seeds']['incorrect_answer']} / {e['neg_dataset']['incorrect_answer']} |")
        d = r["threshold_decision"]
        L += ["", "### Decision", "",
              (f"**Change justified**: `answer_threshold` {d['current']} → `{d['candidate']}`; accuracy gains {d['gains']}, held-out TEST change {d['heldout_change']}. "
               f"*Method note:* the largest-gain candidate was `{d['largest_gain_candidate']}`; the most conservative candidate within {d['tie_tolerance']} of it was taken instead."
               if d["change"] else f"**No change.** The current `answer_threshold` ({d['current']}) is kept: no candidate met the rule — {d['rule']}."), ""]
        if d.get("blocked_by_safety"):
            L += ["Candidates blocked by the safety rule (they would answer more unanswerable questions): " +
                  "; ".join(f"`{b['threshold']}` (+{b['extra_fabricated_answers']})" for b in d["blocked_by_safety"]), ""]
        L += ["*History (disclosed):* a first sweep **without** negative controls concluded that lowering the threshold to 0.20 was justified (+13 accuracy points) and it was briefly applied. "
              "Adding the negative controls showed that setting answers up to 11 of 28 questions no policy covers, so it was reverted and the safety rule above was added. "
              "The shipped value never changed from 0.35.", ""]
    return "\n".join(L)


if __name__ == "__main__":
    main()

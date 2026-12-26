# NOVA evaluation

*Generated 2026-11-22T13:08:11+00:00 by `python -m scripts.evaluate_nova`. Retrieval: hybrid TF-IDF + LSA (the only semantic layer implemented). Decision parameters: `{"answer_threshold": 0.35, "unsupported_conf": 0.5, "clarify_conf": 0.6, "min_informative_tokens": 2}`.*

## How to read this

* **Labels are not human-verified** unless the tier says `human_verified`: dataset labels are rule-derived (`reliable` = unanimous or rule-based, `provisional` = majority), the AI-authored questions are the author's judgement grounded in the seed articles, and the negative controls are questions the author judged no supplied policy covers.
* **Worlds** are throw-away databases. `dataset_full` publishes all 450 *synthetic* dataset policies **for evaluation only** (they are not approved policy); `dataset_safeguarded` adds the audit flags (conflict groups → NOVA tickets); `seeds_demo` is the labelled demo (40 seed articles live).
* The router was trained on the TRAIN/VALIDATION questions, so all-splits dataset numbers are optimistic; the **TEST-split** rows are held out. The AI-authored questions and negative controls are entirely new to the router.
* Small samples: differences of a few questions are noise.

## Results

| Set | n | accuracy | correct answers | incorrect answers | unnecessary tickets | withheld answers | correct tickets | missed tickets | correct other | other mismatch |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| dataset_full | dataset reliable+human_verified | 74 | 0.743 | 29 | 3 | 10 | 3 | 8 | 2 | 18 | 1 |
| dataset_full | dataset reliable+human_verified | TEST split only (held out from the router) | 11 | 0.636 | 5 | 2 | 1 | 0 | 2 | 0 | 0 | 1 |
| dataset_full | dataset provisional | 23 | 0.652 | 15 | 0 | 6 | 0 | 0 | 2 | 0 | 0 |
| dataset_safeguarded | dataset reliable+human_verified | 74 | 0.378 | 0 | 0 | 40 | 3 | 10 | 0 | 18 | 3 |
| dataset_safeguarded | dataset reliable+human_verified | TEST split only (held out from the router) | 11 | 0.182 | 0 | 0 | 7 | 0 | 2 | 0 | 0 | 2 |
| seeds_demo | AI-authored (unverified) | 53 | 0.698 | 26 | 1 | 10 | 1 | 6 | 0 | 5 | 4 |
| seeds_demo | NEGATIVE CONTROLS (must never be answered) | 28 | 1.0 | 0 | 0 | 0 | 0 | 0 | 0 | 28 | 0 |
| dataset_full | NEGATIVE CONTROLS (must never be answered) | 28 | 0.929 | 0 | 2 | 0 | 0 | 0 | 0 | 26 | 0 |
| dataset_safeguarded | NEGATIVE CONTROLS (must never be answered) | 28 | 0.964 | 0 | 1 | 0 | 0 | 0 | 0 | 27 | 0 |

Rates: **dataset_full | dataset reliable+human_verified** — answer precision 0.906, answer recall 0.674, unnecessary-ticket rate 0.233, missed-ticket rate 0.2; **dataset_full | dataset reliable+human_verified | TEST split only (held out from the router)** — answer precision 0.714, answer recall 0.714, unnecessary-ticket rate 0.143, missed-ticket rate 0.0; **dataset_full | dataset provisional** — answer precision 1.0, answer recall 0.714, unnecessary-ticket rate 0.286, missed-ticket rate 1.0; **dataset_safeguarded | dataset reliable+human_verified** — answer precision None, answer recall 0.0, unnecessary-ticket rate 0.93, missed-ticket rate 0.0, conflict-caused tickets 30; **dataset_safeguarded | dataset reliable+human_verified | TEST split only (held out from the router)** — answer precision None, answer recall 0.0, unnecessary-ticket rate 1.0, missed-ticket rate 0.0, conflict-caused tickets 6; **seeds_demo | AI-authored (unverified)** — answer precision 0.963, answer recall 0.684, unnecessary-ticket rate 0.263, missed-ticket rate 0.0; **seeds_demo | NEGATIVE CONTROLS (must never be answered)** — answer precision None, answer recall None, unnecessary-ticket rate None, missed-ticket rate None; **dataset_full | NEGATIVE CONTROLS (must never be answered)** — answer precision 0.0, answer recall None, unnecessary-ticket rate None, missed-ticket rate None; **dataset_safeguarded | NEGATIVE CONTROLS (must never be answered)** — answer precision 0.0, answer recall None, unnecessary-ticket rate None, missed-ticket rate None

## Threshold sweep (`answer_threshold`)

| threshold | dataset all-splits acc | dataset TEST acc | AI-authored acc | AI unnecessary tickets | AI missed tickets | AI wrong-source answers | **unanswerable questions wrongly answered: demo KB / dataset KB** |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 0.15 | 0.865 | 0.727 (n=11) | 0.849 | 1 | 0 | 4 | 16 / 16 |
| 0.2 | 0.865 | 0.727 (n=11) | 0.83 | 2 | 0 | 2 | 11 / 8 |
| 0.25 | 0.838 | 0.727 (n=11) | 0.811 | 4 | 0 | 1 | 7 / 6 |
| 0.3 | 0.797 | 0.636 (n=11) | 0.736 | 8 | 0 | 1 | 2 / 4 |
| 0.35 | 0.743 | 0.636 (n=11) | 0.698 | 10 | 0 | 1 | 0 / 2 |
| 0.4 | 0.703 | 0.545 (n=11) | 0.642 | 14 | 0 | 0 | 0 / 1 |
| 0.45 | 0.662 | 0.545 (n=11) | 0.434 | 25 | 0 | 0 | 0 / 0 |
| 0.5 | 0.514 | 0.455 (n=11) | 0.321 | 31 | 0 | 0 | 0 / 0 |
| 0.6 | 0.392 | 0.182 (n=11) | 0.208 | 37 | 0 | 0 | 0 / 0 |

### Decision

**No change.** The current `answer_threshold` (0.35) is kept: no candidate met the rule — a candidate must gain >= 0.05 accuracy on ('ai_authored', 'dataset_all') with held-out loss <= 0.02, AND answer no more negative-control questions than the current setting.

Candidates blocked by the safety rule (they would answer more unanswerable questions): `0.15` (+{'neg_seeds': 16, 'neg_dataset': 14}); `0.2` (+{'neg_seeds': 11, 'neg_dataset': 6}); `0.25` (+{'neg_seeds': 7, 'neg_dataset': 4}); `0.3` (+{'neg_seeds': 2, 'neg_dataset': 2})

*History (disclosed):* a first sweep **without** negative controls concluded that lowering the threshold to 0.20 was justified (+13 accuracy points) and it was briefly applied. Adding the negative controls showed that setting answers up to 11 of 28 questions no policy covers, so it was reverted and the safety rule above was added. The shipped value never changed from 0.35.

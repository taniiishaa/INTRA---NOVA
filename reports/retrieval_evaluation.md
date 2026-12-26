# NOVA retrieval evaluation

Generated 2026-10-03T12:09:23 | 450 supplied policies indexed (evaluation view: ALL statuses; production serves PUBLISHED only) | semantic backend `lsa` (LSA: not a neural model)

Split sizes {'train': 385, 'validation': 85, 'test': 80}. Weights/thresholds tuned by grouped 5-fold CV over TRAIN+VALIDATION; VALIDATION shown with a TRAIN-only router; TEST scored once (router on TRAIN+VALIDATION).

Chosen weights `{'lexical': 0.2, 'semantic': 0.2, 'meta': 0.3}`; decision params `{'answer_threshold': 0.35, 'unsupported_conf': 0.5, 'clarify_conf': 0.6, 'min_informative_tokens': 2}`.

## VALIDATION (63 answerable rows, only 17 distinct texts)

| method | Top-1 | Top-3 | Top-5 | MRR | P@5 | R@5 | **category Top-1** | category hit@3 | category MRR |
|---|---|---|---|---|---|---|---|---|---|
| lexical | 0.000 | 0.063 | 0.095 | 0.061 | 0.019 | 0.095 | **0.587** | 0.698 | 0.643 |
| semantic | 0.000 | 0.079 | 0.127 | 0.080 | 0.025 | 0.127 | **0.635** | 0.857 | 0.728 |
| hybrid | 0.032 | 0.063 | 0.095 | 0.111 | 0.019 | 0.095 | **0.746** | 0.746 | 0.774 |

Policy-exact chance ceiling (random pick inside correct category): Top-1 0.038, Top-5 0.189.

Scope decision (unsupported / vague / in-scope): accuracy 0.929 vs majority baseline 0.788; macro-F1 0.884; distribution {'clarify': 7, 'in_scope': 67, 'unsupported': 11}.
Per class: unsupported P=1.00 R=1.00; clarify P=0.54 R=1.00; in_scope P=1.00 R=0.91.
Answer-reliability gate (score>=threshold <=> top-1 category correct): balanced accuracy 0.810; top-1 category correct for 0.746 of in-scope rows; NOVA would answer 0.463.
Legacy 4-way outcome accuracy 0.482 vs majority 0.588 (NOT a valid target: identical texts have conflicting labels). Router category acc 0.588, scope acc 0.788.

## TEST (66 answerable rows, only 21 distinct texts)

| method | Top-1 | Top-3 | Top-5 | MRR | P@5 | R@5 | **category Top-1** | category hit@3 | category MRR |
|---|---|---|---|---|---|---|---|---|---|
| lexical | 0.000 | 0.076 | 0.091 | 0.062 | 0.018 | 0.091 | **0.545** | 0.545 | 0.545 |
| semantic | 0.030 | 0.045 | 0.136 | 0.085 | 0.027 | 0.136 | **0.742** | 0.742 | 0.758 |
| hybrid | 0.030 | 0.045 | 0.136 | 0.108 | 0.027 | 0.136 | **0.742** | 0.742 | 0.742 |

Policy-exact chance ceiling (random pick inside correct category): Top-1 0.038, Top-5 0.189.

Scope decision (unsupported / vague / in-scope): accuracy 0.975 vs majority baseline 0.975; macro-F1 0.494; distribution {'in_scope': 78, 'unsupported': 2}.
Per class: unsupported P=0.00 R=0.00; clarify P=0.00 R=0.00; in_scope P=0.97 R=1.00.
Answer-reliability gate (score>=threshold <=> top-1 category correct): balanced accuracy 0.609; top-1 category correct for 0.744 of in-scope rows; NOVA would answer 0.462.
Legacy 4-way outcome accuracy 0.500 vs majority 0.688 (NOT a valid target: identical texts have conflicting labels). Router category acc 0.725, scope acc 0.975.

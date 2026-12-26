# ============================================================
# TESTS: retrieval evaluation harness (protocol integrity, not score thresholds)
# ============================================================
import json

from sqlalchemy import select

from backend.retrieval import evaluation as ev
from database.models import LabeledQuery


def test_evaluation_report_has_all_methods_metrics_and_clean_protocol(ctx, tmp_path, monkeypatch):
    monkeypatch.setattr(ev, "tune", lambda index, rows, preds: (ev.DEFAULT_WEIGHTS, ev.DecisionParams()))   # skip the grid: protocol test
    rep = ev.run_evaluation(ctx.db(), tmp_path)
    assert rep["sizes"] == {"train": 385, "validation": 85, "test": 80}
    for split in ("validation", "test"):
        for m in ("lexical", "semantic", "hybrid"):
            r = rep["splits"][split]["retrieval"][m]
            for k in ("top1_accuracy", "top3_accuracy", "top5_accuracy", "mrr", "precision@5", "recall@5",
                      "category_top1_accuracy", "chance_ceiling_top1"):
                assert 0.0 <= r[k] <= 1.0
        d = rep["splits"][split]["decision"]
        assert {"scope", "answer_reliability", "noisy_4way_majority_baseline"} <= set(d)
    assert (tmp_path / "retrieval_evaluation.md").exists() and json.loads((tmp_path / "retrieval_evaluation.json").read_text())
    assert "TEST scored once" in (tmp_path / "retrieval_evaluation.md").read_text()


def test_test_split_is_never_used_for_fitting_or_indexing(ctx, monkeypatch):
    db = ctx.db()
    test_texts = {q.query_text for q in db.scalars(select(LabeledQuery).where(LabeledQuery.split == "TEST"))}
    seen = []
    from backend.retrieval import router as rt
    orig = rt.QueryRouter.fit
    monkeypatch.setattr(rt.QueryRouter, "fit", lambda self, rows, kb=None: (seen.extend(r["query_text"] for r in rows), orig(self, rows, kb))[1])
    from backend.retrieval import manager
    manager.invalidate()
    manager.get_router(db)                                                    # production router
    assert seen and not (set(seen) & test_texts)
    index_text = " ".join(d["title"] + d["content"] for d in manager.get_index(db).docs).lower()
    long_queries = [t for t in test_texts if len(t) >= 30]
    assert long_queries and all(t.lower() not in index_text for t in long_queries)      # test queries are not knowledge articles


def test_hybrid_beats_lexical_at_category_retrieval_on_validation(ctx):
    """Guards the claim we make in the report; if retrieval regresses this fails loudly."""
    db = ctx.db()
    docs = ev.load_eval_docs(db)
    from backend.retrieval.index import KnowledgeIndex
    index = KnowledgeIndex(docs)
    train, val = ev.load_queries(db, "TRAIN"), ev.load_queries(db, "VALIDATION")
    router = ev.QueryRouter().fit(train, ev.kb_examples(docs))
    preds = [router.predict(q["query_text"]) for q in val]
    lex = ev.retrieval_metrics(index, val, "lexical", None, preds)["category_top1_accuracy"]
    hyb = ev.retrieval_metrics(index, val, "hybrid", ev.DEFAULT_WEIGHTS, preds)["category_top1_accuracy"]
    assert hyb > lex

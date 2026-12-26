"""Measure NOVA / knowledge-base performance on a realistic database (490 policies, ~1,700 flags) in a throw-away SQLite file.

    python -m scripts.benchmark [--questions 150]

Reports wall-clock milliseconds for: application start, cold first answer (router + index build), warm answers (p50/p95/max),
index rebuild after a publication, and the admin knowledge-quality calls, plus the NUMBER OF SQL STATEMENTS each admin call issues
(the stable signal for N+1 problems; timings vary by machine).
"""
import argparse
import json
import os
import statistics
import tempfile
import time
from pathlib import Path

os.environ.setdefault("PASSWORD_HASH_METHOD", "pbkdf2:sha256:1000")
os.environ.setdefault("FLASK_SECRET_KEY", "benchmark")

from sqlalchemy import event, select

from backend.config import ROOT, Config
from backend.retrieval import nova_eval as ne


class QueryCounter:
    """Counts SQL statements executed on the active engine inside a `with` block."""
    def __init__(self):
        self.n = 0

    def __enter__(self):
        from database.session import get_engine
        self.engine = get_engine()
        event.listen(self.engine, "before_cursor_execute", self._hit)
        return self

    def _hit(self, *a):
        self.n += 1

    def __exit__(self, *exc):
        event.remove(self.engine, "before_cursor_execute", self._hit)


def ms(fn):
    t = time.perf_counter()
    out = fn()
    return round((time.perf_counter() - t) * 1000, 1), out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--questions", type=int, default=150)
    ap.add_argument("--dataset-dir", default=str(ROOT / "seed_data"))
    ap.add_argument("--out", default=str(ROOT / "reports"))
    a = ap.parse_args(argv)
    cfg = Config.load({"LLM_PROVIDER": "none", "TESTING": True})
    work = Path(tempfile.mkdtemp(prefix="bench_"))
    res = {}
    res["world_build_ms"], _ = ms(lambda: ne.build_world("dataset_safeguarded", Path(a.dataset_dir), work))
    ne.build_world("dataset_safeguarded", Path(a.dataset_dir), work)
    from backend.app import create_app
    from backend.knowledge import kb_review, policy_service as ps
    from backend.retrieval import manager
    from backend.services import ops_monitor
    from database.models import Policy, User
    from database.session import session_scope
    run_url = f"sqlite:///{work / 'dataset_safeguarded.run.db'}"
    res["app_start_ms"], _ = ms(lambda: create_app({"DATABASE_URL": run_url, "TESTING": True, "LLM_PROVIDER": "none", "SECRET_KEY": "x"}))

    qs = ne.load_dataset_questions(Path(a.out).parent / "evaluation")[: a.questions]
    with session_scope() as db:
        user = ne._employee(db)
        from backend.agents.orchestrator import NovaOrchestrator
        manager.invalidate()
        res["cold_first_answer_ms"], _ = ms(lambda: NovaOrchestrator(db, cfg).handle(user, qs[0]["text"]))
        db.commit()
        lat = []
        for q in qs[1:]:
            t, _ = ms(lambda: NovaOrchestrator(db, cfg).handle(user, q["text"]))
            db.commit()
            lat.append(t)
        res["warm_answer_ms"] = {"n": len(lat), "p50": round(statistics.median(lat), 1), "p95": round(sorted(lat)[int(len(lat) * .95)], 1), "max": max(lat)}
        t, _ = ms(lambda: [ps.knowledge_fingerprint(db) for _ in range(20)])
        res["knowledge_fingerprint_ms"] = round(t / 20, 2)

        sup = next(u for u in db.scalars(select(User)) if u.admin_profile and u.admin_profile.can_view_all)
        pending = next(p for p in db.scalars(select(Policy).where(Policy.source_type == "project_seed")).unique())
        if pending.versions[-1].status in ("DRAFT", "PENDING_REVIEW"):
            ps.approve_and_publish(db, pending.versions[-1], sup, "benchmark")     # a publication invalidates the index
        db.commit()
        res["index_rebuild_after_publish_ms"], _ = ms(lambda: manager.get_index(db, cfg["EMBEDDING_BACKEND"]))

        admin = {}
        for name, fn in (("summary", lambda: kb_review.summary(db)), ("list_groups", lambda: kb_review.list_groups(db)),
                         ("group_detail", lambda: kb_review.group_detail(db, kb_review.list_groups(db)[0]["group_key"])),
                         ("export_worksheet", lambda: kb_review.export_worksheet(db)), ("ops_summary", lambda: ops_monitor.ops_summary(db))):
            with QueryCounter() as qc:
                t, _ = ms(fn)
            admin[name] = {"ms": t, "sql_statements": qc.n}
        res["admin_calls"] = admin
    out = Path(a.out)
    (out / "benchmark.json").write_text(json.dumps(res, indent=2))
    print(json.dumps(res, indent=2))


if __name__ == "__main__":
    main()

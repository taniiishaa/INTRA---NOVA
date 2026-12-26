"""Background worker: automatic SLA monitoring (+ external news refresh).

    python -m scripts.worker                 # run forever (Ctrl-C / SIGTERM to stop)
    python -m scripts.worker --once          # a single pass (cron friendly)
    python -m scripts.worker --interval 120  # seconds between passes (default 300)

Every pass runs the SLA Agent (warnings -> overdue -> escalation/reassignment -> notifications). If EXTERNAL_NEWS_FEEDS is set,
feeds are refreshed at most every NEWS_REFRESH_MINUTES. Run it as a service next to the web app; cron alternative:
    */5 * * * * cd /opt/intra && python -m scripts.worker --once
"""
import argparse
import logging
import signal
import time
from datetime import datetime, timedelta

from backend.agents.sla_agent import SLAAgent
from backend.config import Config
from backend.services import news_service
from database.session import init_engine, session_scope

log = logging.getLogger("intra.worker")


def run_once(cfg, state):
    with session_scope() as db:
        res = SLAAgent(db, cfg["SLA_DEFAULT_HOURS"]).sweep()
    log.info("SLA sweep: %s", res)
    feeds = cfg.get("EXTERNAL_NEWS_FEEDS") or []
    every = timedelta(minutes=int(cfg.get("NEWS_REFRESH_MINUTES", 30)))
    if feeds and (state.get("news") is None or datetime.utcnow() - state["news"] >= every):
        with session_scope() as db:
            out = news_service.refresh_external(db, feeds)
        state["news"] = datetime.utcnow()
        log.info("news refresh: %s", out)
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--once", action="store_true")
    ap.add_argument("--interval", type=int, default=300)
    a = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    cfg = Config.load()
    init_engine(cfg["DATABASE_URL"])
    state, stop = {}, {"flag": False}
    signal.signal(signal.SIGTERM, lambda *_: stop.update(flag=True))
    signal.signal(signal.SIGINT, lambda *_: stop.update(flag=True))
    while True:
        try:
            run_once(cfg, state)
        except Exception:                      # keep the worker alive; the next pass retries
            log.exception("worker pass failed")
        if a.once or stop["flag"]:
            break
        for _ in range(a.interval):
            if stop["flag"]:
                return
            time.sleep(1)


if __name__ == "__main__":
    main()

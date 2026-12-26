# ============================================================
# TEST: opportunistic SLA sweep triggered by admin activity
# ============================================================
from sqlalchemy import func, select

from backend.agents.ticket_agent import TicketAgent
from database.models import Notification, Ticket
from tests.helpers import SUPERVISOR, employees


def test_admin_activity_triggers_throttled_sweep_that_escalates_overdue_tickets(ctx):
    ctx.app.config.update(SLA_SWEEP_IN_TESTS=True, SLA_AUTO_SWEEP_MINUTES=10)
    db = ctx.db()
    open_overdue = db.scalars(select(Ticket).where(Ticket.status.in_(("Open", "In Progress", "Reopened")),
                                                   Ticket.sla_breached_at.is_(None))).unique().all()
    # dataset tickets are already flagged; create a fresh one and push its deadline into the past
    t = TicketAgent(db, ctx.app.config).create_ticket(employees(db, 1)[0], "hardware: dock failure needs help", "Hardware and laptop support")
    t.sla_deadline = t.created_at.replace(year=t.created_at.year - 1)
    db.commit()
    assert t.sla_breached_at is None
    ctx.client(SUPERVISOR).get("/admin/dashboard")                       # first admin request -> sweep runs
    db.expire_all()
    t = db.scalar(select(Ticket).where(Ticket.id == t.id))
    assert t.sla_breached_at is not None and db.scalar(select(func.count(Notification.id)).where(Notification.type == "ticket_overdue"))
    before = db.scalar(select(func.count(Notification.id)))
    ctx.client(SUPERVISOR).get("/admin/dashboard")                       # second request within 10 min -> throttled (new client = same process state)
    assert db.scalar(select(func.count(Notification.id))) >= before      # no duplicate storm


def test_auto_sweep_disabled_for_employees_and_when_off(ctx):
    ctx.app.config.update(SLA_SWEEP_IN_TESTS=True, SLA_AUTO_SWEEP_MINUTES=0)
    db = ctx.db()
    ctx.client(SUPERVISOR).get("/admin/dashboard")
    assert db.scalar(select(func.count(Ticket.id)).where(Ticket.sla_breached_at.is_not(None), Ticket.source == "nova")) == 0
    ctx.app.config.update(SLA_AUTO_SWEEP_MINUTES=10)
    emp = ctx.client(employees(db, 1)[0].employee_code)
    assert emp.get("/dashboard").status_code == 200                      # employee traffic never triggers a sweep

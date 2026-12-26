"""Small query helpers shared by tests."""
from sqlalchemy import select

from database.models import AdminProfile, AdminSpecialization, Policy, Ticket, User

QUESTION_KNOWN = "How do I reset my password?"
QUESTION_UNKNOWN = "The quantum projector in the boardroom flickers when the HDMI-3 adapter is attached"


def employees(db, n=2, exclude=()):
    q = select(User).where(User.employee_code.like("EMP0%"), User.status == "active").order_by(User.employee_code)
    out = [u for u in db.scalars(q).unique() if u.profile.employment_status in ("active", "on_leave", None)
           and u.employee_code not in exclude and not u.is_admin]
    return out[:n]


def admin_for(db, specialization):
    q = (select(AdminProfile).join(AdminSpecialization).join(User, User.id == AdminProfile.user_id)
         .where(AdminSpecialization.specialization == specialization, User.status == "active",
                AdminProfile.availability_status.in_(("Available", "Busy"))).order_by(AdminProfile.admin_code))
    return db.scalars(q).unique().first()


def supervisor(db):
    return db.scalars(select(AdminProfile).where(AdminProfile.can_view_all.is_(True))).unique().first()


def ticket(db, code):
    return db.scalar(select(Ticket).where(Ticket.ticket_code == code))


from conftest import TEST_PASSWORD

SUPERVISOR_PW = TEST_PASSWORD
SUPERVISOR = "ADM0001"       # supervisor designated by the importer (--supervisors, default ADM0001)


def admin_login_code(db, specialization="Hardware"):
    """Admins sign in with their Admin ID (ADM####)."""
    return admin_for(db, specialization).admin_code


def supervisor_user(db):
    return db.scalar(select(User).join(AdminProfile, AdminProfile.user_id == User.id).where(AdminProfile.admin_code == SUPERVISOR))

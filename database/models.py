"""INTRA relational schema (SQLAlchemy 2.0, portable across SQLite / PostgreSQL).

Design notes
------------
* Timestamps are naive UTC (``utcnow``). Dataset timestamps are stored as supplied.
* Status columns are plain strings guarded by CHECK constraints (portable, and
  avoids PostgreSQL ENUM migration pain).
* Policy *status lives on the version*. A policy is authoritative only through
  ``Policy.published_version_id`` -> a PolicyVersion whose status is PUBLISHED.
* Deleting a conversation hard-deletes its messages (ON DELETE CASCADE); logs and
  tickets that referenced it keep their rows but lose the link (SET NULL).
"""
from datetime import datetime, timezone

from sqlalchemy import (JSON, Boolean, CheckConstraint, Date, DateTime, Float,
                        ForeignKey, Index, Integer, String, Text, UniqueConstraint)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class Base(DeclarativeBase):
    pass


# ----------------------------------------------------------------- constants
POLICY_STATUSES = ("DRAFT", "PENDING_REVIEW", "APPROVED", "PUBLISHED", "ARCHIVED", "REJECTED")
TICKET_STATUSES = ("Open", "In Progress", "Resolved", "Closed", "Reopened")
TICKET_PRIORITIES = ("Low", "Medium", "High", "Critical")
ACCOUNT_STATUSES = ("active", "inactive", "suspended")
AVAILABILITY = ("Available", "Busy", "On Leave", "Offline")
REQUEST_STATUSES = ("PENDING", "APPROVED", "REJECTED")


def _check(col: str, values, name: str) -> CheckConstraint:
    quoted = ", ".join(f"'{v}'" for v in values)
    return CheckConstraint(f"{col} IN ({quoted})", name=name)


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)


# ------------------------------------------------------------ identity / org
class Role(Base):
    __tablename__ = "roles"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(30), unique=True, nullable=False)  # employee | admin


class Department(Base):
    __tablename__ = "departments"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120), unique=True, nullable=False)


class User(Base, TimestampMixin):
    """Login identity for BOTH employees and admins (one row each)."""
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    employee_code: Mapped[str] = mapped_column(String(32), unique=True, index=True, nullable=False)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role_id: Mapped[int] = mapped_column(ForeignKey("roles.id"), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(20), default="active", nullable=False)
    must_change_password: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    failed_logins: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    locked_until: Mapped[datetime | None] = mapped_column(DateTime)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime)
    source: Mapped[str] = mapped_column(String(40), default="dataset", nullable=False)

    role: Mapped[Role] = relationship(lazy="joined")
    profile: Mapped["EmployeeProfile"] = relationship(back_populates="user", uselist=False,
                                                      foreign_keys="EmployeeProfile.user_id",
                                                      cascade="all, delete-orphan", lazy="joined")
    admin_profile: Mapped["AdminProfile"] = relationship(back_populates="user", uselist=False,
                                                         cascade="all, delete-orphan", lazy="joined")
    __table_args__ = (_check("status", ACCOUNT_STATUSES, "ck_users_status"),)

    @property
    def is_admin(self) -> bool:
        return self.role is not None and self.role.name == "admin"


class EmployeeProfile(Base, TimestampMixin):
    __tablename__ = "employee_profiles"
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    first_name: Mapped[str] = mapped_column(String(100), nullable=False)
    surname: Mapped[str] = mapped_column(String(100), default="", nullable=False)
    gender: Mapped[str | None] = mapped_column(String(20))
    designation: Mapped[str] = mapped_column(String(120), default="", nullable=False)
    department_id: Mapped[int | None] = mapped_column(ForeignKey("departments.id"), index=True)
    team: Mapped[str | None] = mapped_column(String(120))
    work_location: Mapped[str | None] = mapped_column(String(120))
    phone: Mapped[str] = mapped_column(String(40), default="", nullable=False)
    date_of_joining: Mapped[datetime | None] = mapped_column(Date)
    employment_status: Mapped[str | None] = mapped_column(String(30))
    manager_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    avatar_type: Mapped[str] = mapped_column(String(20), default="default", nullable=False)  # male|female|default|upload
    avatar_path: Mapped[str | None] = mapped_column(String(255))
    bio: Mapped[str] = mapped_column(String(500), default="", nullable=False)

    user: Mapped[User] = relationship(back_populates="profile", foreign_keys=[user_id])
    department: Mapped[Department | None] = relationship(lazy="joined")

    @property
    def full_name(self) -> str:
        return f"{self.first_name} {self.surname}".strip()


class AdminProfile(Base, TimestampMixin):
    __tablename__ = "admin_profiles"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), unique=True, nullable=False)
    admin_code: Mapped[str] = mapped_column(String(20), unique=True, nullable=False)   # ADM0001
    availability_status: Mapped[str] = mapped_column(String(20), default="Available", nullable=False)
    workload_limit: Mapped[int] = mapped_column(Integer, default=10, nullable=False)
    can_view_all: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)  # supervisor/super-admin

    user: Mapped[User] = relationship(back_populates="admin_profile")
    specializations: Mapped[list["AdminSpecialization"]] = relationship(
        back_populates="admin", cascade="all, delete-orphan", lazy="selectin")
    __table_args__ = (_check("availability_status", AVAILABILITY, "ck_admin_availability"),)


class AdminSpecialization(Base):
    __tablename__ = "admin_specializations"
    id: Mapped[int] = mapped_column(primary_key=True)
    admin_id: Mapped[int] = mapped_column(ForeignKey("admin_profiles.id", ondelete="CASCADE"), nullable=False)
    specialization: Mapped[str] = mapped_column(String(80), nullable=False)
    admin: Mapped[AdminProfile] = relationship(back_populates="specializations")
    __table_args__ = (UniqueConstraint("admin_id", "specialization", name="uq_admin_spec"),
                      Index("ix_admin_spec_name", "specialization"))


# ----------------------------------------------------------------- knowledge
class PolicyCategory(Base):
    """Category shared by policies and tickets. ``specialization`` drives ticket routing."""
    __tablename__ = "policy_categories"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120), unique=True, nullable=False)
    specialization: Mapped[str | None] = mapped_column(String(80))
    mapping_source: Mapped[str] = mapped_column(String(40), default="admin_dataset", nullable=False)


class Policy(Base, TimestampMixin):
    """Stable identity of a knowledge article; content lives in versions."""
    __tablename__ = "policies"
    id: Mapped[int] = mapped_column(primary_key=True)
    policy_code: Mapped[str] = mapped_column(String(32), unique=True, index=True, nullable=False)  # POL0001
    category_id: Mapped[int | None] = mapped_column(ForeignKey("policy_categories.id"), index=True)
    subcategory: Mapped[str | None] = mapped_column(String(120))
    department_owner: Mapped[str | None] = mapped_column(String(120))
    source_type: Mapped[str] = mapped_column(String(60), default="dataset", nullable=False)
    source_ticket_id: Mapped[int | None] = mapped_column(ForeignKey("tickets.id", ondelete="SET NULL"))
    published_version_id: Mapped[int | None] = mapped_column(
        ForeignKey("policy_versions.id", ondelete="SET NULL", use_alter=True, name="fk_policy_published_version"))

    category: Mapped[PolicyCategory | None] = relationship(lazy="joined")
    versions: Mapped[list["PolicyVersion"]] = relationship(
        back_populates="policy", foreign_keys="PolicyVersion.policy_id",
        order_by="PolicyVersion.version_number", cascade="all, delete-orphan")
    published_version: Mapped["PolicyVersion | None"] = relationship(
        foreign_keys=[published_version_id], post_update=True, lazy="joined")


class PolicyVersion(Base):
    __tablename__ = "policy_versions"
    id: Mapped[int] = mapped_column(primary_key=True)
    policy_id: Mapped[int] = mapped_column(ForeignKey("policies.id", ondelete="CASCADE"), nullable=False, index=True)
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    version_label: Mapped[str | None] = mapped_column(String(20))       # e.g. "v1.8" as supplied
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    summary: Mapped[str] = mapped_column(Text, default="", nullable=False)
    content: Mapped[str] = mapped_column(Text, default="", nullable=False)     # policy_text
    short_answer: Mapped[str] = mapped_column(Text, default="", nullable=False)
    solution_steps: Mapped[str] = mapped_column(Text, default="", nullable=False)  # ' | ' separated
    prerequisites: Mapped[str] = mapped_column(Text, default="", nullable=False)
    escalation_conditions: Mapped[str] = mapped_column(Text, default="", nullable=False)
    keywords: Mapped[str] = mapped_column(Text, default="", nullable=False)
    priority: Mapped[str | None] = mapped_column(String(20))
    applicable_roles: Mapped[str | None] = mapped_column(String(120))
    status: Mapped[str] = mapped_column(String(20), default="DRAFT", nullable=False, index=True)
    source: Mapped[str] = mapped_column(String(60), default="dataset", nullable=False)
    change_note: Mapped[str] = mapped_column(Text, default="", nullable=False)
    effective_from: Mapped[datetime | None] = mapped_column(Date)
    review_date: Mapped[datetime | None] = mapped_column(Date)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    reviewed_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime)
    published_at: Mapped[datetime | None] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)

    policy: Mapped[Policy] = relationship(back_populates="versions", foreign_keys=[policy_id])
    __table_args__ = (UniqueConstraint("policy_id", "version_number", name="uq_policy_version"),
                      _check("status", POLICY_STATUSES, "ck_policy_version_status"))



class PolicyReviewFlag(Base):
    """Data-quality flag raised by the KB audit (conflict group, exact duplicate...). Never deletes or edits a policy.

    An OPEN CONFLICT_GROUP flag means: several policies of one scenario carry different requirements and a human has
    not yet decided.  ``group_key`` ties the members together.  See backend/knowledge/kb_quality.py.
    """
    __tablename__ = "policy_review_flags"
    id: Mapped[int] = mapped_column(primary_key=True)
    policy_code: Mapped[str] = mapped_column(ForeignKey("policies.policy_code", ondelete="CASCADE"), nullable=False, index=True)
    flag_type: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    group_key: Mapped[str] = mapped_column(String(300), default="", nullable=False)
    detail: Mapped[str] = mapped_column(Text, default="", nullable=False)
    status: Mapped[str] = mapped_column(String(12), default="OPEN", nullable=False, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    resolved_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime)
    resolution_note: Mapped[str] = mapped_column(Text, default="", nullable=False)
    __table_args__ = (UniqueConstraint("policy_code", "flag_type", "group_key", name="uq_policy_flag"),
                      _check("status", ("OPEN", "RESOLVED", "DISMISSED"), "ck_policy_flag_status"))


class PolicyDuplicateLink(Base):
    """Reversible 'this record is an exact duplicate of that canonical record' (nothing is deleted or merged)."""
    __tablename__ = "policy_duplicate_links"
    id: Mapped[int] = mapped_column(primary_key=True)
    duplicate_policy_code: Mapped[str] = mapped_column(ForeignKey("policies.policy_code", ondelete="CASCADE"), nullable=False, index=True)
    canonical_policy_code: Mapped[str] = mapped_column(ForeignKey("policies.policy_code", ondelete="CASCADE"), nullable=False, index=True)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    reverted_at: Mapped[datetime | None] = mapped_column(DateTime)        # NULL = active
    reverted_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    __table_args__ = (CheckConstraint("duplicate_policy_code <> canonical_policy_code", name="ck_dup_link_self"),)


# ------------------------------------------------------------- conversations
class Conversation(Base):
    __tablename__ = "conversations"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(120), default="New Chat", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)
    messages: Mapped[list["Message"]] = relationship(back_populates="conversation", cascade="all, delete-orphan",
                                                     passive_deletes=True, order_by="Message.id")


class Message(Base):
    __tablename__ = "messages"
    id: Mapped[int] = mapped_column(primary_key=True)
    conversation_id: Mapped[int] = mapped_column(ForeignKey("conversations.id", ondelete="CASCADE"),
                                                 nullable=False, index=True)
    role: Mapped[str] = mapped_column(String(20), nullable=False)          # user | assistant
    content: Mapped[str] = mapped_column(Text, nullable=False)
    response_type: Mapped[str | None] = mapped_column(String(30))          # answer|ticket|clarify|unsupported|smalltalk
    meta: Mapped[dict | None] = mapped_column(JSON)                        # retrieved ids, scores, agent trace
    ticket_id: Mapped[int | None] = mapped_column(ForeignKey("tickets.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    conversation: Mapped[Conversation] = relationship(back_populates="messages")
    __table_args__ = (_check("role", ("user", "assistant"), "ck_message_role"),)


# ------------------------------------------------------------------- tickets
class Ticket(Base):
    __tablename__ = "tickets"
    id: Mapped[int] = mapped_column(primary_key=True)
    ticket_code: Mapped[str] = mapped_column(String(20), unique=True, index=True, nullable=False)
    creator_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    category_id: Mapped[int | None] = mapped_column(ForeignKey("policy_categories.id"), index=True)
    subcategory: Mapped[str | None] = mapped_column(String(120))
    ticket_type: Mapped[str] = mapped_column(String(30), default="incident", nullable=False)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    priority: Mapped[str] = mapped_column(String(20), default="Medium", nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="Open", nullable=False, index=True)
    source: Mapped[str] = mapped_column(String(30), default="nova", nullable=False)   # nova | manual | dataset | legacy
    conversation_id: Mapped[int | None] = mapped_column(ForeignKey("conversations.id", ondelete="SET NULL"))
    assigned_admin_id: Mapped[int | None] = mapped_column(ForeignKey("admin_profiles.id", ondelete="SET NULL"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)
    assigned_at: Mapped[datetime | None] = mapped_column(DateTime)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime)
    resolution_text: Mapped[str | None] = mapped_column(Text)
    time_taken_minutes: Mapped[float | None] = mapped_column(Float)
    # --- SLA state (deadlines computed from sla_rules at creation) ---
    sla_deadline: Mapped[datetime | None] = mapped_column(DateTime)
    sla_rule_id: Mapped[int | None] = mapped_column(ForeignKey("sla_rules.id", ondelete="SET NULL"))
    sla_warning_sent_at: Mapped[datetime | None] = mapped_column(DateTime)
    sla_breached_at: Mapped[datetime | None] = mapped_column(DateTime)
    escalation_level: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    reassignment_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    feedback_status: Mapped[str] = mapped_column(String(30), default="Not Requested", nullable=False)

    creator: Mapped[User] = relationship(foreign_keys=[creator_id], lazy="joined")
    category: Mapped[PolicyCategory | None] = relationship(lazy="joined")
    assigned_admin: Mapped[AdminProfile | None] = relationship(foreign_keys=[assigned_admin_id], lazy="joined")
    __table_args__ = (_check("status", TICKET_STATUSES, "ck_ticket_status"),
                      _check("priority", TICKET_PRIORITIES, "ck_ticket_priority"),
                      Index("ix_ticket_admin_status", "assigned_admin_id", "status"))


class TicketAssignment(Base):
    __tablename__ = "ticket_assignments"
    id: Mapped[int] = mapped_column(primary_key=True)
    ticket_id: Mapped[int] = mapped_column(ForeignKey("tickets.id", ondelete="CASCADE"), nullable=False, index=True)
    admin_id: Mapped[int | None] = mapped_column(ForeignKey("admin_profiles.id", ondelete="SET NULL"))
    assigned_by: Mapped[str] = mapped_column(String(60), default="routing_agent", nullable=False)
    reason: Mapped[str] = mapped_column(Text, default="", nullable=False)
    is_current: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    assigned_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    unassigned_at: Mapped[datetime | None] = mapped_column(DateTime)


class TicketStatusHistory(Base):
    __tablename__ = "ticket_status_history"
    id: Mapped[int] = mapped_column(primary_key=True)
    ticket_id: Mapped[int] = mapped_column(ForeignKey("tickets.id", ondelete="CASCADE"), nullable=False, index=True)
    old_status: Mapped[str | None] = mapped_column(String(20))
    new_status: Mapped[str] = mapped_column(String(20), nullable=False)
    actor_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    note: Mapped[str] = mapped_column(Text, default="", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)


class TicketComment(Base):
    __tablename__ = "ticket_comments"
    id: Mapped[int] = mapped_column(primary_key=True)
    ticket_id: Mapped[int] = mapped_column(ForeignKey("tickets.id", ondelete="CASCADE"), nullable=False, index=True)
    author_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    body: Mapped[str] = mapped_column(Text, nullable=False)
    is_internal: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    author: Mapped[User | None] = relationship(lazy="joined")


class TicketResolutionCandidate(Base):
    """AI/rule-drafted knowledge article awaiting human review. Never auto-published."""
    __tablename__ = "ticket_resolution_candidates"
    id: Mapped[int] = mapped_column(primary_key=True)
    candidate_code: Mapped[str] = mapped_column(String(20), unique=True, nullable=False)
    source_ticket_id: Mapped[int] = mapped_column(ForeignKey("tickets.id", ondelete="CASCADE"), nullable=False, index=True)
    category_id: Mapped[int | None] = mapped_column(ForeignKey("policy_categories.id"))
    proposed_title: Mapped[str] = mapped_column(String(300), nullable=False)
    sanitized_problem: Mapped[str] = mapped_column(Text, nullable=False)
    proposed_solution: Mapped[str] = mapped_column(Text, nullable=False)
    privacy_check_status: Mapped[str] = mapped_column(String(30), default="passed", nullable=False)
    quality_check_status: Mapped[str] = mapped_column(String(30), default="passed", nullable=False)
    approval_status: Mapped[str] = mapped_column(String(20), default="PENDING_REVIEW", nullable=False, index=True)
    generated_by: Mapped[str] = mapped_column(String(30), default="rule", nullable=False)
    reviewer_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime)
    review_note: Mapped[str] = mapped_column(Text, default="", nullable=False)
    published_policy_id: Mapped[int | None] = mapped_column(ForeignKey("policies.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    ticket: Mapped[Ticket] = relationship(lazy="joined")
    category: Mapped[PolicyCategory | None] = relationship(lazy="joined")
    __table_args__ = (_check("approval_status", ("PENDING_REVIEW", "APPROVED", "REJECTED"), "ck_candidate_status"),)


# ------------------------------------------------------- notifications etc.
class Notification(Base):
    __tablename__ = "notifications"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    type: Mapped[str] = mapped_column(String(40), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    related_type: Mapped[str | None] = mapped_column(String(30))
    related_id: Mapped[str | None] = mapped_column(String(40))
    url: Mapped[str | None] = mapped_column(String(300))
    is_read: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    read_at: Mapped[datetime | None] = mapped_column(DateTime)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    __table_args__ = (Index("ix_notif_user_state", "user_id", "is_read", "deleted_at"),)


class NotificationPreference(Base):
    __tablename__ = "notification_preferences"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    type: Mapped[str] = mapped_column(String(40), nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    __table_args__ = (UniqueConstraint("user_id", "type", name="uq_notif_pref"),)


class ProfileChangeRequest(Base):
    """One row per requested field change (name / email / phone)."""
    __tablename__ = "profile_change_requests"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    field_name: Mapped[str] = mapped_column(String(30), nullable=False)   # first_name|surname|email|phone
    old_value: Mapped[str | None] = mapped_column(String(255))
    new_value: Mapped[str] = mapped_column(String(255), nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="PENDING", nullable=False, index=True)
    reviewed_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime)
    review_note: Mapped[str] = mapped_column(Text, default="", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    user: Mapped[User] = relationship(foreign_keys=[user_id], lazy="joined")
    __table_args__ = (_check("status", REQUEST_STATUSES, "ck_pcr_status"),)


class Feedback(Base):
    __tablename__ = "feedback"
    id: Mapped[int] = mapped_column(primary_key=True)
    ticket_id: Mapped[int] = mapped_column(ForeignKey("tickets.id", ondelete="CASCADE"), unique=True, nullable=False)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    helpfulness: Mapped[int] = mapped_column(Integer, nullable=False)     # 1-5
    satisfaction: Mapped[int] = mapped_column(Integer, nullable=False)    # 1-5
    resolved_confirmed: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    comment: Mapped[str] = mapped_column(Text, default="", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    __table_args__ = (CheckConstraint("helpfulness BETWEEN 1 AND 5", name="ck_fb_help"),
                      CheckConstraint("satisfaction BETWEEN 1 AND 5", name="ck_fb_sat"))


class AdminPerformance(Base):
    """Aggregate per admin. Contains NO employee identity (anonymous by design)."""
    __tablename__ = "admin_performance"
    admin_id: Mapped[int] = mapped_column(ForeignKey("admin_profiles.id", ondelete="CASCADE"), primary_key=True)
    tickets_resolved: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    avg_resolution_minutes: Mapped[float | None] = mapped_column(Float)
    feedback_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    avg_helpfulness: Mapped[float | None] = mapped_column(Float)
    avg_satisfaction: Mapped[float | None] = mapped_column(Float)
    sla_met: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    sla_breached: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    reassigned_away: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    reopened: Mapped[int] = mapped_column(Integer, default=0, nullable=False)      # resolved tickets later reopened
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)


class SLARule(Base):
    """NULL category/priority/ticket_type = wildcard; the most specific active rule wins."""
    __tablename__ = "sla_rules"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    category_id: Mapped[int | None] = mapped_column(ForeignKey("policy_categories.id", ondelete="CASCADE"))
    priority: Mapped[str | None] = mapped_column(String(20))
    ticket_type: Mapped[str | None] = mapped_column(String(30))
    response_minutes: Mapped[int] = mapped_column(Integer, nullable=False)
    resolution_minutes: Mapped[int] = mapped_column(Integer, nullable=False)
    warning_pct: Mapped[int] = mapped_column(Integer, default=80, nullable=False)
    escalate_after_minutes: Mapped[int] = mapped_column(Integer, default=0, nullable=False)  # past deadline
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


# --------------------------------------------------------------------- logs
class KnowledgeRetrievalLog(Base):
    __tablename__ = "knowledge_retrieval_logs"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    conversation_id: Mapped[int | None] = mapped_column(ForeignKey("conversations.id", ondelete="SET NULL"), index=True)
    query_text: Mapped[str | None] = mapped_column(Text)            # scrubbed to NULL when conversation deleted
    detected_intent: Mapped[str | None] = mapped_column(String(60))
    detected_category: Mapped[str | None] = mapped_column(String(120))
    predicted_route: Mapped[str | None] = mapped_column(String(30))
    method: Mapped[str] = mapped_column(String(30), default="hybrid", nullable=False)
    results: Mapped[list | None] = mapped_column(JSON)              # [{policy_code, score, ...}]
    top_score: Mapped[float | None] = mapped_column(Float)
    outcome: Mapped[str] = mapped_column(String(30), nullable=False, index=True)
    latency_ms: Mapped[float | None] = mapped_column(Float)
    scrubbed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False, index=True)


class LLMResponseLog(Base):
    __tablename__ = "llm_response_logs"
    id: Mapped[int] = mapped_column(primary_key=True)
    retrieval_log_id: Mapped[int | None] = mapped_column(ForeignKey("knowledge_retrieval_logs.id", ondelete="SET NULL"))
    conversation_id: Mapped[int | None] = mapped_column(ForeignKey("conversations.id", ondelete="SET NULL"))
    provider: Mapped[str] = mapped_column(String(30), nullable=False)
    model: Mapped[str | None] = mapped_column(String(80))
    status: Mapped[str] = mapped_column(String(30), nullable=False)   # ok | fallback_extractive | error | rejected_ungrounded
    grounded: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    cited_policy_codes: Mapped[list | None] = mapped_column(JSON)
    latency_ms: Mapped[float | None] = mapped_column(Float)
    response_text: Mapped[str | None] = mapped_column(Text)           # scrubbed when conversation deleted
    error: Mapped[str | None] = mapped_column(Text)
    scrubbed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)


class AuditLog(Base):
    __tablename__ = "audit_logs"
    id: Mapped[int] = mapped_column(primary_key=True)
    actor_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    actor_label: Mapped[str | None] = mapped_column(String(60))
    action: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    entity_type: Mapped[str | None] = mapped_column(String(40))
    entity_id: Mapped[str | None] = mapped_column(String(40))
    detail: Mapped[dict | None] = mapped_column(JSON)
    ip_address: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False, index=True)


# ------------------------------------- labelled dataset (dev / evaluation only)
class LabeledQuery(Base):
    """Supplied employee queries with train/validation/test split. NEVER indexed as knowledge."""
    __tablename__ = "labeled_queries"
    id: Mapped[int] = mapped_column(primary_key=True)
    query_code: Mapped[str] = mapped_column(String(20), unique=True, nullable=False)
    split: Mapped[str] = mapped_column(String(12), nullable=False, index=True)
    employee_code: Mapped[str | None] = mapped_column(String(32))
    query_text: Mapped[str] = mapped_column(Text, nullable=False)
    intent: Mapped[str | None] = mapped_column(String(60))
    category: Mapped[str | None] = mapped_column(String(120))
    expected_policy_code: Mapped[str | None] = mapped_column(String(32))
    expected_answer_type: Mapped[str] = mapped_column(String(30), nullable=False)
    expected_ticket_required: Mapped[bool] = mapped_column(Boolean, nullable=False)
    difficulty: Mapped[str | None] = mapped_column(String(20))
    language_style: Mapped[str | None] = mapped_column(String(30))
    __table_args__ = (_check("split", ("TRAIN", "VALIDATION", "TEST"), "ck_lq_split"),)


class QueryPolicyMapping(Base):
    __tablename__ = "query_policy_mappings"
    id: Mapped[int] = mapped_column(primary_key=True)
    mapping_code: Mapped[str] = mapped_column(String(20), unique=True, nullable=False)
    query_code: Mapped[str] = mapped_column(ForeignKey("labeled_queries.query_code", ondelete="CASCADE"), index=True)
    policy_code: Mapped[str] = mapped_column(ForeignKey("policies.policy_code", ondelete="CASCADE"), index=True)
    relevance_label: Mapped[int] = mapped_column(Integer, nullable=False)   # 1 positive, 0 hard negative
    expected_route: Mapped[str | None] = mapped_column(String(60))
    confidence_category: Mapped[str | None] = mapped_column(String(20))


# ------------------------------------------- password recovery / preferences / news
class PasswordResetRequest(Base):
    """Company-controlled recovery: employee asks, an authorised admin approves and hands over a one-time temporary
    password out-of-band. No e-mail / OAuth involved."""
    __tablename__ = "password_reset_requests"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(20), default="PENDING", nullable=False, index=True)
    reason: Mapped[str] = mapped_column(String(300), default="", nullable=False)
    initiated_by: Mapped[str] = mapped_column(String(20), default="employee", nullable=False)   # employee | admin
    requester_ip: Mapped[str | None] = mapped_column(String(64))
    reviewed_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime)
    review_note: Mapped[str] = mapped_column(String(300), default="", nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    user: Mapped[User] = relationship(foreign_keys=[user_id], lazy="joined")
    __table_args__ = (_check("status", ("PENDING", "ISSUED", "COMPLETED", "REJECTED"), "ck_prr_status"),)


class UserPreference(Base):
    __tablename__ = "user_preferences"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    key: Mapped[str] = mapped_column(String(60), nullable=False)
    value: Mapped[str] = mapped_column(String(200), nullable=False)
    __table_args__ = (UniqueConstraint("user_id", "key", name="uq_user_pref"),)


class NewsItem(Base, TimestampMixin):
    """Company news (admin-authored) and cached external feed items (source_type='external')."""
    __tablename__ = "news_items"
    id: Mapped[int] = mapped_column(primary_key=True)
    source_type: Mapped[str] = mapped_column(String(10), default="company", nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    summary: Mapped[str] = mapped_column(Text, default="", nullable=False)
    body: Mapped[str] = mapped_column(Text, default="", nullable=False)
    status: Mapped[str] = mapped_column(String(15), default="DRAFT", nullable=False, index=True)
    source_name: Mapped[str | None] = mapped_column(String(120))
    url: Mapped[str | None] = mapped_column(String(500))
    external_guid: Mapped[str | None] = mapped_column(String(500), unique=True)
    author_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    published_at: Mapped[datetime | None] = mapped_column(DateTime, index=True)
    __table_args__ = (_check("source_type", ("company", "external"), "ck_news_source"),
                      _check("status", ("DRAFT", "PUBLISHED", "UNPUBLISHED"), "ck_news_status"))

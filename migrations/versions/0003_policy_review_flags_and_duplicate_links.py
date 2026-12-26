"""policy review flags + reversible duplicate links (knowledge-base data quality)

Additive only: two new tables, no existing table is altered.  Works on SQLite and PostgreSQL.
Revision ID: 0003
Revises: 0002
"""
from alembic import op
import sqlalchemy as sa

revision = '0003'
down_revision = '0002'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'policy_review_flags',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('policy_code', sa.String(length=32), nullable=False),
        sa.Column('flag_type', sa.String(length=40), nullable=False),
        sa.Column('group_key', sa.String(length=300), nullable=False),
        sa.Column('detail', sa.Text(), nullable=False),
        sa.Column('status', sa.String(length=12), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('resolved_by', sa.Integer(), nullable=True),
        sa.Column('resolved_at', sa.DateTime(), nullable=True),
        sa.Column('resolution_note', sa.Text(), nullable=False),
        sa.CheckConstraint("status IN ('OPEN', 'RESOLVED', 'DISMISSED')", name='ck_policy_flag_status'),
        sa.ForeignKeyConstraint(['policy_code'], ['policies.policy_code'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['resolved_by'], ['users.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('policy_code', 'flag_type', 'group_key', name='uq_policy_flag'),
    )
    with op.batch_alter_table('policy_review_flags', schema=None) as b:
        b.create_index(b.f('ix_policy_review_flags_policy_code'), ['policy_code'], unique=False)
        b.create_index(b.f('ix_policy_review_flags_flag_type'), ['flag_type'], unique=False)
        b.create_index(b.f('ix_policy_review_flags_status'), ['status'], unique=False)

    op.create_table(
        'policy_duplicate_links',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('duplicate_policy_code', sa.String(length=32), nullable=False),
        sa.Column('canonical_policy_code', sa.String(length=32), nullable=False),
        sa.Column('reason', sa.Text(), nullable=False),
        sa.Column('created_by', sa.Integer(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('reverted_at', sa.DateTime(), nullable=True),
        sa.Column('reverted_by', sa.Integer(), nullable=True),
        sa.CheckConstraint('duplicate_policy_code <> canonical_policy_code', name='ck_dup_link_self'),
        sa.ForeignKeyConstraint(['duplicate_policy_code'], ['policies.policy_code'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['canonical_policy_code'], ['policies.policy_code'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['created_by'], ['users.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['reverted_by'], ['users.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id'),
    )
    with op.batch_alter_table('policy_duplicate_links', schema=None) as b:
        b.create_index(b.f('ix_policy_duplicate_links_duplicate_policy_code'), ['duplicate_policy_code'], unique=False)
        b.create_index(b.f('ix_policy_duplicate_links_canonical_policy_code'), ['canonical_policy_code'], unique=False)


def downgrade():
    op.drop_table('policy_duplicate_links')
    op.drop_table('policy_review_flags')

"""Lease on running jobs, so a job whose worker died is picked up again.

Revision ID: 0002
Revises: 0001
"""

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("jobs", sa.Column("locked_until", sa.DateTime(timezone=True)))
    # Jobs already stuck are recovered too. The hour lets a worker of the old version, which does
    # not lock its job, finish during a rolling upgrade.
    op.execute("UPDATE jobs SET locked_until = now() + interval '1 hour' WHERE status = 'running'")


def downgrade() -> None:
    op.drop_column("jobs", "locked_until")

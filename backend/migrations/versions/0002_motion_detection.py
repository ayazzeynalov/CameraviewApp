"""motion detection"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # The defaults fill the rows that already exist: no detection, and every
    # snapshot so far was taken by hand.
    op.add_column(
        "cameras",
        sa.Column("motion_detection", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column(
        "snapshots",
        sa.Column("trigger", sa.String(length=20), nullable=False, server_default="manual"),
    )


def downgrade() -> None:
    op.drop_column("snapshots", "trigger")
    op.drop_column("cameras", "motion_detection")

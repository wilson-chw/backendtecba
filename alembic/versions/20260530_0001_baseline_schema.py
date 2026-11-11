"""Baseline schema marker for the current PostgreSQL state.

This revision is intentionally non-destructive. The active database already
exists and has been managed historically through SQL dumps rather than Alembic.
The team should apply this revision with `alembic stamp 20260530_0001` on an
existing environment to establish a controlled migration baseline before
introducing incremental DDL changes.
"""

from typing import Sequence, Union

revision: str = "20260530_0001"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Baseline only: do not emit DDL against an already populated schema.
    pass


def downgrade() -> None:
    # Baseline only: there is nothing to revert because no DDL is applied.
    pass

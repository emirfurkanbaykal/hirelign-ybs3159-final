"""usage: the operations of the two match endpoints

``/api/v1/match/analyze`` and ``/api/v1/match/optimize`` (card S5-5) are counted as
``match_analyze`` and ``match_optimize``: one usage log for each call, with all its tokens. The
list of known operations is a CHECK constraint, so it has to learn the two names.

SQLite cannot change a constraint, so ``batch_alter_table`` rebuilds the table (with foreign keys
off: see ``create_engine``); on PostgreSQL it is plain ALTER TABLE.

Going back does not delete anything: the logs of the two new operations are counted again under
the nearest old name (they hold tokens that were really used), and then the old rule is restored.

Revision ID: 003
Revises: 002
Create Date: 2026-11-02
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "003"
down_revision: str | None = "002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

BEFORE = (
    "cv_parse",
    "job_parse",
    "embedding",
    "skill_normalization",
    "optimization",
    "cover_letter",
    "pdf_render",
)
NOW = (*BEFORE, "match_analyze", "match_optimize")
NEAREST_OLD_NAME = {"match_analyze": "job_parse", "match_optimize": "optimization"}
# (``op.f`` only exists while a migration runs: the application loads this file without one,
# to read the revision, so the name is wrapped inside the functions.)
CONSTRAINT = "ck_usage_logs_operation_is_known"


def _rule(names: Sequence[str]) -> str:
    return "operation IN (" + ", ".join(f"'{name}'" for name in names) + ")"


def upgrade() -> None:
    with op.batch_alter_table("usage_logs") as batch:
        batch.drop_constraint(op.f(CONSTRAINT), type_="check")
        batch.create_check_constraint(op.f(CONSTRAINT), _rule(NOW))


def downgrade() -> None:
    for new, old in NEAREST_OLD_NAME.items():
        op.execute(
            sa.text("UPDATE usage_logs SET operation = :old WHERE operation = :new").bindparams(
                old=old, new=new
            )
        )
    with op.batch_alter_table("usage_logs") as batch:
        batch.drop_constraint(op.f(CONSTRAINT), type_="check")
        batch.create_check_constraint(op.f(CONSTRAINT), _rule(BEFORE))

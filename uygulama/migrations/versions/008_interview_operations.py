"""usage: the operations of interview practice

``/api/v1/interview/questions`` and ``/api/v1/interview/feedback`` (review issue #7) are counted
as ``interview_questions`` and ``interview_feedback``. The list of known operations is a CHECK
constraint, so it learns the two names (like migration 003). Nothing of the practice is stored:
only the cost of each call, as for every other operation.

Going back keeps the tokens: the logs are counted again under ``cover_letter`` (the nearest old
name: a text the model writes for the person), then the old rule is restored.

Revision ID: 008
Revises: 007
Create Date: 2026-12-10
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "008"
down_revision: str | None = "007"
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
    "match_analyze",
    "match_optimize",
)
NOW = (*BEFORE, "interview_questions", "interview_feedback")
NEAREST_OLD_NAME = {"interview_questions": "cover_letter", "interview_feedback": "cover_letter"}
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

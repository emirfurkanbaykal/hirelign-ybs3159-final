"""credentials: a user name and a password hash

An account can sign in with a user name and a password (card S5-3). The user name is a
pseudonymous handle: the database refuses an "@" in it, so an e-mail address cannot be stored. Of
the password only a bcrypt hash is kept, and the database refuses anything that is not shaped like
one. Both columns are optional (an account that only uses API keys has neither) and come
together. ``password_changed_at`` signs out every token made before it.

SQLite cannot add a constraint to a table, so ``batch_alter_table`` rebuilds it (on PostgreSQL it
is plain ALTER TABLE). The rebuild runs with foreign keys off (see ``create_engine``): with them on,
dropping the old table would delete the keys and the usage rows of every account.

Revision ID: 002
Revises: 001
Create Date: 2026-11-01
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "002"
down_revision: str | None = "001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

USERNAME_RULE = "username IS NULL OR (length(username) >= 3 AND username NOT LIKE '%@%')"
HASH_RULE = "password_hash IS NULL OR (password_hash LIKE '$%' AND length(password_hash) >= 50)"
TOGETHER_RULE = (
    "(username IS NULL AND password_hash IS NULL) OR "
    "(username IS NOT NULL AND password_hash IS NOT NULL)"
)


def upgrade() -> None:
    with op.batch_alter_table("users") as batch:
        batch.add_column(sa.Column("username", sa.String(length=32), nullable=True))
        batch.add_column(sa.Column("password_hash", sa.String(length=128), nullable=True))
        batch.add_column(
            sa.Column("password_changed_at", sa.DateTime(timezone=True), nullable=True)
        )
        batch.create_unique_constraint(op.f("uq_users_username"), ["username"])
        batch.create_check_constraint(op.f("ck_users_username_is_a_handle"), USERNAME_RULE)
        batch.create_check_constraint(op.f("ck_users_password_hash_is_a_hash"), HASH_RULE)
        batch.create_check_constraint(op.f("ck_users_credentials_come_together"), TOGETHER_RULE)


def downgrade() -> None:
    with op.batch_alter_table("users") as batch:
        batch.drop_constraint(op.f("ck_users_credentials_come_together"), type_="check")
        batch.drop_constraint(op.f("ck_users_password_hash_is_a_hash"), type_="check")
        batch.drop_constraint(op.f("ck_users_username_is_a_handle"), type_="check")
        batch.drop_constraint(op.f("uq_users_username"), type_="unique")
        batch.drop_column("password_changed_at")
        batch.drop_column("password_hash")
        batch.drop_column("username")

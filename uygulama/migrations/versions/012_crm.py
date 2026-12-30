"""crm schema: the tables of the team's CRM, in a PostgreSQL schema of their own (v1.0, F5)

Source: ``integration/009_crm.py`` of the Hirelign CRM v6 package, copied (K-F5-1). The SQL is the
package's; the changes are two:

* it follows the engine's own migrations (``down_revision`` 011, not 008);
* on another database than PostgreSQL it does nothing (the package raised an error): the CRM makes
  its own SQLite file for local work, and the engine's tests migrate SQLite to the head.

The engine never reads or writes these tables: it talks to the CRM over HTTP (app/services/crm).
The downgrade drops the CRM's data.

Revision ID: 012
Revises: 011
Create Date: 2026-12-21
"""

from collections.abc import Sequence

from alembic import op

revision: str = "012"
down_revision: str | None = "011"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _is_postgresql() -> bool:
    return op.get_context().dialect.name == "postgresql"


def upgrade() -> None:
    if not _is_postgresql():
        return
    op.execute("CREATE SCHEMA hirelign_crm")
    op.execute(
        """CREATE TABLE hirelign_crm.hl_campaigns (
    id VARCHAR NOT NULL,
    t BIGINT NOT NULL,
    target VARCHAR,
    title VARCHAR,
    body VARCHAR,
    state VARCHAR,
    v INTEGER,
    is_synthetic BOOLEAN NOT NULL,
    PRIMARY KEY (id)
)"""
    )
    op.execute("CREATE INDEX ix_hirelign_crm_hl_campaigns_t ON hirelign_crm.hl_campaigns (t)")
    op.execute(
        """CREATE TABLE hirelign_crm.hl_candidates (
    id VARCHAR NOT NULL,
    t BIGINT NOT NULL,
    name VARCHAR,
    channel VARCHAR,
    job VARCHAR,
    src VARCHAR,
    active BOOLEAN,
    archived BOOLEAN,
    external_id UUID,
    is_synthetic BOOLEAN NOT NULL,
    privacy_at BIGINT,
    v INTEGER,
    PRIMARY KEY (id),
    UNIQUE (external_id)
)"""
    )
    op.execute("CREATE INDEX ix_hirelign_crm_hl_candidates_t ON hirelign_crm.hl_candidates (t)")
    op.execute(
        """CREATE TABLE hirelign_crm.hl_skills (
    id VARCHAR NOT NULL,
    label VARCHAR,
    PRIMARY KEY (id),
    UNIQUE (label)
)"""
    )
    op.execute(
        """CREATE TABLE hirelign_crm.hl_staff (
    id VARCHAR NOT NULL,
    email VARCHAR,
    role VARCHAR,
    digest VARCHAR,
    PRIMARY KEY (id),
    UNIQUE (email)
)"""
    )
    op.execute(
        """CREATE TABLE hirelign_crm.hl_activities (
    id VARCHAR NOT NULL,
    u VARCHAR NOT NULL,
    t BIGINT NOT NULL,
    k VARCHAR,
    score FLOAT,
    target_position VARCHAR(120),
    source VARCHAR(60),
    trigger VARCHAR(12),
    ok BOOLEAN,
    ms INTEGER,
    tokens INTEGER,
    rating INTEGER,
    err VARCHAR,
    eligible BOOLEAN,
    c VARCHAR,
    is_synthetic BOOLEAN NOT NULL,
    PRIMARY KEY (id),
    FOREIGN KEY(c) REFERENCES hirelign_crm.hl_campaigns (id) ON DELETE CASCADE,
    FOREIGN KEY(u) REFERENCES hirelign_crm.hl_candidates (id) ON DELETE CASCADE
)"""
    )
    op.execute("CREATE INDEX ix_hirelign_crm_hl_activities_c ON hirelign_crm.hl_activities (c)")
    op.execute("CREATE INDEX ix_hirelign_crm_hl_activities_t ON hirelign_crm.hl_activities (t)")
    op.execute("CREATE INDEX ix_hirelign_crm_hl_activities_u ON hirelign_crm.hl_activities (u)")
    op.execute(
        """CREATE TABLE hirelign_crm.hl_consents (
    id VARCHAR NOT NULL,
    u VARCHAR NOT NULL,
    t BIGINT NOT NULL,
    allow BOOLEAN,
    origin VARCHAR,
    PRIMARY KEY (id),
    FOREIGN KEY(u) REFERENCES hirelign_crm.hl_candidates (id) ON DELETE CASCADE
)"""
    )
    op.execute("CREATE INDEX ix_hirelign_crm_hl_consents_t ON hirelign_crm.hl_consents (t)")
    op.execute("CREATE INDEX ix_hirelign_crm_hl_consents_u ON hirelign_crm.hl_consents (u)")
    op.execute(
        """CREATE TABLE hirelign_crm.hl_declarations (
    id VARCHAR NOT NULL,
    u VARCHAR NOT NULL,
    t BIGINT NOT NULL,
    state VARCHAR,
    PRIMARY KEY (id),
    FOREIGN KEY(u) REFERENCES hirelign_crm.hl_candidates (id) ON DELETE CASCADE
)"""
    )
    op.execute(
        """CREATE INDEX ix_hirelign_crm_hl_declarations_t
    ON hirelign_crm.hl_declarations (t)"""
    )
    op.execute(
        """CREATE INDEX ix_hirelign_crm_hl_declarations_u
    ON hirelign_crm.hl_declarations (u)"""
    )
    op.execute(
        """CREATE TABLE hirelign_crm.hl_notes (
    id VARCHAR NOT NULL,
    u VARCHAR NOT NULL,
    t BIGINT NOT NULL,
    body VARCHAR,
    PRIMARY KEY (id),
    FOREIGN KEY(u) REFERENCES hirelign_crm.hl_candidates (id) ON DELETE CASCADE
)"""
    )
    op.execute("CREATE INDEX ix_hirelign_crm_hl_notes_t ON hirelign_crm.hl_notes (t)")
    op.execute("CREATE INDEX ix_hirelign_crm_hl_notes_u ON hirelign_crm.hl_notes (u)")
    op.execute(
        """CREATE TABLE hirelign_crm.hl_recipients (
    id VARCHAR NOT NULL,
    u VARCHAR NOT NULL,
    c VARCHAR NOT NULL,
    t BIGINT NOT NULL,
    click BIGINT,
    PRIMARY KEY (id),
    FOREIGN KEY(u) REFERENCES hirelign_crm.hl_candidates (id) ON DELETE CASCADE,
    UNIQUE (c, u),
    FOREIGN KEY(c) REFERENCES hirelign_crm.hl_campaigns (id) ON DELETE CASCADE
)"""
    )
    op.execute("CREATE INDEX ix_hirelign_crm_hl_recipients_c ON hirelign_crm.hl_recipients (c)")
    op.execute("CREATE INDEX ix_hirelign_crm_hl_recipients_t ON hirelign_crm.hl_recipients (t)")
    op.execute("CREATE INDEX ix_hirelign_crm_hl_recipients_u ON hirelign_crm.hl_recipients (u)")
    op.execute(
        """CREATE TABLE hirelign_crm.hl_reviews (
    id VARCHAR NOT NULL,
    u VARCHAR NOT NULL,
    t BIGINT NOT NULL,
    title VARCHAR,
    body VARCHAR,
    state VARCHAR,
    owner VARCHAR,
    priority VARCHAR,
    resolution VARCHAR,
    first BIGINT,
    resolved BIGINT,
    v INTEGER,
    is_synthetic BOOLEAN NOT NULL,
    PRIMARY KEY (id),
    FOREIGN KEY(u) REFERENCES hirelign_crm.hl_candidates (id) ON DELETE CASCADE
)"""
    )
    op.execute("CREATE INDEX ix_hirelign_crm_hl_reviews_t ON hirelign_crm.hl_reviews (t)")
    op.execute("CREATE INDEX ix_hirelign_crm_hl_reviews_u ON hirelign_crm.hl_reviews (u)")
    op.execute(
        """CREATE TABLE hirelign_crm.hl_sessions (
    id VARCHAR NOT NULL,
    staff VARCHAR NOT NULL,
    t BIGINT NOT NULL,
    PRIMARY KEY (id),
    FOREIGN KEY(staff) REFERENCES hirelign_crm.hl_staff (id) ON DELETE CASCADE
)"""
    )
    op.execute(
        """CREATE INDEX ix_hirelign_crm_hl_sessions_staff
    ON hirelign_crm.hl_sessions (staff)"""
    )
    op.execute("CREATE INDEX ix_hirelign_crm_hl_sessions_t ON hirelign_crm.hl_sessions (t)")
    op.execute(
        """CREATE TABLE hirelign_crm.hl_tickets (
    id VARCHAR NOT NULL,
    u VARCHAR NOT NULL,
    t BIGINT NOT NULL,
    title VARCHAR,
    body VARCHAR,
    state VARCHAR,
    owner VARCHAR,
    priority VARCHAR,
    resolution VARCHAR,
    first BIGINT,
    resolved BIGINT,
    v INTEGER,
    is_synthetic BOOLEAN NOT NULL,
    PRIMARY KEY (id),
    FOREIGN KEY(u) REFERENCES hirelign_crm.hl_candidates (id) ON DELETE CASCADE
)"""
    )
    op.execute("CREATE INDEX ix_hirelign_crm_hl_tickets_t ON hirelign_crm.hl_tickets (t)")
    op.execute("CREATE INDEX ix_hirelign_crm_hl_tickets_u ON hirelign_crm.hl_tickets (u)")
    op.execute(
        """CREATE TABLE hirelign_crm.hl_analysis_skills (
    id VARCHAR NOT NULL,
    activity VARCHAR NOT NULL,
    skill VARCHAR NOT NULL,
    missing BOOLEAN,
    PRIMARY KEY (id),
    UNIQUE (activity, skill),
    FOREIGN KEY(skill) REFERENCES hirelign_crm.hl_skills (id) ON DELETE CASCADE,
    FOREIGN KEY(activity) REFERENCES hirelign_crm.hl_activities (id) ON DELETE CASCADE
)"""
    )
    op.execute(
        """CREATE INDEX ix_hirelign_crm_hl_analysis_skills_activity
    ON hirelign_crm.hl_analysis_skills (activity)"""
    )
    op.execute(
        """CREATE INDEX ix_hirelign_crm_hl_analysis_skills_skill
    ON hirelign_crm.hl_analysis_skills (skill)"""
    )
    op.execute(
        """CREATE TABLE hirelign_crm.hl_messages (
    id VARCHAR NOT NULL,
    ticket VARCHAR NOT NULL,
    t BIGINT NOT NULL,
    email VARCHAR,
    name VARCHAR,
    mail_status VARCHAR,
    privacy_at BIGINT,
    PRIMARY KEY (id),
    FOREIGN KEY(ticket) REFERENCES hirelign_crm.hl_tickets (id) ON DELETE CASCADE
)"""
    )
    op.execute("CREATE INDEX ix_hirelign_crm_hl_messages_t ON hirelign_crm.hl_messages (t)")
    op.execute(
        """CREATE INDEX ix_hirelign_crm_hl_messages_ticket
    ON hirelign_crm.hl_messages (ticket)"""
    )
    op.execute(
        """ALTER TABLE hirelign_crm.hl_candidates
    ADD CONSTRAINT fk_hl_user
    FOREIGN KEY (external_id)
    REFERENCES public.users(id) ON DELETE CASCADE"""
    )


def downgrade() -> None:
    if not _is_postgresql():
        return
    op.execute("DROP TABLE hirelign_crm.hl_messages")
    op.execute("DROP TABLE hirelign_crm.hl_analysis_skills")
    op.execute("DROP TABLE hirelign_crm.hl_tickets")
    op.execute("DROP TABLE hirelign_crm.hl_sessions")
    op.execute("DROP TABLE hirelign_crm.hl_reviews")
    op.execute("DROP TABLE hirelign_crm.hl_recipients")
    op.execute("DROP TABLE hirelign_crm.hl_notes")
    op.execute("DROP TABLE hirelign_crm.hl_declarations")
    op.execute("DROP TABLE hirelign_crm.hl_consents")
    op.execute("DROP TABLE hirelign_crm.hl_activities")
    op.execute("DROP TABLE hirelign_crm.hl_staff")
    op.execute("DROP TABLE hirelign_crm.hl_skills")
    op.execute("DROP TABLE hirelign_crm.hl_candidates")
    op.execute("DROP TABLE hirelign_crm.hl_campaigns")
    op.execute("DROP SCHEMA hirelign_crm")

"""Reply by email (ADR 0044): what became of each reply to an away email.

One row per inbound mail that carried a valid reply token, keyed on the hash of that
mail's own `Message-ID` so a mailbox read twice posts once. No text, subject or address
is kept; rows go after thirty days.

Revision ID: 0079
Revises: 0078
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0079"
down_revision = "0078"
branch_labels = None
depends_on = None

UUID = postgresql.UUID(as_uuid=False)


def upgrade() -> None:
    op.create_table(
        "mail_replies",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("mail_id_hash", sa.Text(), nullable=False),
        sa.Column("user_id", UUID, sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("workspace_id", UUID, sa.ForeignKey("workspaces.id", ondelete="CASCADE")),
        sa.Column("outcome", sa.Text(), nullable=False),
        sa.Column("reason", sa.Text()),
        sa.Column("message_id", UUID, sa.ForeignKey("messages.id", ondelete="SET NULL")),
        sa.Column(
            "received_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.UniqueConstraint("mail_id_hash", name="mail_replies_mail_id_hash_key"),
        sa.CheckConstraint(
            "outcome IN ('posted', 'refused', 'refused_sender', 'dropped_auto', 'dropped',"
            " 'failed')",
            name="mail_replies_outcome_check",
        ),
    )
    op.create_index("mail_replies_received", "mail_replies", ["received_at"])
    op.create_index("mail_replies_workspace", "mail_replies", ["workspace_id", "received_at"])


def downgrade() -> None:
    op.drop_table("mail_replies")

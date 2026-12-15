"""High contrast keeps dark secondary text in its sidebar.

The sidebar's secondary text — section headings, muted channels, the `#` marks — stopped
reading the page's `--muted-foreground` and is mixed from `--sidebar-foreground` instead
(ADR 0043's addendum). That mix is lighter than the `#333333` High contrast drew, in the
one palette people pick for legibility, so the text has a themeable name of its own,
`--sidebar-muted-foreground`, and High contrast sets it.

`ensure_presets` never rewrites a row a workspace already has, so this gives the stored
presets the colour. Only the preset is touched, and only where the name is missing, so
running it again writes nothing. A theme a workspace made itself — a copy of High contrast
among them — takes the mix until its owner sets the colour in the editor.

`downgrade` takes the name out of every theme, a workspace's own included: the release
before refuses to save a theme that holds a name it does not know.

Revision ID: 0080
Revises: 0079
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0080"
down_revision = "0079"
branch_labels = None
depends_on = None

NAME = "--sidebar-muted-foreground"

#: By preset slug. A frozen copy, like 0078's: it must not follow a later edit.
VALUES: dict[str, str] = {"high-contrast": "#333333"}


def add_colour(connection: sa.Connection) -> None:
    """`upgrade()`'s whole body, split out so a test can run it on its own session."""
    for slug, value in VALUES.items():
        connection.execute(
            sa.text(
                """
                UPDATE themes
                   SET tokens = tokens || jsonb_build_object(cast(:name AS text),
                                                             cast(:value AS text))
                 WHERE is_preset AND slug = :slug
                   AND NOT jsonb_exists(tokens, :name)
                """
            ),
            {"name": NAME, "value": value, "slug": slug},
        )


def remove_colour(connection: sa.Connection) -> None:
    """`downgrade()`'s whole body."""
    connection.execute(
        sa.text(
            """
            UPDATE themes SET tokens = tokens - cast(:name AS text)
             WHERE jsonb_exists(tokens, :name)
            """
        ),
        {"name": NAME},
    )


def upgrade() -> None:
    add_colour(op.get_bind())


def downgrade() -> None:
    remove_colour(op.get_bind())

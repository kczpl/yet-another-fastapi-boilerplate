"""enforce item constraints and index pagination

Revision ID: c9af666f2e26
Revises: 0001_initial
Create Date: 2026-12-12 14:11:42.873114+00:00

"""

from collections.abc import Sequence

from alembic import op

revision: str = "c9af666f2e26"
down_revision: str | Sequence[str] | None = "0001_initial"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_index(op.f("items_created_at_id_idx"), "items", ["created_at", "id"], unique=False, schema="public")
    op.create_check_constraint(
        op.f("items_description_check"), "items", "char_length(description) <= 10000", schema="public"
    )
    op.create_check_constraint(
        op.f("items_id_version_check"), "items", "uuid_extract_version(id) IS NOT DISTINCT FROM 7", schema="public"
    )
    op.create_check_constraint(op.f("items_name_check"), "items", "name ~ '[^[:space:]]'", schema="public")


def downgrade() -> None:
    op.drop_constraint(op.f("items_name_check"), "items", schema="public", type_="check")
    op.drop_constraint(op.f("items_id_version_check"), "items", schema="public", type_="check")
    op.drop_constraint(op.f("items_description_check"), "items", schema="public", type_="check")
    op.drop_index(op.f("items_created_at_id_idx"), table_name="items", schema="public")

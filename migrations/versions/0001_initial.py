"""Initial schema: vessel, external identifier, vessel revision, coefficient dataset.

Revision ID: 0001
Revises:
Create Date: 2026-11-27
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "vessel",
        sa.Column("vessel_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("vessel_type", sa.Text(), nullable=False),
        sa.Column("hull_form", sa.Text(), nullable=False),
        sa.Column("dp_class", sa.SmallInteger(), nullable=True),
        sa.Column(
            "class_notations",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'"),
            nullable=False,
        ),
        sa.Column(
            "main_dimensions", postgresql.JSONB(astext_type=sa.Text()), nullable=True
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("vessel_id", name="pk_vessel"),
    )
    op.create_table(
        "external_identifier",
        sa.Column("vessel_id", sa.Uuid(), nullable=False),
        sa.Column("scheme", sa.Text(), nullable=False),
        sa.Column("value", sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(
            ["vessel_id"],
            ["vessel.vessel_id"],
            name="fk_external_identifier_vessel_id_vessel",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("vessel_id", "scheme", name="pk_external_identifier"),
        sa.UniqueConstraint(
            "scheme", "value", name="uq_external_identifier_scheme_value"
        ),
    )
    op.create_table(
        "vessel_revision",
        sa.Column("vessel_id", sa.Uuid(), nullable=False),
        sa.Column("number", sa.Integer(), nullable=False),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("document", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.ForeignKeyConstraint(
            ["vessel_id"],
            ["vessel.vessel_id"],
            name="fk_vessel_revision_vessel_id_vessel",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("vessel_id", "number", name="pk_vessel_revision"),
    )
    op.create_table(
        "coefficient_dataset",
        sa.Column("dataset_id", sa.Uuid(), nullable=False),
        sa.Column("vessel_id", sa.Uuid(), nullable=False),
        sa.Column("coefficient_type", sa.Text(), nullable=False),
        sa.Column("blob_path", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(
            ["vessel_id"],
            ["vessel.vessel_id"],
            name="fk_coefficient_dataset_vessel_id_vessel",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("dataset_id", name="pk_coefficient_dataset"),
    )
    op.create_index(
        "ix_coefficient_dataset_vessel_id",
        "coefficient_dataset",
        ["vessel_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_coefficient_dataset_vessel_id", table_name="coefficient_dataset")
    op.drop_table("coefficient_dataset")
    op.drop_table("vessel_revision")
    op.drop_table("external_identifier")
    op.drop_table("vessel")

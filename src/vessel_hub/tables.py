"""PostgreSQL tables of the vessel data service.

First cut: a published revision is stored whole, as the validated ODT JSON (the
published language). Normalised actuator and power-topology tables come later.
"""

from sqlalchemy import (
    Column,
    DateTime,
    ForeignKey,
    Integer,
    MetaData,
    SmallInteger,
    Table,
    Text,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB

metadata = MetaData(
    naming_convention={
        "ix": "ix_%(column_0_label)s",
        "uq": "uq_%(table_name)s_%(column_0_N_name)s",
        "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
        "pk": "pk_%(table_name)s",
    }
)

vessel = Table(
    "vessel",
    metadata,
    Column("vessel_id", Uuid, primary_key=True),
    Column("name", Text, nullable=False),
    Column("vessel_type", Text, nullable=False),
    Column("hull_form", Text, nullable=False),
    Column("dp_class", SmallInteger),
    Column("class_notations", JSONB, nullable=False, server_default=text("'[]'")),
    Column("main_dimensions", JSONB),
    Column(
        "created_at", DateTime(timezone=True), nullable=False, server_default=func.now()
    ),
)

external_identifier = Table(
    "external_identifier",
    metadata,
    Column(
        "vessel_id",
        Uuid,
        ForeignKey("vessel.vessel_id", ondelete="CASCADE"),
        primary_key=True,
    ),
    Column("scheme", Text, primary_key=True),
    Column("value", Text, nullable=False),
    # The index in `Vessel.external_identifiers`, so a read keeps the stored order.
    Column("position", SmallInteger, nullable=False, server_default=text("0")),
    UniqueConstraint("scheme", "value"),
)

vessel_revision = Table(
    "vessel_revision",
    metadata,
    Column(
        "vessel_id",
        Uuid,
        ForeignKey("vessel.vessel_id", ondelete="CASCADE"),
        primary_key=True,
    ),
    Column("number", Integer, primary_key=True),
    Column("published_at", DateTime(timezone=True), nullable=False),
    Column("document", JSONB, nullable=False),
)

# A coefficient or RAO dataset belongs to one vessel. `coefficient_type` is "rao"
# for an RAO dataset. A coefficient dataset belongs to one vessel. Several revisions of that vessel
# may refer to it, when the arrays did not change between the revisions.
coefficient_dataset = Table(
    "coefficient_dataset",
    metadata,
    Column("dataset_id", Uuid, primary_key=True),
    Column(
        "vessel_id",
        Uuid,
        ForeignKey("vessel.vessel_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    ),
    Column("coefficient_type", Text, nullable=False),
    Column("blob_path", Text),
)

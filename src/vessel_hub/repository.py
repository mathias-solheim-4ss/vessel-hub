"""PostgreSQL storage of vessels and published revisions.

`PostgresVesselReader` implements the ODT `VesselReader` contract: products read
through it, via the read API. `PostgresVesselRepository` holds the maintenance
writes, which stay in the hosting service (ODT plan 01, section 5).
"""

from collections import defaultdict
from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from offshore_decision_tools.object_storage.object_storage import ObjectNotFoundError
from offshore_decision_tools.vessel import (
    CoefficientDataset,
    CoefficientsNotFound,
    CoefficientType,
    EnvironmentalLoadCoefficients,
    ExternalIdentifier,
    MeanWaveDriftCoefficients,
    Rao,
    RaoDataset,
    RaoNotFound,
    RevisionNotFound,
    Vessel,
    VesselNotFound,
    VesselReader,
    VesselRevision,
)
from sqlalchemy import Connection, ColumnElement, Engine, delete, func, insert, select
from sqlalchemy.exc import IntegrityError

from vessel_hub.coefficients import Arrays, Coefficients, CoefficientStore
from vessel_hub.errors import Conflict, DatasetNotFound, InvalidRequest
from vessel_hub.tables import (
    coefficient_dataset,
    external_identifier,
    vessel,
    vessel_revision,
)

ENVIRONMENTAL_TYPES = (CoefficientType.wind, CoefficientType.current)
# The `coefficient_dataset.coefficient_type` of an RAO dataset. One table for both
# kinds keeps a dataset ID unique across coefficient and RAO datasets.
RAO = "rao"


def _load_vessels(
    connection: Connection, where: ColumnElement[bool] | None = None
) -> tuple[Vessel, ...]:
    statement = select(vessel).order_by(vessel.c.name, vessel.c.vessel_id)
    if where is not None:
        statement = statement.where(where)
    rows = connection.execute(statement).mappings().all()
    if not rows:
        return ()

    identifiers: dict[UUID, list[dict]] = defaultdict(list)
    identifier_rows = connection.execute(
        select(external_identifier)
        .where(external_identifier.c.vessel_id.in_([row["vessel_id"] for row in rows]))
        .order_by(external_identifier.c.position, external_identifier.c.scheme)
    ).mappings()
    for row in identifier_rows:
        identifiers[row["vessel_id"]].append(
            {"scheme": row["scheme"], "value": row["value"]}
        )

    return tuple(
        Vessel.model_validate(
            {
                "vessel_id": row["vessel_id"],
                "name": row["name"],
                "vessel_type": row["vessel_type"],
                "hull_form": row["hull_form"],
                "dp_class": row["dp_class"],
                "class_notations": row["class_notations"],
                "main_dimensions": row["main_dimensions"],
                "external_identifiers": identifiers[row["vessel_id"]],
            }
        )
        for row in rows
    )


def _require_vessel(connection: Connection, vessel_id: UUID, lock: bool = False) -> None:
    statement = select(vessel.c.vessel_id).where(vessel.c.vessel_id == vessel_id)
    if lock:
        statement = statement.with_for_update()
    if connection.execute(statement).first() is None:
        raise VesselNotFound(vessel_id)


def _dataset_type(connection: Connection, dataset_id: UUID) -> str | None:
    return connection.execute(
        select(coefficient_dataset.c.coefficient_type).where(
            coefficient_dataset.c.dataset_id == dataset_id
        )
    ).scalar_one_or_none()


def _rao_dataset(connection: Connection, dataset_id: UUID) -> RaoDataset:
    """The RAO dataset with the ID, as the latest revision that refers to it gives it.

    Raises
    ------
    DatasetNotFound: No published revision refers to the RAO dataset ID.
    """
    reference = {"loading_conditions": [{"rao": {"dataset_id": str(dataset_id)}}]}
    document = connection.execute(
        select(vessel_revision.c.document)
        .where(vessel_revision.c.document.contains(reference))
        .order_by(vessel_revision.c.published_at.desc())
        .limit(1)
    ).scalar_one_or_none()
    if document is None:
        raise DatasetNotFound(dataset_id)
    rao = next(
        condition["rao"]
        for condition in document["loading_conditions"]
        if (condition.get("rao") or {}).get("dataset_id") == str(dataset_id)
    )
    return RaoDataset.model_validate(rao)


class PostgresVesselReader(VesselReader):
    "A `VesselReader` over the PostgreSQL tables and the coefficient store."

    def __init__(self, engine: Engine, store: CoefficientStore) -> None:
        self._engine = engine
        self._store = store

    def get_vessels(self) -> tuple[Vessel, ...]:
        with self._engine.connect() as connection:
            return _load_vessels(connection)

    def get_vessel(self, vessel_id: UUID) -> Vessel:
        with self._engine.connect() as connection:
            found = _load_vessels(connection, vessel.c.vessel_id == vessel_id)
        if not found:
            raise VesselNotFound(vessel_id)
        return found[0]

    def find_vessel(self, identifier: ExternalIdentifier) -> Vessel:
        owner = select(external_identifier.c.vessel_id).where(
            external_identifier.c.scheme == identifier.scheme.value,
            external_identifier.c.value == identifier.value,
        )
        with self._engine.connect() as connection:
            found = _load_vessels(connection, vessel.c.vessel_id.in_(owner))
        if not found:
            raise VesselNotFound(identifier)
        return found[0]

    def get_revision(self, vessel_id: UUID, number: int) -> VesselRevision:
        with self._engine.connect() as connection:
            _require_vessel(connection, vessel_id)
            document = connection.execute(
                select(vessel_revision.c.document).where(
                    vessel_revision.c.vessel_id == vessel_id,
                    vessel_revision.c.number == number,
                )
            ).scalar_one_or_none()
        if document is None:
            raise RevisionNotFound((vessel_id, number))
        return VesselRevision.model_validate(document)

    def get_latest_revision(self, vessel_id: UUID) -> VesselRevision:
        with self._engine.connect() as connection:
            _require_vessel(connection, vessel_id)
            document = connection.execute(
                select(vessel_revision.c.document)
                .where(vessel_revision.c.vessel_id == vessel_id)
                .order_by(vessel_revision.c.number.desc())
                .limit(1)
            ).scalar_one_or_none()
        if document is None:
            raise RevisionNotFound(vessel_id)
        return VesselRevision.model_validate(document)

    def get_coefficient_dataset(self, dataset_id: UUID) -> CoefficientDataset:
        """Get the dataset with the ID. The read API uses it to pick the coefficient type.

        Raises
        ------
        DatasetNotFound: No published revision refers to the dataset ID.
        """
        with self._engine.connect() as connection:
            coefficient_type = _dataset_type(connection, dataset_id)
        if coefficient_type in (None, RAO):
            raise DatasetNotFound(dataset_id)
        return CoefficientDataset(
            dataset_id=dataset_id, coefficient_type=coefficient_type
        )

    def get_environmental_load_coefficients(
        self, dataset: CoefficientDataset
    ) -> EnvironmentalLoadCoefficients:
        if dataset.coefficient_type not in ENVIRONMENTAL_TYPES:
            raise ValueError(
                f"Dataset coefficient type {dataset.coefficient_type} is not wind or current."
            )
        return self._arrays_of(
            dataset.dataset_id,
            dataset.coefficient_type,
            EnvironmentalLoadCoefficients,
            CoefficientsNotFound,
        )

    def get_mean_wave_drift_coefficients(
        self, dataset: CoefficientDataset
    ) -> MeanWaveDriftCoefficients:
        if dataset.coefficient_type != CoefficientType.mean_wave_drift:
            raise ValueError(
                f"Dataset coefficient type {dataset.coefficient_type} is not mean wave drift."
            )
        return self._arrays_of(
            dataset.dataset_id,
            dataset.coefficient_type,
            MeanWaveDriftCoefficients,
            CoefficientsNotFound,
        )

    def get_rao_dataset(self, dataset_id: UUID) -> RaoDataset:
        """Get the RAO dataset with the ID. The read API uses it to check the arrays.

        Raises
        ------
        DatasetNotFound: No published revision refers to the RAO dataset ID.
        """
        with self._engine.connect() as connection:
            return _rao_dataset(connection, dataset_id)

    def get_rao(self, dataset: RaoDataset) -> Rao:
        rao = self._arrays_of(dataset.dataset_id, RAO, Rao, RaoNotFound)
        dataset.check_rao(rao)
        return rao

    def _arrays_of[T: Arrays](
        self,
        dataset_id: UUID,
        dataset_type: str,
        model: type[T],
        not_found: type[KeyError],
    ) -> T:
        with self._engine.connect() as connection:
            row = (
                connection.execute(
                    select(coefficient_dataset).where(
                        coefficient_dataset.c.dataset_id == dataset_id
                    )
                )
                .mappings()
                .first()
            )
        if (
            row is None
            or row["coefficient_type"] != dataset_type
            or row["blob_path"] is None
        ):
            raise not_found(dataset_id)
        try:
            return self._store.read(row["blob_path"], model)
        except ObjectNotFoundError as error:
            raise not_found(dataset_id) from error


class PostgresVesselRepository:
    "The maintenance writes. Products never hold this type."

    def __init__(self, engine: Engine, store: CoefficientStore) -> None:
        self._engine = engine
        self._store = store

    def add_vessel(self, new: Vessel) -> Vessel:
        """Store a new vessel.

        Raises
        ------
        Conflict: The vessel ID exists, or another vessel holds an external identifier.
        """
        data = new.model_dump(mode="json")
        try:
            with self._engine.begin() as connection:
                connection.execute(
                    insert(vessel).values(
                        vessel_id=new.vessel_id,
                        name=new.name,
                        vessel_type=new.vessel_type,
                        hull_form=new.hull_form.value,
                        dp_class=new.dp_class,
                        class_notations=data["class_notations"],
                        main_dimensions=data["main_dimensions"],
                    )
                )
                if new.external_identifiers:
                    connection.execute(
                        insert(external_identifier),
                        [
                            {
                                "vessel_id": new.vessel_id,
                                "scheme": identifier.scheme.value,
                                "value": identifier.value,
                                "position": position,
                            }
                            for position, identifier in enumerate(
                                new.external_identifiers
                            )
                        ],
                    )
        except IntegrityError as error:
            raise Conflict(
                "The vessel ID or one of the external identifiers is already in use."
            ) from error
        return new

    def delete_vessel(self, vessel_id: UUID) -> None:
        """Delete a vessel with its revisions, datasets and coefficient arrays.

        Published revisions never change in the real service. Delete exists for
        local development only.

        Raises
        ------
        VesselNotFound: No vessel has the vessel ID.
        """
        with self._engine.begin() as connection:
            paths = connection.execute(
                select(coefficient_dataset.c.blob_path).where(
                    coefficient_dataset.c.vessel_id == vessel_id,
                    coefficient_dataset.c.blob_path.is_not(None),
                )
            ).scalars().all()
            deleted = connection.execute(
                delete(vessel)
                .where(vessel.c.vessel_id == vessel_id)
                .returning(vessel.c.vessel_id)
            ).first()
            if deleted is None:
                raise VesselNotFound(vessel_id)
        for path in paths:
            self._store.delete(path)

    def publish_revision(
        self, vessel_id: UUID, content: Mapping[str, Any]
    ) -> VesselRevision:
        """Publish the content as the next numbered revision of the vessel.

        The service sets `vessel_id`, `number` and `published_at`. The vessel row
        lock makes concurrent publishes take consecutive numbers.

        Raises
        ------
        VesselNotFound: No vessel has the vessel ID.
        pydantic.ValidationError: The content breaks a `VesselRevision` rule.
        Conflict: A coefficient or RAO dataset ID belongs to another vessel, or
            has another type in an earlier revision.
        """
        with self._engine.begin() as connection:
            _require_vessel(connection, vessel_id, lock=True)
            latest = connection.execute(
                select(func.coalesce(func.max(vessel_revision.c.number), 0)).where(
                    vessel_revision.c.vessel_id == vessel_id
                )
            ).scalar_one()
            revision = VesselRevision.model_validate(
                {
                    **content,
                    "vessel_id": vessel_id,
                    "number": latest + 1,
                    "published_at": datetime.now(UTC),
                }
            )
            connection.execute(
                insert(vessel_revision).values(
                    vessel_id=vessel_id,
                    number=revision.number,
                    published_at=revision.published_at,
                    document=revision.model_dump(mode="json"),
                )
            )
            for condition in revision.loading_conditions:
                for dataset in condition.coefficient_datasets:
                    self._register_dataset(
                        connection,
                        vessel_id,
                        dataset.dataset_id,
                        dataset.coefficient_type.value,
                    )
                if condition.rao is not None:
                    self._register_dataset(
                        connection, vessel_id, condition.rao.dataset_id, RAO
                    )
        return revision

    @staticmethod
    def _register_dataset(
        connection: Connection, vessel_id: UUID, dataset_id: UUID, dataset_type: str
    ) -> None:
        known = (
            connection.execute(
                select(coefficient_dataset).where(
                    coefficient_dataset.c.dataset_id == dataset_id
                )
            )
            .mappings()
            .first()
        )
        if known is None:
            connection.execute(
                insert(coefficient_dataset).values(
                    dataset_id=dataset_id,
                    vessel_id=vessel_id,
                    coefficient_type=dataset_type,
                )
            )
        elif known["vessel_id"] != vessel_id or known["coefficient_type"] != dataset_type:
            raise Conflict(
                f"Dataset {dataset_id} already belongs to another vessel or has "
                "another type."
            )

    def store_coefficients(
        self, dataset_id: UUID, content: Mapping[str, Any]
    ) -> Coefficients:
        """Validate and store the coefficient arrays of a dataset. Replaces earlier arrays.

        Raises
        ------
        DatasetNotFound: No published revision refers to the coefficient dataset ID.
        pydantic.ValidationError: The arrays break a coefficient model rule.
        InvalidRequest: The coefficient type of the arrays differs from the dataset.
        """
        with self._engine.connect() as connection:
            coefficient_type = _dataset_type(connection, dataset_id)
        if coefficient_type in (None, RAO):
            raise DatasetNotFound(dataset_id)

        coefficients: Coefficients
        if coefficient_type in ENVIRONMENTAL_TYPES:
            coefficients = EnvironmentalLoadCoefficients.model_validate(content)
            if coefficients.coefficient_type != coefficient_type:
                raise InvalidRequest(
                    f"Dataset {dataset_id} holds {coefficient_type} coefficients, "
                    f"not {coefficients.coefficient_type}."
                )
        else:
            coefficients = MeanWaveDriftCoefficients.model_validate(content)

        self._write_arrays(dataset_id, coefficients)
        return coefficients

    def store_rao(self, dataset_id: UUID, content: Mapping[str, Any]) -> Rao:
        """Validate and store the RAO arrays of an RAO dataset. Replaces earlier arrays.

        The arrays must agree with the RAO dataset of the latest revision that
        refers to it (`RaoDataset.check_rao`).

        Raises
        ------
        DatasetNotFound: No published revision refers to the RAO dataset ID.
        pydantic.ValidationError: The arrays break an `Rao` rule.
        InvalidRequest: The arrays do not agree with the RAO dataset.
        """
        with self._engine.connect() as connection:
            dataset = _rao_dataset(connection, dataset_id)
        rao = Rao.model_validate(content)
        try:
            dataset.check_rao(rao)
        except ValueError as error:
            raise InvalidRequest(str(error)) from error
        self._write_arrays(dataset_id, rao)
        return rao

    def _write_arrays(self, dataset_id: UUID, arrays: Arrays) -> None:
        path = self._store.write(dataset_id, arrays)
        with self._engine.begin() as connection:
            connection.execute(
                coefficient_dataset.update()
                .where(coefficient_dataset.c.dataset_id == dataset_id)
                .values(blob_path=path)
            )

"""`PostgresVesselReader` against the ODT `VesselReader` contract.

The cases mirror `packages/vessel/test/test_vessel_reader.py` in ODT. That suite
fixes its reader list inside ODT, so this file repeats the cases here.
"""

from uuid import uuid4

import pytest
from cosl_prospector import (
    CURRENT_DATASET,
    DRIFT_DATASET,
    FOURINSIGHT_ID,
    PROSPECTOR_ID,
    WIND_DATASET,
    prospector_vessel,
)
from offshore_decision_tools.vessel import (
    CoefficientDataset,
    CoefficientsNotFound,
    CoefficientType,
    ExternalIdentifier,
    IdentifierScheme,
    RevisionNotFound,
    VesselNotFound,
)

EMPTY_VESSEL_ID = uuid4()


@pytest.fixture
def reader(services, revision_body, coefficient_bodies):
    "COSL Prospector with revisions 1 and 2, and one vessel with no revision."
    repository = services.repository
    repository.add_vessel(prospector_vessel())
    repository.add_vessel(
        prospector_vessel().model_copy(
            update={"vessel_id": EMPTY_VESSEL_ID, "external_identifiers": ()}
        )
    )
    repository.publish_revision(PROSPECTOR_ID, revision_body)
    repository.publish_revision(PROSPECTOR_ID, revision_body)
    for dataset_id, body in coefficient_bodies.items():
        repository.store_coefficients(dataset_id, body)
    return services.reader


def test_get_vessels_gives_every_vessel(reader):
    assert {v.vessel_id for v in reader.get_vessels()} == {
        PROSPECTOR_ID,
        EMPTY_VESSEL_ID,
    }


def test_get_vessel_round_trips_every_field(reader):
    assert reader.get_vessel(PROSPECTOR_ID).model_dump() == (
        prospector_vessel().model_dump()
    )


def test_get_vessel_raises_vessel_not_found(reader):
    with pytest.raises(VesselNotFound):
        reader.get_vessel(uuid4())


def test_find_vessel_by_fourinsight_id(reader):
    identifier = ExternalIdentifier(
        scheme=IdentifierScheme.fourinsight, value=FOURINSIGHT_ID
    )
    assert reader.find_vessel(identifier).vessel_id == PROSPECTOR_ID


def test_find_vessel_raises_vessel_not_found(reader):
    identifier = ExternalIdentifier(
        scheme=IdentifierScheme.fourinsight, value=str(uuid4())
    )
    with pytest.raises(VesselNotFound):
        reader.find_vessel(identifier)


def test_get_revision(reader):
    assert reader.get_revision(PROSPECTOR_ID, 1).number == 1


def test_get_revision_raises_revision_not_found(reader):
    with pytest.raises(RevisionNotFound):
        reader.get_revision(PROSPECTOR_ID, 99)


def test_get_revision_of_unknown_vessel_raises_vessel_not_found(reader):
    with pytest.raises(VesselNotFound):
        reader.get_revision(uuid4(), 1)


def test_latest_revision_has_the_highest_number(reader):
    assert reader.get_latest_revision(PROSPECTOR_ID).number == 2


def test_latest_revision_of_vessel_with_no_revision_raises(reader):
    with pytest.raises(RevisionNotFound):
        reader.get_latest_revision(EMPTY_VESSEL_ID)


def test_latest_revision_of_unknown_vessel_raises_vessel_not_found(reader):
    with pytest.raises(VesselNotFound):
        reader.get_latest_revision(uuid4())


@pytest.mark.parametrize(
    ("dataset_id", "coefficient_type"),
    [(WIND_DATASET, CoefficientType.wind), (CURRENT_DATASET, CoefficientType.current)],
)
def test_get_environmental_load_coefficients(reader, dataset_id, coefficient_type):
    dataset = CoefficientDataset(
        dataset_id=dataset_id, coefficient_type=coefficient_type
    )
    assert (
        reader.get_environmental_load_coefficients(dataset).coefficient_type
        == coefficient_type
    )


def test_get_coefficients_from_the_revision_dataset(reader):
    condition = reader.get_latest_revision(PROSPECTOR_ID).loading_condition("operating")
    dataset = condition.coefficient_dataset(CoefficientType.mean_wave_drift)

    drift = reader.get_mean_wave_drift_coefficients(dataset)

    assert len(drift.surge) == len(drift.angles_deg)


def test_environmental_coefficients_reject_a_drift_dataset(reader):
    dataset = CoefficientDataset(
        dataset_id=DRIFT_DATASET, coefficient_type=CoefficientType.mean_wave_drift
    )
    with pytest.raises(ValueError, match="not wind or current"):
        reader.get_environmental_load_coefficients(dataset)


def test_drift_coefficients_reject_a_wind_dataset(reader):
    dataset = CoefficientDataset(
        dataset_id=WIND_DATASET, coefficient_type=CoefficientType.wind
    )
    with pytest.raises(ValueError, match="not mean wave drift"):
        reader.get_mean_wave_drift_coefficients(dataset)


def test_dataset_with_wrong_coefficient_type_raises_coefficients_not_found(reader):
    dataset = CoefficientDataset(
        dataset_id=WIND_DATASET, coefficient_type=CoefficientType.current
    )
    with pytest.raises(CoefficientsNotFound):
        reader.get_environmental_load_coefficients(dataset)


def test_unknown_dataset_raises_coefficients_not_found(reader):
    dataset = CoefficientDataset(
        dataset_id=uuid4(), coefficient_type=CoefficientType.wind
    )
    with pytest.raises(CoefficientsNotFound):
        reader.get_environmental_load_coefficients(dataset)


def test_dataset_without_uploaded_arrays_raises_coefficients_not_found(
    services, revision_body
):
    services.repository.add_vessel(prospector_vessel())
    services.repository.publish_revision(PROSPECTOR_ID, revision_body)
    dataset = CoefficientDataset(
        dataset_id=WIND_DATASET, coefficient_type=CoefficientType.wind
    )
    with pytest.raises(CoefficientsNotFound):
        services.reader.get_environmental_load_coefficients(dataset)

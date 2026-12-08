"""RAO datasets: publish with a revision, upload the arrays, read them back.

The data is Seven Vega from `vessels/Seven Vega`: two RAOs (LC2, LC3), 0 to 180
degrees with `symmetry`, each on its own loading condition.
"""

from uuid import uuid4

import pytest
from offshore_decision_tools.vessel import RaoNotFound, Vessel

from vessel_hub.errors import DatasetNotFound


@pytest.fixture
def vessel_id(client, seven_vega_vessel_body, seven_vega_revision_body) -> str:
    vessel_id = client.post(
        "/maintenance/vessels", json=seven_vega_vessel_body
    ).json["vessel_id"]
    client.post(
        f"/maintenance/vessels/{vessel_id}/revisions", json=seven_vega_revision_body
    )
    return vessel_id


@pytest.fixture
def first_rao(seven_vega_raos) -> tuple:
    "The first RAO dataset and its arrays as a PUT body."
    dataset, rao = next(iter(seven_vega_raos.items()))
    return dataset.dataset_id, rao.model_dump(mode="json")


def test_upload_and_read_every_rao(client, vessel_id, seven_vega_raos):
    for dataset, rao in seven_vega_raos.items():
        body = rao.model_dump(mode="json")
        assert client.put(f"/maintenance/raos/{dataset.dataset_id}", json=body).status_code == 204

        response = client.get(f"/api/v1/raos/{dataset.dataset_id}")

        assert response.status_code == 200
        assert response.json == body


def test_revision_holds_the_raos_and_the_instrumentation(client, vessel_id):
    revision = client.get(f"/api/v1/vessels/{vessel_id}/revisions/latest").json

    assert [c["rao"]["name"] for c in revision["loading_conditions"]] == [
        "Vega_Nov21_LC2",
        "Vega_Nov21_LC3",
    ]
    assert revision["instrumentation"]["gateway"]["sampling_freq_hz"] == 5.12
    assert revision["actuators"] == []


def test_rao_without_arrays_gives_404(client, vessel_id, first_rao):
    dataset_id, _ = first_rao
    assert client.get(f"/api/v1/raos/{dataset_id}").status_code == 404


def test_unknown_rao_dataset_gives_404(client, first_rao):
    _, body = first_rao
    assert client.get(f"/api/v1/raos/{uuid4()}").status_code == 404
    assert client.put(f"/maintenance/raos/{uuid4()}", json=body).status_code == 404


def test_upload_rejects_angles_outside_the_symmetric_half(client, vessel_id, first_rao):
    "The dataset says `symmetry`, so the angles stop at 180 degrees."
    dataset_id, body = first_rao
    body["angles"] = [a * 2 for a in body["angles"]]

    response = client.put(f"/maintenance/raos/{dataset_id}", json=body)

    assert response.status_code == 422
    assert "outside 0 to 180" in response.json["error"]


def test_rao_and_coefficient_routes_do_not_mix(client, vessel_id, first_rao):
    dataset_id, body = first_rao
    client.put(f"/maintenance/raos/{dataset_id}", json=body)

    assert client.get(f"/api/v1/coefficients/{dataset_id}").status_code == 404
    assert client.put(f"/maintenance/coefficients/{dataset_id}", json={}).status_code == 404


def test_rao_dataset_id_belongs_to_one_vessel(
    client, seven_vega_vessel_body, seven_vega_revision_body
):
    first = client.post("/maintenance/vessels", json=seven_vega_vessel_body).json["vessel_id"]
    second = client.post(
        "/maintenance/vessels",
        json={**seven_vega_vessel_body, "name": "Sister ship", "external_identifiers": []},
    ).json["vessel_id"]
    client.post(f"/maintenance/vessels/{first}/revisions", json=seven_vega_revision_body)

    response = client.post(
        f"/maintenance/vessels/{second}/revisions", json=seven_vega_revision_body
    )

    assert response.status_code == 409


def test_reader_get_rao(services, seven_vega_vessel_body, seven_vega_revision_body, seven_vega_raos):
    vessel = services.repository.add_vessel(
        Vessel.model_validate({**seven_vega_vessel_body, "vessel_id": uuid4()})
    )
    services.repository.publish_revision(vessel.vessel_id, seven_vega_revision_body)
    reader = services.reader
    dataset = reader.get_latest_revision(vessel.vessel_id).loading_conditions[0].rao
    rao = seven_vega_raos[dataset]

    with pytest.raises(RaoNotFound):
        reader.get_rao(dataset)
    services.repository.store_rao(dataset.dataset_id, rao.model_dump(mode="json"))

    assert reader.get_rao_dataset(dataset.dataset_id) == dataset
    assert reader.get_rao(dataset) == rao
    with pytest.raises(DatasetNotFound):
        reader.get_rao_dataset(uuid4())

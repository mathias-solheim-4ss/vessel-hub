from uuid import uuid4

import pytest
from cosl_prospector import (
    DRIFT_DATASET,
    FOURINSIGHT_ID,
    IMO_NUMBER,
    WIND_DATASET,
)


@pytest.fixture
def vessel_id(client, vessel_body, revision_body, coefficient_bodies) -> str:
    "COSL Prospector, published two times, with all coefficient arrays."
    vessel_id = client.post("/maintenance/vessels", json=vessel_body).json["vessel_id"]
    for _ in range(2):
        client.post(f"/maintenance/vessels/{vessel_id}/revisions", json=revision_body)
    for dataset_id, body in coefficient_bodies.items():
        client.put(f"/maintenance/coefficients/{dataset_id}", json=body)
    return vessel_id


def test_no_vessels(client):
    response = client.get("/api/v1/vessels")
    assert response.status_code == 200
    assert response.json == []


def test_get_vessels(client, vessel_id):
    assert [v["vessel_id"] for v in client.get("/api/v1/vessels").json] == [vessel_id]


def test_get_vessel(client, vessel_id):
    response = client.get(f"/api/v1/vessels/{vessel_id}")
    assert response.json["name"] == "COSL Prospector"


@pytest.mark.parametrize(
    ("scheme", "value"), [("fourinsight", FOURINSIGHT_ID), ("imo", IMO_NUMBER)]
)
def test_find_vessel(client, vessel_id, scheme, value):
    response = client.get(f"/api/v1/vessels?scheme={scheme}&value={value}")
    assert response.json["vessel_id"] == vessel_id


def test_find_vessel_gives_404_for_unknown_identifier(client, vessel_id):
    response = client.get("/api/v1/vessels?scheme=imo&value=0000000")
    assert response.status_code == 404


def test_find_vessel_rejects_unknown_scheme(client):
    assert client.get("/api/v1/vessels?scheme=mmsi&value=1").status_code == 422


def test_find_vessel_needs_scheme_and_value(client):
    assert client.get("/api/v1/vessels?scheme=imo").status_code == 422


def test_get_unknown_vessel_gives_404(client):
    assert client.get(f"/api/v1/vessels/{uuid4()}").status_code == 404


def test_latest_revision(client, vessel_id):
    response = client.get(f"/api/v1/vessels/{vessel_id}/revisions/latest")
    assert response.json["number"] == 2


def test_revision_by_number(client, vessel_id):
    response = client.get(f"/api/v1/vessels/{vessel_id}/revisions/1")
    assert response.json["number"] == 1
    assert len(response.json["actuators"]) == 6


def test_unknown_revision_gives_404(client, vessel_id):
    assert client.get(f"/api/v1/vessels/{vessel_id}/revisions/9").status_code == 404


def test_wind_coefficients(client, vessel_id, coefficient_bodies):
    response = client.get(f"/api/v1/coefficients/{WIND_DATASET}")
    assert response.json == coefficient_bodies[WIND_DATASET]


def test_mean_wave_drift_coefficients(client, vessel_id, coefficient_bodies):
    response = client.get(f"/api/v1/coefficients/{DRIFT_DATASET}")
    assert response.json == coefficient_bodies[DRIFT_DATASET]


def test_unknown_dataset_gives_404(client):
    assert client.get(f"/api/v1/coefficients/{uuid4()}").status_code == 404


def test_health(client):
    assert client.get("/health").json == {"status": "ok"}

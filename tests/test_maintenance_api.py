from uuid import uuid4

from cosl_prospector import CURRENT_DATASET, DRIFT_DATASET, WIND_DATASET


def add_vessel(client, body) -> str:
    response = client.post("/maintenance/vessels", json=body)
    assert response.status_code == 201, response.json
    return response.json["vessel_id"]


def test_add_vessel_generates_the_vessel_id(client, vessel_body):
    response = client.post("/maintenance/vessels", json=vessel_body)

    assert response.status_code == 201
    assert response.json["vessel_id"]
    assert response.json["name"] == "COSL Prospector"


def test_add_vessel_rejects_a_given_vessel_id(client, vessel_body):
    response = client.post(
        "/maintenance/vessels", json={**vessel_body, "vessel_id": str(uuid4())}
    )
    assert response.status_code == 422


def test_add_vessel_rejects_an_invalid_vessel(client, vessel_body):
    response = client.post("/maintenance/vessels", json={**vessel_body, "dp_class": 7})

    assert response.status_code == 422
    assert response.json["details"][0]["loc"] == ["dp_class"]


def test_add_vessel_rejects_a_non_object_body(client):
    assert client.post("/maintenance/vessels", json=[1, 2]).status_code == 422


def test_external_identifier_belongs_to_one_vessel(client, vessel_body):
    add_vessel(client, vessel_body)

    response = client.post(
        "/maintenance/vessels", json={**vessel_body, "name": "Another rig"}
    )
    assert response.status_code == 409


def test_list_and_delete_vessel(client, vessel_body):
    vessel_id = add_vessel(client, vessel_body)
    assert [v["vessel_id"] for v in client.get("/maintenance/vessels").json] == [
        vessel_id
    ]

    assert client.delete(f"/maintenance/vessels/{vessel_id}").status_code == 204
    assert client.get("/maintenance/vessels").json == []


def test_delete_unknown_vessel_gives_404(client):
    assert client.delete(f"/maintenance/vessels/{uuid4()}").status_code == 404


def test_publish_revisions_take_consecutive_numbers(client, vessel_body, revision_body):
    vessel_id = add_vessel(client, vessel_body)
    url = f"/maintenance/vessels/{vessel_id}/revisions"

    first = client.post(url, json=revision_body)
    second = client.post(url, json=revision_body)

    assert (first.status_code, second.status_code) == (201, 201)
    assert (first.json["number"], second.json["number"]) == (1, 2)
    assert first.json["vessel_id"] == vessel_id


def test_publish_rejects_server_set_fields(client, vessel_body, revision_body):
    vessel_id = add_vessel(client, vessel_body)
    response = client.post(
        f"/maintenance/vessels/{vessel_id}/revisions",
        json={**revision_body, "number": 7},
    )
    assert response.status_code == 422


def test_publish_rejects_an_unresolved_switchboard(client, vessel_body, revision_body):
    vessel_id = add_vessel(client, vessel_body)
    revision_body["actuators"][0]["switchboard"] = "SWBD_9"

    response = client.post(
        f"/maintenance/vessels/{vessel_id}/revisions", json=revision_body
    )

    assert response.status_code == 422
    assert "SWBD_9" in response.json["details"][0]["msg"]


def test_publish_for_unknown_vessel_gives_404(client, revision_body):
    response = client.post(
        f"/maintenance/vessels/{uuid4()}/revisions", json=revision_body
    )
    assert response.status_code == 404


def test_dataset_id_belongs_to_one_vessel(client, vessel_body, revision_body):
    first = add_vessel(client, vessel_body)
    second = add_vessel(
        client, {**vessel_body, "name": "Sister rig", "external_identifiers": []}
    )
    client.post(f"/maintenance/vessels/{first}/revisions", json=revision_body)

    response = client.post(
        f"/maintenance/vessels/{second}/revisions", json=revision_body
    )
    assert response.status_code == 409


def test_store_coefficients(client, vessel_body, revision_body, coefficient_bodies):
    vessel_id = add_vessel(client, vessel_body)
    client.post(f"/maintenance/vessels/{vessel_id}/revisions", json=revision_body)

    for dataset_id, body in coefficient_bodies.items():
        response = client.put(f"/maintenance/coefficients/{dataset_id}", json=body)
        assert response.status_code == 204


def test_store_coefficients_rejects_another_type(
    client, vessel_body, revision_body, coefficient_bodies
):
    vessel_id = add_vessel(client, vessel_body)
    client.post(f"/maintenance/vessels/{vessel_id}/revisions", json=revision_body)

    current_into_wind = client.put(
        f"/maintenance/coefficients/{WIND_DATASET}",
        json=coefficient_bodies[CURRENT_DATASET],
    )
    drift_into_wind = client.put(
        f"/maintenance/coefficients/{WIND_DATASET}",
        json=coefficient_bodies[DRIFT_DATASET],
    )

    assert current_into_wind.status_code == 422
    assert drift_into_wind.status_code == 422


def test_store_coefficients_for_unknown_dataset_gives_404(client, coefficient_bodies):
    response = client.put(
        f"/maintenance/coefficients/{uuid4()}", json=coefficient_bodies[WIND_DATASET]
    )
    assert response.status_code == 404


def test_delete_vessel_removes_the_coefficient_arrays(
    client, services, vessel_body, revision_body, coefficient_bodies
):
    vessel_id = add_vessel(client, vessel_body)
    client.post(f"/maintenance/vessels/{vessel_id}/revisions", json=revision_body)
    client.put(
        f"/maintenance/coefficients/{WIND_DATASET}",
        json=coefficient_bodies[WIND_DATASET],
    )
    storage = services.reader._store._storage
    path = f"coefficients/{WIND_DATASET}.json"
    assert storage.object_exists(path)

    client.delete(f"/maintenance/vessels/{vessel_id}")

    assert not storage.object_exists(path)

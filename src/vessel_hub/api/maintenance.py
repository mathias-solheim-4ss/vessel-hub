"""Maintenance API: the write side. No authentication yet (local development only)."""

from typing import Any
from uuid import UUID, uuid4

from flask import Blueprint, jsonify, request
from offshore_decision_tools.vessel import Vessel

from vessel_hub.app import services
from vessel_hub.errors import InvalidRequest

blueprint = Blueprint("maintenance", __name__, url_prefix="/maintenance")


def _json_object(server_set: set[str]) -> dict[str, Any]:
    "The request body as a JSON object. Rejects the fields that the service sets."
    body = request.get_json()
    if not isinstance(body, dict):
        raise InvalidRequest("The request body must be a JSON object.")
    given = sorted(server_set & body.keys())
    if given:
        raise InvalidRequest(f"The service sets these fields: {', '.join(given)}.")
    return body


@blueprint.get("/vessels")
def list_vessels():
    vessels = services().reader.get_vessels()
    return jsonify([v.model_dump(mode="json") for v in vessels])


@blueprint.post("/vessels")
def add_vessel():
    body = _json_object({"vessel_id"})
    new = Vessel.model_validate({**body, "vessel_id": uuid4()})
    services().repository.add_vessel(new)
    return jsonify(new.model_dump(mode="json")), 201


@blueprint.delete("/vessels/<uuid:vessel_id>")
def delete_vessel(vessel_id: UUID):
    services().repository.delete_vessel(vessel_id)
    return "", 204


@blueprint.post("/vessels/<uuid:vessel_id>/revisions")
def publish_revision(vessel_id: UUID):
    body = _json_object({"vessel_id", "number", "published_at"})
    revision = services().repository.publish_revision(vessel_id, body)
    return jsonify(revision.model_dump(mode="json")), 201


@blueprint.put("/coefficients/<uuid:dataset_id>")
def store_coefficients(dataset_id: UUID):
    body = _json_object(set())
    services().repository.store_coefficients(dataset_id, body)
    return "", 204


@blueprint.put("/raos/<uuid:dataset_id>")
def store_rao(dataset_id: UUID):
    body = _json_object(set())
    services().repository.store_rao(dataset_id, body)
    return "", 204

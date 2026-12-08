"""Read API for products. Read-only; each route maps to one `VesselReader` method."""

from uuid import UUID

from flask import Blueprint, jsonify, request
from offshore_decision_tools.vessel import CoefficientType, ExternalIdentifier

from vessel_hub.app import services
from vessel_hub.errors import InvalidRequest

blueprint = Blueprint("read", __name__, url_prefix="/api/v1")


@blueprint.get("/vessels")
def get_vessels():
    "All vessels, or with `?scheme=…&value=…` the one vessel that holds the identifier."
    scheme = request.args.get("scheme")
    value = request.args.get("value")
    if scheme is None and value is None:
        vessels = services().reader.get_vessels()
        return jsonify([v.model_dump(mode="json") for v in vessels])
    if scheme is None or value is None:
        raise InvalidRequest("Give both `scheme` and `value`, or neither.")
    identifier = ExternalIdentifier.model_validate({"scheme": scheme, "value": value})
    return jsonify(services().reader.find_vessel(identifier).model_dump(mode="json"))


@blueprint.get("/vessels/<uuid:vessel_id>")
def get_vessel(vessel_id: UUID):
    return jsonify(services().reader.get_vessel(vessel_id).model_dump(mode="json"))


@blueprint.get("/vessels/<uuid:vessel_id>/revisions/latest")
def get_latest_revision(vessel_id: UUID):
    revision = services().reader.get_latest_revision(vessel_id)
    return jsonify(revision.model_dump(mode="json"))


@blueprint.get("/vessels/<uuid:vessel_id>/revisions/<int:number>")
def get_revision(vessel_id: UUID, number: int):
    revision = services().reader.get_revision(vessel_id, number)
    return jsonify(revision.model_dump(mode="json"))


@blueprint.get("/coefficients/<uuid:dataset_id>")
def get_coefficients(dataset_id: UUID):
    reader = services().reader
    dataset = reader.get_coefficient_dataset(dataset_id)
    if dataset.coefficient_type == CoefficientType.mean_wave_drift:
        coefficients = reader.get_mean_wave_drift_coefficients(dataset)
    else:
        coefficients = reader.get_environmental_load_coefficients(dataset)
    return jsonify(coefficients.model_dump(mode="json"))


@blueprint.get("/raos/<uuid:dataset_id>")
def get_rao(dataset_id: UUID):
    reader = services().reader
    rao = reader.get_rao(reader.get_rao_dataset(dataset_id))
    return jsonify(rao.model_dump(mode="json"))

"""OpenAPI spec and Swagger UI.

The schemas come from the ODT pydantic models, so the docs follow the published
language. The paths are listed here by hand; a test checks that every API route
is in the spec.
"""

import copy
from typing import Any

from flask import Blueprint, Response, jsonify, redirect
from offshore_decision_tools.vessel import (
    EnvironmentalLoadCoefficients,
    IdentifierScheme,
    MeanWaveDriftCoefficients,
    Rao,
    Vessel,
    VesselRevision,
)
from pydantic.json_schema import models_json_schema

blueprint = Blueprint("docs", __name__)

SWAGGER_UI_VERSION = "5.17.14"
REF = "#/components/schemas/{model}"


def _ref(name: str) -> dict[str, str]:
    return {"$ref": REF.format(model=name)}


def _without(schema: dict[str, Any], fields: set[str], title: str) -> dict[str, Any]:
    "A copy of the schema without the fields that the service sets."
    trimmed = copy.deepcopy(schema)
    trimmed["title"] = title
    for field in fields:
        trimmed["properties"].pop(field, None)
    trimmed["required"] = [f for f in trimmed.get("required", []) if f not in fields]
    return trimmed


def _schemas() -> dict[str, Any]:
    _, top = models_json_schema(
        [
            (Vessel, "validation"),
            (VesselRevision, "validation"),
            (EnvironmentalLoadCoefficients, "validation"),
            (MeanWaveDriftCoefficients, "validation"),
            (Rao, "validation"),
        ],
        ref_template=REF,
    )
    schemas = top["$defs"]
    schemas["NewVessel"] = _without(schemas["Vessel"], {"vessel_id"}, "NewVessel")
    schemas["NewRevision"] = _without(
        schemas["VesselRevision"],
        {"vessel_id", "number", "published_at"},
        "NewRevision",
    )
    schemas["Coefficients"] = {
        "oneOf": [
            _ref("EnvironmentalLoadCoefficients"),
            _ref("MeanWaveDriftCoefficients"),
        ]
    }
    schemas["Error"] = {
        "type": "object",
        "properties": {
            "error": {"type": "string"},
            "details": {"type": "array", "items": {"type": "object"}},
        },
        "required": ["error"],
    }
    return schemas


def _json(schema: dict[str, Any], description: str = "OK") -> dict[str, Any]:
    return {"description": description, "content": {"application/json": {"schema": schema}}}


def _error(description: str) -> dict[str, Any]:
    return _json(_ref("Error"), description)


def _uuid_param(name: str, description: str) -> dict[str, Any]:
    return {
        "name": name,
        "in": "path",
        "required": True,
        "description": description,
        "schema": {"type": "string", "format": "uuid"},
    }


VESSEL_ID = _uuid_param("vessel_id", "The service-generated vessel ID.")
DATASET_ID = _uuid_param("dataset_id", "A coefficient dataset ID from a published revision.")
RAO_DATASET_ID = _uuid_param("dataset_id", "An RAO dataset ID from a published revision.")
NOT_FOUND = _error("Unknown vessel, revision, or dataset.")
INVALID = _error("The body breaks a model rule, or sets a field that the service sets.")
CONFLICT = _error("An external identifier or dataset ID belongs to another vessel.")


def _paths() -> dict[str, Any]:
    vessels = {"type": "array", "items": _ref("Vessel")}
    return {
        "/health": {
            "get": {
                "tags": ["service"],
                "summary": "Check the app and the database",
                "responses": {"200": {"description": "OK"}, "503": _error("No database.")},
            }
        },
        "/maintenance/vessels": {
            "get": {
                "tags": ["maintenance"],
                "summary": "List vessels",
                "responses": {"200": _json(vessels)},
            },
            "post": {
                "tags": ["maintenance"],
                "summary": "Add a vessel",
                "description": "The service generates `vessel_id`.",
                "requestBody": {
                    "required": True,
                    "content": {"application/json": {"schema": _ref("NewVessel")}},
                },
                "responses": {
                    "201": _json(_ref("Vessel"), "Created"),
                    "409": CONFLICT,
                    "422": INVALID,
                },
            },
        },
        "/maintenance/vessels/{vessel_id}": {
            "delete": {
                "tags": ["maintenance"],
                "summary": "Remove a vessel with its revisions and arrays",
                "description": "Local development only. Published revisions never change in the real service.",
                "parameters": [VESSEL_ID],
                "responses": {"204": {"description": "Deleted"}, "404": NOT_FOUND},
            }
        },
        "/maintenance/vessels/{vessel_id}/revisions": {
            "post": {
                "tags": ["maintenance"],
                "summary": "Publish the next revision",
                "description": "The service sets `vessel_id`, `number` and `published_at`.",
                "parameters": [VESSEL_ID],
                "requestBody": {
                    "required": True,
                    "content": {"application/json": {"schema": _ref("NewRevision")}},
                },
                "responses": {
                    "201": _json(_ref("VesselRevision"), "Published"),
                    "404": NOT_FOUND,
                    "409": CONFLICT,
                    "422": INVALID,
                },
            }
        },
        "/maintenance/coefficients/{dataset_id}": {
            "put": {
                "tags": ["maintenance"],
                "summary": "Upload the arrays of a coefficient dataset",
                "description": "Wind and current take `EnvironmentalLoadCoefficients`; mean wave drift takes `MeanWaveDriftCoefficients`.",
                "parameters": [DATASET_ID],
                "requestBody": {
                    "required": True,
                    "content": {"application/json": {"schema": _ref("Coefficients")}},
                },
                "responses": {
                    "204": {"description": "Stored"},
                    "404": NOT_FOUND,
                    "422": INVALID,
                },
            }
        },
        "/maintenance/raos/{dataset_id}": {
            "put": {
                "tags": ["maintenance"],
                "summary": "Upload the arrays of an RAO dataset",
                "description": "The arrays must agree with the `RaoDataset` of the latest revision that refers to the ID: the angle range follows `degrees` and `symmetry`.",
                "parameters": [RAO_DATASET_ID],
                "requestBody": {
                    "required": True,
                    "content": {"application/json": {"schema": _ref("Rao")}},
                },
                "responses": {
                    "204": {"description": "Stored"},
                    "404": NOT_FOUND,
                    "422": INVALID,
                },
            }
        },
        "/api/v1/vessels": {
            "get": {
                "tags": ["read"],
                "summary": "List vessels, or find one by external identifier",
                "description": "Without parameters: every vessel. With `scheme` and `value`: the one vessel that holds the identifier.",
                "parameters": [
                    {
                        "name": "scheme",
                        "in": "query",
                        "schema": {
                            "type": "string",
                            "enum": [scheme.value for scheme in IdentifierScheme],
                        },
                    },
                    {"name": "value", "in": "query", "schema": {"type": "string"}},
                ],
                "responses": {
                    "200": _json({"oneOf": [vessels, _ref("Vessel")]}),
                    "404": NOT_FOUND,
                    "422": INVALID,
                },
            }
        },
        "/api/v1/vessels/{vessel_id}": {
            "get": {
                "tags": ["read"],
                "summary": "Get a vessel",
                "parameters": [VESSEL_ID],
                "responses": {"200": _json(_ref("Vessel")), "404": NOT_FOUND},
            }
        },
        "/api/v1/vessels/{vessel_id}/revisions/latest": {
            "get": {
                "tags": ["read"],
                "summary": "Get the latest published revision",
                "parameters": [VESSEL_ID],
                "responses": {"200": _json(_ref("VesselRevision")), "404": NOT_FOUND},
            }
        },
        "/api/v1/vessels/{vessel_id}/revisions/{number}": {
            "get": {
                "tags": ["read"],
                "summary": "Get a published revision by number",
                "parameters": [
                    VESSEL_ID,
                    {
                        "name": "number",
                        "in": "path",
                        "required": True,
                        "schema": {"type": "integer", "minimum": 1},
                    },
                ],
                "responses": {"200": _json(_ref("VesselRevision")), "404": NOT_FOUND},
            }
        },
        "/api/v1/coefficients/{dataset_id}": {
            "get": {
                "tags": ["read"],
                "summary": "Get the arrays of a coefficient dataset",
                "parameters": [DATASET_ID],
                "responses": {"200": _json(_ref("Coefficients")), "404": NOT_FOUND},
            }
        },
        "/api/v1/raos/{dataset_id}": {
            "get": {
                "tags": ["read"],
                "summary": "Get the arrays of an RAO dataset",
                "description": "The arrays keep the convention of the source program. The `RaoDataset` in the revision states it.",
                "parameters": [RAO_DATASET_ID],
                "responses": {"200": _json(_ref("Rao")), "404": NOT_FOUND},
            }
        },
    }


def openapi_spec() -> dict[str, Any]:
    return {
        "openapi": "3.1.0",
        "info": {
            "title": "vessel-hub",
            "version": "0.1.0",
            "description": "Vessel data service, local development build. No authentication.",
        },
        "tags": [
            {"name": "maintenance", "description": "Write side, for maintainers."},
            {"name": "read", "description": "Read-only side, for products. Mirrors the ODT `VesselReader`."},
            {"name": "service"},
        ],
        "paths": _paths(),
        "components": {"schemas": _schemas()},
    }


SWAGGER_PAGE = f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <title>vessel-hub API</title>
  <link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/swagger-ui-dist@{SWAGGER_UI_VERSION}/swagger-ui.css">
</head>
<body>
  <div id="swagger-ui"></div>
  <script src="https://cdn.jsdelivr.net/npm/swagger-ui-dist@{SWAGGER_UI_VERSION}/swagger-ui-bundle.js"></script>
  <script>SwaggerUIBundle({{url: "/openapi.json", dom_id: "#swagger-ui", tryItOutEnabled: true}});</script>
</body>
</html>
"""


@blueprint.get("/")
def index():
    return redirect("/docs")


@blueprint.get("/openapi.json")
def spec():
    return jsonify(openapi_spec())


@blueprint.get("/docs")
def swagger_ui():
    return Response(SWAGGER_PAGE, mimetype="text/html")

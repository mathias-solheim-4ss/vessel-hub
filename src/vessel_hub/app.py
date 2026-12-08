"""Flask app factory. Run with `flask --app vessel_hub.app:create_app run`."""

import json
from dataclasses import dataclass

from flask import Flask, current_app, jsonify
from offshore_decision_tools.vessel import (
    CoefficientsNotFound,
    RaoNotFound,
    RevisionNotFound,
    VesselNotFound,
)
from pydantic import ValidationError
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.exc import OperationalError

from vessel_hub.coefficients import blob_coefficient_store
from vessel_hub.errors import Conflict, DatasetNotFound, InvalidRequest
from vessel_hub.repository import PostgresVesselReader, PostgresVesselRepository
from vessel_hub.settings import Settings


@dataclass(frozen=True)
class Services:
    engine: Engine
    reader: PostgresVesselReader
    repository: PostgresVesselRepository


def services() -> Services:
    return current_app.extensions["vessel_hub"]


def _message(error: Exception) -> str:
    # A KeyError prints its argument with quotes. Show the argument itself.
    if isinstance(error, KeyError) and error.args:
        return f"Not found: {error.args[0]}"
    return str(error)


def create_app(settings: Settings | None = None) -> Flask:
    settings = settings or Settings.from_env()
    app = Flask(__name__)
    app.json.sort_keys = False  # Keep the field order of the ODT models.

    engine = create_engine(settings.database_url, pool_pre_ping=True)
    store = blob_coefficient_store(
        settings.blob_connection_string, settings.blob_container
    )
    app.extensions["vessel_hub"] = Services(
        engine=engine,
        reader=PostgresVesselReader(engine, store),
        repository=PostgresVesselRepository(engine, store),
    )

    from vessel_hub.api.docs import blueprint as docs
    from vessel_hub.api.maintenance import blueprint as maintenance
    from vessel_hub.api.read import blueprint as read

    app.register_blueprint(maintenance)
    app.register_blueprint(read)
    app.register_blueprint(docs)

    @app.get("/health")
    def health():
        try:
            with services().engine.connect() as connection:
                connection.execute(text("SELECT 1"))
        except OperationalError:
            return jsonify(status="error", database="unreachable"), 503
        return jsonify(status="ok")

    @app.errorhandler(VesselNotFound)
    @app.errorhandler(RevisionNotFound)
    @app.errorhandler(CoefficientsNotFound)
    @app.errorhandler(RaoNotFound)
    @app.errorhandler(DatasetNotFound)
    def not_found(error: KeyError):
        return jsonify(error=_message(error)), 404

    @app.errorhandler(ValidationError)
    def invalid(error: ValidationError):
        details = json.loads(error.json(include_url=False))
        return jsonify(error="Validation failed.", details=details), 422

    @app.errorhandler(InvalidRequest)
    def invalid_request(error: InvalidRequest):
        return jsonify(error=str(error)), 422

    @app.errorhandler(Conflict)
    def conflict(error: Conflict):
        return jsonify(error=str(error)), 409

    return app

"""Test fixtures. The tests need the compose services: `docker compose up -d postgres azurite`.

The COSL Prospector fixture comes from the ODT vessel test suite in the sibling
checkout, so the tests use the same valid revision and coefficient arrays as ODT.
"""

import os
import sys
from pathlib import Path
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import OperationalError

from vessel_hub.app import create_app
from vessel_hub.settings import AZURITE_CONNECTION_STRING, Settings
from vessel_hub.tables import metadata

ODT_ROOT = Path(
    os.environ.get("ODT_ROOT", Path(__file__).resolve().parents[2] / "offshore-decision-tools")
)
sys.path.insert(0, str(ODT_ROOT / "packages" / "vessel" / "test"))

import cosl_prospector  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import seed_seven_vega  # noqa: E402

TEST_DATABASE_URL = os.environ.get(
    "TEST_DATABASE_URL",
    "postgresql+psycopg://vessel_hub:vessel_hub@localhost:5432/vessel_hub_test",
)
SERVER_SET = ("vessel_id", "number", "published_at")


@pytest.fixture(scope="session")
def settings():
    return Settings(
        database_url=TEST_DATABASE_URL,
        blob_connection_string=os.environ.get(
            "TEST_BLOB_CONNECTION_STRING", AZURITE_CONNECTION_STRING
        ),
        blob_container=f"test-{uuid4().hex[:12]}",
    )


@pytest.fixture(scope="session")
def engine(settings):
    engine = create_engine(settings.database_url)
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
    except OperationalError as error:
        pytest.exit(
            f"No test database ({error.orig}). Run `docker compose up -d postgres azurite`."
        )
    metadata.drop_all(engine)
    metadata.create_all(engine)
    yield engine
    metadata.drop_all(engine)
    engine.dispose()


@pytest.fixture(scope="session")
def app(settings, engine):
    app = create_app(settings)
    yield app
    blob_service = app.extensions["vessel_hub"].reader._store._storage.blob_service_client
    blob_service.delete_container(settings.blob_container)


@pytest.fixture(autouse=True)
def empty_tables(engine):
    yield
    with engine.begin() as connection:
        connection.execute(text("TRUNCATE vessel CASCADE"))


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def services(app):
    return app.extensions["vessel_hub"]


@pytest.fixture
def vessel_body() -> dict:
    "The Prospector vessel as a POST body: no `vessel_id`."
    data = cosl_prospector.prospector_vessel().model_dump(mode="json")
    del data["vessel_id"]
    return data


@pytest.fixture
def revision_body() -> dict:
    "The Prospector revision as a POST body: no server-set fields."
    data = cosl_prospector.prospector_revision().model_dump(mode="json")
    for field in SERVER_SET:
        del data[field]
    return data


@pytest.fixture
def coefficient_bodies() -> dict:
    "The Prospector coefficient arrays as PUT bodies, keyed by dataset ID."
    return {
        dataset_id: coefficients.model_dump(mode="json")
        for dataset_id, coefficients in cosl_prospector.prospector_coefficients().items()
    }



@pytest.fixture(scope="session")
def seven_vega_raos() -> dict:
    "The Seven Vega RAO datasets (LC2, LC3) and their arrays, from `vessels/Seven Vega`."
    return seed_seven_vega.load_raos()


@pytest.fixture
def seven_vega_vessel_body() -> dict:
    return seed_seven_vega.vessel_body()


@pytest.fixture
def seven_vega_revision_body(seven_vega_raos) -> dict:
    "One loading condition per RAO, the instrumentation, no DP data."
    return seed_seven_vega.revision_body(seven_vega_raos)

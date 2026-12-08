# vessel-hub

The hosting service of the vessel data service (see the Claude Docs doc *Vessel Data
Service — Architecture*). It stores vessels and published vessel revisions in PostgreSQL,
coefficient arrays in Azure Blob Storage (Azurite locally), and serves:

* a **maintenance API** (`/maintenance`) to add and remove vessels, publish revisions, and
  upload coefficient and RAO arrays;
* a read-only **read API** (`/api/v1`) for products. Each route maps to one method of the
  ODT `VesselReader`.

All validation uses the ODT `offshore-decision-tools-vessel` models. This is a local
development setup: no authentication, no access grants, and revisions publish directly
(no draft → review step yet).

## Prerequisites

* Docker with Compose v2.
* An Azure DevOps PAT with **Packaging (read)** scope in `AZURE_ARTIFACTS_PAT` (shell or
  `.env`). `uv.lock` points at the 4subsea Azure Artifacts feed; the Docker build gets the
  PAT as a BuildKit secret, so it is not stored in the image.
* `../offshore-decision-tools` checked out on branch `MO-1664`. The Docker build
  and `uv` both take the ODT `vessel` and `object_storage` packages from there.

## Run

```bash
docker compose up --build
```

| Service | What | Host port |
|---|---|---|
| `postgres` | PostgreSQL 17, databases `vessel_hub` and `vessel_hub_test` | 5432 |
| `azurite` | Azure Blob emulator | 10000 |
| `migrate` | `alembic upgrade head`, then exits | — |
| `app` | Flask dev server with reload (`src/` and the ODT vessel source are mounted) | 8000 |

Copy `.env.example` to `.env` to change the host ports. Reset all data with
`docker compose down -v`.

### Example data

With the stack up, load one or both vessels from the host:

```bash
uv run python scripts/seed_cosl_prospector.py   # DP data and coefficients, from the ODT fixture
uv run python scripts/seed_seven_vega.py        # instrumentation and two RAOs, no DP data
```

`seed_seven_vega.py` converts the MarOps export in `vessels/Seven Vega/` (vessel object,
RAO metadata, and the RAO CSV files). The draught, the vessel type, and the reference
frame are not in the export; the script uses placeholders for them (see its docstring).

## Test

```bash
docker compose up -d postgres azurite
uv run pytest
```

The tests use the `vessel_hub_test` database and a throw-away blob container. They load the
COSL Prospector fixture from `../offshore-decision-tools/packages/vessel/test/`, and the
Seven Vega RAOs from `vessels/Seven Vega/` through `scripts/seed_seven_vega.py`.

## API

```bash
# Add a vessel. The service generates vessel_id.
curl -X POST localhost:8000/maintenance/vessels -H 'Content-Type: application/json' -d '{
  "name": "COSL Prospector", "vessel_type": "drilling_rig", "hull_form": "semi_submersible",
  "main_dimensions": {"length_overall_m": 104.5, "breadth_m": 65.0},
  "external_identifiers": [{"scheme": "fourinsight", "value": "40d0a888-1bee-4ddd-8339-0d7e309676e4"}]
}'

# Publish a revision: a VesselRevision without vessel_id, number and published_at.
curl -X POST localhost:8000/maintenance/vessels/<vessel_id>/revisions \
  -H 'Content-Type: application/json' -d @revision.json

# Upload the arrays of a coefficient dataset that a published revision refers to.
curl -X PUT localhost:8000/maintenance/coefficients/<dataset_id> \
  -H 'Content-Type: application/json' -d @wind.json

# Upload the arrays of an RAO dataset (`LoadingCondition.rao`). The angles must fit the
# dataset: 0-180 with `symmetry`, 0-360 without (degrees).
curl -X PUT localhost:8000/maintenance/raos/<dataset_id> \
  -H 'Content-Type: application/json' -d @rao.json

# Remove a vessel with its revisions and arrays (local development only).
curl -X DELETE localhost:8000/maintenance/vessels/<vessel_id>

# Read
curl localhost:8000/api/v1/vessels
curl 'localhost:8000/api/v1/vessels?scheme=fourinsight&value=40d0a888-1bee-4ddd-8339-0d7e309676e4'
curl localhost:8000/api/v1/vessels/<vessel_id>
curl localhost:8000/api/v1/vessels/<vessel_id>/revisions/latest
curl localhost:8000/api/v1/vessels/<vessel_id>/revisions/1
curl localhost:8000/api/v1/coefficients/<dataset_id>
curl localhost:8000/api/v1/raos/<dataset_id>
```

| Status | Meaning |
|---|---|
| 404 | Unknown vessel, revision, or dataset |
| 409 | External identifier or dataset ID already belongs to another vessel |
| 422 | The body breaks an ODT model rule, sets a field that the service sets, or RAO angles do not fit the RAO dataset |

## Schema

| Table | Holds |
|---|---|
| `vessel` | General information. `vessel_id` is a service-generated UUID. |
| `external_identifier` | One identifier per scheme per vessel; `(scheme, value)` is unique. |
| `vessel_revision` | The published revision as validated ODT JSON (`document`). |
| `coefficient_dataset` | Dataset ID → vessel, coefficient type (`rao` for an RAO), and blob path of the arrays. |

Add a migration with `uv run alembic revision -m "..."` (set `DATABASE_URL` to reach the
compose database).

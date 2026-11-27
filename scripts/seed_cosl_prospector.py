"""Load COSL Prospector into the local stack: the vessel, revision 1, and the
wind, current and mean wave drift coefficient arrays.

The data comes from the ODT fixture `packages/vessel/test/cosl_prospector.py`.
The vessel gets a service-generated `vessel_id` and only a 4insight identifier.
The script writes through the repository (database and blob storage), not over HTTP.

Run on the host, with the compose stack up:

    uv run python scripts/seed_cosl_prospector.py
"""

import argparse
import os
import sys
from pathlib import Path
from uuid import uuid4

from offshore_decision_tools.vessel import (
    ExternalIdentifier,
    IdentifierScheme,
    Vessel,
    VesselNotFound,
)

from vessel_hub.app import create_app

FOURINSIGHT_ID = "40d0a888-1bee-4ddd-8339-0d7e309676e4"
SERVER_SET = ("vessel_id", "number", "published_at")

ODT_ROOT = Path(
    os.environ.get(
        "ODT_ROOT", Path(__file__).resolve().parents[2] / "offshore-decision-tools"
    )
)
sys.path.insert(0, str(ODT_ROOT / "packages" / "vessel" / "test"))

import cosl_prospector  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--fourinsight-id", default=FOURINSIGHT_ID)
    args = parser.parse_args()

    services = create_app().extensions["vessel_hub"]
    identifier = ExternalIdentifier(
        scheme=IdentifierScheme.fourinsight, value=args.fourinsight_id
    )
    try:
        existing = services.reader.find_vessel(identifier)
    except VesselNotFound:
        pass
    else:
        sys.exit(
            f"A vessel with 4insight ID {args.fourinsight_id} exists already "
            f"({existing.vessel_id}). Reset with `docker compose down -v` first."
        )

    data = cosl_prospector.prospector_vessel().model_dump(mode="json")
    data["vessel_id"] = str(uuid4())
    data["external_identifiers"] = [identifier.model_dump(mode="json")]
    vessel = services.repository.add_vessel(Vessel.model_validate(data))

    revision_body = cosl_prospector.prospector_revision().model_dump(mode="json")
    for field in SERVER_SET:
        del revision_body[field]
    revision = services.repository.publish_revision(vessel.vessel_id, revision_body)

    print(f"Vessel     {vessel.name}  vessel_id={vessel.vessel_id}")
    print(f"4insight   {args.fourinsight_id}")
    print(f"Revision   {revision.number}  published_at={revision.published_at}")
    for dataset_id, coefficients in cosl_prospector.prospector_coefficients().items():
        services.repository.store_coefficients(
            dataset_id, coefficients.model_dump(mode="json")
        )
        kind = getattr(coefficients, "coefficient_type", "mean_wave_drift")
        print(f"Dataset    {kind:<16} dataset_id={dataset_id}")


if __name__ == "__main__":
    main()

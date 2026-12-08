"""Load Seven Vega into the local stack from the MarOps export in `vessels/Seven Vega`:
the vessel, revision 1 with the instrumentation and one loading condition per RAO,
and the RAO arrays.

The export holds no DP data, so the revision has no actuators and an empty power
topology. It is the anticorruption layer of ODT plan 02, section 10, for one vessel:

* `vessel_object.json` (MarOps vessel) gives the name, the main dimensions, the
  4insight ID and the instrumentation.
* `raos.json` (Cosmos DB `raos`) gives one `RaoDataset` per `type = Vessel` record.
  A record without arrays in `raos_folder/` is skipped.
* `raos_folder/<rao_name>/dir_<DDD>.0.csv` gives the arrays, kept in the source
  convention: no rotation, no mirroring, no unit conversion.

Not in the export, so placeholders, not checked against a source document:
`VESSEL_TYPE`, `DRAUGHT_M`, and the reference frame (origin at the aft end, y to port,
z up, which fits the MarOps coordinates but is not confirmed).

Run on the host, with the compose stack up:

    uv run python scripts/seed_seven_vega.py
"""

import argparse
import csv
import json
import sys
from collections.abc import Iterable
from pathlib import Path
from uuid import uuid4

from offshore_decision_tools.vessel import (
    GPS,
    Convention,
    ExternalIdentifier,
    GyroCompass,
    HullForm,
    IdentifierScheme,
    Instrumentation,
    LoadingCondition,
    MainDimensions,
    MirosRadar,
    Orientation,
    Position,
    PowerTopology,
    Rao,
    RaoDataset,
    ReferenceFrame,
    SmsGateway,
    SmsMotionChannels,
    Vessel,
    VesselNotFound,
)

from vessel_hub.app import create_app

FOLDER = Path(__file__).resolve().parents[1] / "vessels" / "Seven Vega"
COMPONENTS = ("surge", "sway", "heave", "roll", "pitch", "yaw")

VESSEL_TYPE = "pipelay_vessel"  # Placeholder: not in the export.
DRAUGHT_M = 7.5  # Placeholder for every loading condition: not in the export.


def position(xyz: list[float]) -> Position:
    return Position(x_m=xyz[0], y_m=xyz[1], z_m=xyz[2])


def convention(source: dict | None) -> Convention | None:
    "MarOps `{clockwise, coming_from, going_to}` → ODT `Convention`."
    if source is None:
        return None
    direction = "coming_from" if source.get("coming_from") else "going_to"
    return Convention(clockwise=source["clockwise"], direction=direction)


def instrumentation(source: dict) -> Instrumentation:
    gateway = source.get("gw_motion")
    gps = source.get("gps")
    gyro = source.get("gyrocompass")
    miros = source.get("miros")
    return Instrumentation(
        gateway=gateway
        and SmsGateway(
            channels=SmsMotionChannels(**gateway["channels"]),
            sampling_freq_hz=gateway["sampling_freq"],
            orientation=Orientation(
                **dict(zip(("rx", "ry", "rz"), gateway["rotation_rel_vessel"]))
            ),
            mounting_coordinates=position(gateway["coordinates"]),
        ),
        gps=gps
        and GPS(
            channels=gps["channels"],
            sampling_freq_hz=gps["sampling_freq"],
            parser=gps["parser"],
        ),
        gyro_compass=gyro
        and GyroCompass(
            channels=gyro["channels"],
            sampling_freq_hz=gyro["sampling_freq"],
            parser=gyro["parser"],
        ),
        miros_radar=miros
        and MirosRadar(
            channels=miros["channels"],
            knots=miros.get("knots"),
            wave_convention=convention(miros.get("wave_convention")),
            current_convention=convention(miros.get("current_convention")),
            wind_convention=convention(miros.get("wind_convention")),
        ),
    )


def read_rao(folder: Path) -> Rao:
    """The arrays of one RAO folder: one CSV file per wave direction.

    Each file has two header rows (degree of freedom, Amplitude/Phase) and a `Freq`
    row, then one row per frequency: the frequency, then amplitude and phase for
    surge, sway, heave, roll, pitch, and yaw.
    """
    files = sorted(folder.glob("dir_*.csv"), key=lambda f: float(f.stem[4:]))
    frequencies = None
    tables = {name: ([], []) for name in COMPONENTS}
    for file in files:
        with file.open(newline="") as handle:
            rows = list(csv.reader(handle))
        expected = [""] + [name.title() for name in COMPONENTS for _ in range(2)]
        if rows[0] != expected or rows[1][1:3] != ["Amplitude", "Phase"]:
            raise ValueError(f"{file}: unexpected header {rows[0]}")
        data = [[float(value) for value in row] for row in rows[3:]]
        file_frequencies = [row[0] for row in data]
        if frequencies is None:
            frequencies = file_frequencies
        elif file_frequencies != frequencies:
            raise ValueError(f"{file}: the frequencies differ from {files[0].name}.")
        for index, name in enumerate(COMPONENTS):
            amplitude, phase = tables[name]
            amplitude.append([row[1 + 2 * index] for row in data])
            phase.append([row[2 + 2 * index] for row in data])
    return Rao.model_validate(
        {
            "frequencies_rad_s": frequencies,
            "angles": [float(f.stem[4:]) for f in files],
            **{
                name: {"amplitude": amplitude, "phase_deg": phase}
                for name, (amplitude, phase) in tables.items()
            },
        }
    )


def load_raos(folder: Path = FOLDER) -> dict[RaoDataset, Rao]:
    """One `RaoDataset` with a new `dataset_id` per vessel RAO record that has arrays."""
    raos = {}
    for record in json.loads((folder / "raos.json").read_text()):
        arrays = folder / "raos_folder" / Path(record["blob_reference"]).name
        if record.get("type", "Vessel") != "Vessel" or not arrays.is_dir():
            print(f"Skipped    {record['rao_name']}: not a vessel RAO, or no arrays")
            continue
        dataset = RaoDataset(
            dataset_id=uuid4(),
            name=record["rao_name"],
            rao_center=position(record["rao_center"]),
            degrees=record["rao_degrees"],
            clockwise=record["config_rao"]["clockwise"],
            waves_coming_from=record["config_rao"]["waves_coming_from"],
            symmetry=record["symmetry"],
        )
        raos[dataset] = read_rao(arrays)
    return raos


def _source(folder: Path) -> dict:
    (source,) = json.loads((folder / "vessel_object.json").read_text())
    return source


def vessel_body(folder: Path = FOLDER) -> dict:
    "The vessel as a POST body: no `vessel_id`."
    source = _source(folder)
    vessel = Vessel(
        vessel_id=uuid4(),
        name=source["vessel_name"],
        vessel_type=VESSEL_TYPE,
        hull_form=HullForm.monohull,
        main_dimensions=MainDimensions(
            length_overall_m=source["length"], breadth_m=source["width"]
        ),
        external_identifiers=(
            ExternalIdentifier(
                scheme=IdentifierScheme.fourinsight, value=source["vessel_id"]
            ),
        ),
    ).model_dump(mode="json")
    del vessel["vessel_id"]
    return vessel


def revision_body(raos: Iterable[RaoDataset], folder: Path = FOLDER) -> dict:
    "The revision as a POST body: one loading condition per RAO dataset."
    source = _source(folder)
    return {
        "reference_frame": ReferenceFrame(
            origin="aft end, centreline, baseline (assumed)",
            y_positive="port",
            z_positive="up",
            ship_centre=Position(x_m=source["length"] / 2, y_m=0.0),
        ).model_dump(mode="json"),
        "loading_conditions": [
            LoadingCondition(
                name=dataset.name,
                draught_m=DRAUGHT_M,
                reference_point=dataset.rao_center,
                rao=dataset,
            ).model_dump(mode="json")
            for dataset in raos
        ],
        "actuators": [],
        "power_topology": PowerTopology(switchboards=()).model_dump(mode="json"),
        "instrumentation": instrumentation(source).model_dump(mode="json"),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--folder", type=Path, default=FOLDER)
    args = parser.parse_args()

    services = create_app().extensions["vessel_hub"]
    new = Vessel.model_validate({**vessel_body(args.folder), "vessel_id": uuid4()})
    (identifier,) = new.external_identifiers
    try:
        existing = services.reader.find_vessel(identifier)
    except VesselNotFound:
        pass
    else:
        sys.exit(
            f"A vessel with 4insight ID {identifier.value} exists already "
            f"({existing.vessel_id}). Delete it or reset with `docker compose down -v`."
        )

    raos = load_raos(args.folder)
    vessel = services.repository.add_vessel(new)
    revision = services.repository.publish_revision(
        vessel.vessel_id, revision_body(raos, args.folder)
    )

    print(f"Vessel     {vessel.name}  vessel_id={vessel.vessel_id}")
    print(f"4insight   {identifier.value}")
    print(f"Revision   {revision.number}  published_at={revision.published_at}")
    for dataset, rao in raos.items():
        services.repository.store_rao(dataset.dataset_id, rao.model_dump(mode="json"))
        print(f"RAO        {dataset.name:<16} dataset_id={dataset.dataset_id}")


if __name__ == "__main__":
    main()

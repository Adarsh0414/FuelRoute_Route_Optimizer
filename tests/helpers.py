"""Helpers for building small CSV files in tests."""

import csv
import tempfile
from pathlib import Path

HEADER = [
    "OPIS Truckstop ID", "Truckstop Name", "Address", "City", "State", "Rack ID", "Retail Price",
]  # fmt: skip


def row(opis_id="1", name="PILOT #1", address="I-40, EXIT 1", city="Amarillo", state="TX",
        rack="100", price="3.500"):  # fmt: skip
    return [opis_id, name, address, city, state, rack, price]


def write_csv(rows, header=None, directory=None) -> Path:
    directory = Path(directory or tempfile.mkdtemp())
    path = directory / "fuel.csv"
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(header if header is not None else HEADER)
        writer.writerows(rows)
    return path

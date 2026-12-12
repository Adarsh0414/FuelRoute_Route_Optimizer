"""CSV parsing, validation and station grouping for the supplied fuel-price file.

The module has two layers:

1. Pure functions (``parse_fuel_csv``, ``group_into_stations``) with no database access, so they
   are easy to test.
2. ``run_import`` which writes the result to the database inside one transaction.

The original CSV is only ever opened for reading; it is never modified.
"""

from __future__ import annotations

import csv
import hashlib
import unicodedata
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from pathlib import Path

from django.db import transaction

from .constants import (
    CANADIAN_PROVINCE_CODES,
    EXPECTED_COLUMNS,
    PRICE_QUANTUM,
    PRICE_SANITY_RANGE,
    US_STATE_CODES,
)
from .models import ImportRun, Station, StationRecord
from .price_policy import select_price, validate_policy

CHUNK = 500
MAX_INVALID_SAMPLES = 20


class CsvFormatError(Exception):
    """The file does not have the expected structure (wrong/missing columns, empty file)."""


# --- text helpers -----------------------------------------------------------------------


def clean_display(value: str) -> str:
    """Trim and collapse whitespace but keep the original casing (for display)."""
    return " ".join(value.split())


def normalize_text(value: str) -> str:
    """Casefolded, whitespace-collapsed, Unicode-normalized text used for matching only."""
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


def make_station_key(opis_id: str, rack_id: str, address: str, city: str, state: str) -> str:
    """Key for one *physical* station.

    ``OPIS Truckstop ID`` alone is not enough (the same ID appears with different names and
    prices), so the key combines ID + Rack ID + normalized address + city + state.
    """
    parts = (opis_id.strip(), rack_id.strip(), normalize_text(address), normalize_text(city))
    return "|".join((*parts, state.strip().upper()))


# --- parsing ----------------------------------------------------------------------------


@dataclass(frozen=True)
class SourceRow:
    """One accepted CSV row (valid, US, not an exact duplicate)."""

    line_number: int
    opis_id: str
    name: str
    address: str
    city: str
    state: str
    rack_id: str
    price: Decimal
    raw_price: str


@dataclass
class ParseReport:
    rows_read: int = 0
    rows_invalid: int = 0
    rows_exact_duplicates: int = 0
    rows_non_us: int = 0
    rows_kept: int = 0
    invalid_reasons: Counter = field(default_factory=Counter)
    invalid_samples: list[dict] = field(default_factory=list)
    excluded_states: Counter = field(default_factory=Counter)
    excluded_reasons: Counter = field(default_factory=Counter)
    warnings: list[str] = field(default_factory=list)


def _parse_price(raw: str) -> tuple[Decimal | None, str | None]:
    """Return (price, error_reason). Exactly one of the two is None."""
    text = raw.strip()
    if not text:
        return None, "missing_price"
    try:
        price = Decimal(text)
    except InvalidOperation:
        return None, "price_not_a_number"
    if not price.is_finite():
        return None, "price_not_finite"
    if price <= 0:
        return None, "price_not_positive"
    return price.quantize(PRICE_QUANTUM), None


def parse_fuel_csv(path: str | Path) -> tuple[list[SourceRow], ParseReport]:
    """Read, validate and filter the CSV.

    Order of checks for each data row: invalid values -> exact duplicate -> non-US.
    Every row ends in exactly one bucket, so
    ``rows_read == rows_invalid + rows_exact_duplicates + rows_non_us + rows_kept``.
    """
    path = Path(path)
    report = ParseReport()
    rows: list[SourceRow] = []
    seen: set[tuple[str, ...]] = set()
    min_ok, max_ok = PRICE_SANITY_RANGE
    odd_prices = 0

    # utf-8-sig removes a BOM if Excel added one. newline="" is what the csv module expects.
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        header = tuple(reader.fieldnames or ())
        if not header:
            raise CsvFormatError("The CSV file is empty or has no header row.")
        missing = [c for c in EXPECTED_COLUMNS if c not in header]
        unexpected = [c for c in header if c not in EXPECTED_COLUMNS]
        if missing or unexpected:
            parts = []
            if missing:
                parts.append(f"missing columns: {missing}")
            if unexpected:
                parts.append(f"unexpected columns: {unexpected}")
            raise CsvFormatError(
                "CSV header does not match the expected format; " + "; ".join(parts)
            )

        for line_number, raw in enumerate(reader, start=2):  # line 1 is the header
            report.rows_read += 1
            values = {col: (raw.get(col) or "").strip() for col in EXPECTED_COLUMNS}

            blanks = [c for c in EXPECTED_COLUMNS if not values[c]]
            if blanks:
                reason = "missing_value:" + "/".join(blanks)
                price = None
            else:
                price, reason = _parse_price(values["Retail Price"])
            if reason:
                _record_invalid(report, line_number, reason)
                continue

            fingerprint = tuple(values[c] for c in EXPECTED_COLUMNS)
            if fingerprint in seen:
                report.rows_exact_duplicates += 1
                continue
            seen.add(fingerprint)

            state = values["State"].upper()
            if state not in US_STATE_CODES:
                report.rows_non_us += 1
                report.excluded_states[state] += 1
                is_ca = state in CANADIAN_PROVINCE_CODES
                report.excluded_reasons["canadian_province" if is_ca else "not_a_us_state"] += 1
                continue

            if not (min_ok <= price <= max_ok):
                odd_prices += 1

            rows.append(
                SourceRow(
                    line_number=line_number,
                    opis_id=values["OPIS Truckstop ID"],
                    name=clean_display(values["Truckstop Name"]),
                    address=clean_display(values["Address"]),
                    city=clean_display(values["City"]),
                    state=state,
                    rack_id=values["Rack ID"],
                    price=price,
                    raw_price=values["Retail Price"],
                )
            )
            report.rows_kept += 1

    if odd_prices:
        report.warnings.append(
            f"{odd_prices} kept row(s) have a price outside {min_ok}-{max_ok} USD/gal; "
            "they were kept but should be reviewed."
        )
    if report.rows_read == 0:
        report.warnings.append("The CSV has a header but no data rows.")
    return rows, report


def _record_invalid(report: ParseReport, line_number: int, reason: str) -> None:
    report.rows_invalid += 1
    report.invalid_reasons[reason] += 1
    if len(report.invalid_samples) < MAX_INVALID_SAMPLES:
        report.invalid_samples.append({"line": line_number, "reason": reason})


# --- grouping rows into physical stations ----------------------------------------------


@dataclass
class StationData:
    station_key: str
    opis_id: str
    rack_id: str
    name: str
    address: str
    city: str
    state: str
    price_min: Decimal
    price_median: Decimal
    selected_price: Decimal
    record_count: int
    distinct_price_count: int
    rows: list[SourceRow]


def _most_common(values: list[str]) -> str:
    """Most frequent value; ties go to the longer text, then alphabetical (deterministic)."""
    counts = Counter(values)
    return sorted(counts, key=lambda v: (-counts[v], -len(v), v))[0]


def group_into_stations(rows: list[SourceRow], policy: str) -> list[StationData]:
    """Group accepted rows by physical-station key and apply the price policy."""
    validate_policy(policy)
    groups: dict[str, list[SourceRow]] = defaultdict(list)
    for row in rows:
        key = make_station_key(row.opis_id, row.rack_id, row.address, row.city, row.state)
        groups[key].append(row)

    stations = []
    for key in sorted(groups):  # sorted => deterministic output order
        members = groups[key]
        prices = [m.price for m in members]
        stations.append(
            StationData(
                station_key=key,
                opis_id=members[0].opis_id,
                rack_id=members[0].rack_id,
                name=_most_common([m.name for m in members]),
                address=_most_common([m.address for m in members]),
                city=_most_common([m.city for m in members]),
                state=members[0].state,
                price_min=select_price(prices, "min"),
                price_median=select_price(prices, "median"),
                selected_price=select_price(prices, policy),
                record_count=len(members),
                distinct_price_count=len(set(prices)),
                rows=members,
            )
        )
    return stations


# --- database import --------------------------------------------------------------------


def file_sha256(path: str | Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


@dataclass
class ImportResult:
    run: ImportRun | None  # None for a dry run
    report: ParseReport
    policy: str
    stations_total: int
    stations_created: int
    stations_updated: int
    stations_deactivated: int
    stations_with_multiple_prices: int
    source_filename: str
    source_sha256: str


def run_import(path: str | Path, policy: str, *, dry_run: bool = False) -> ImportResult:
    """Import ``path`` into the database (or only analyse it when ``dry_run``).

    Safe to run repeatedly: stations are upserted by ``station_key``, source records are
    rebuilt, and geocoding fields already stored on a station are left untouched.
    """
    validate_policy(policy)
    path = Path(path)
    if not path.is_file():
        raise CsvFormatError(f"CSV file not found: {path.name}")

    rows, report = parse_fuel_csv(path)
    stations = group_into_stations(rows, policy)
    multi_price = sum(1 for s in stations if s.distinct_price_count > 1)
    sha = file_sha256(path)

    result = ImportResult(
        run=None,
        report=report,
        policy=policy,
        stations_total=len(stations),
        stations_created=0,
        stations_updated=0,
        stations_deactivated=0,
        stations_with_multiple_prices=multi_price,
        source_filename=path.name,  # file name only, never the full local path
        source_sha256=sha,
    )
    if dry_run:
        return result

    new_keys = {s.station_key for s in stations}
    with transaction.atomic():
        existing_active = set(
            Station.objects.filter(is_active=True).values_list("station_key", flat=True)
        )
        existing_all = set(Station.objects.values_list("station_key", flat=True))
        result.stations_created = len(new_keys - existing_all)
        result.stations_updated = len(new_keys & existing_all)
        result.stations_deactivated = len(existing_active - new_keys)

        run = ImportRun.objects.create(
            source_filename=path.name,
            source_sha256=sha,
            price_policy=policy,
            rows_read=report.rows_read,
            rows_invalid=report.rows_invalid,
            rows_exact_duplicates=report.rows_exact_duplicates,
            rows_non_us=report.rows_non_us,
            rows_kept=report.rows_kept,
            stations_total=len(stations),
            stations_created=result.stations_created,
            stations_updated=result.stations_updated,
            stations_deactivated=result.stations_deactivated,
            stations_with_multiple_prices=multi_price,
            report={
                "invalid_reasons": dict(report.invalid_reasons),
                "invalid_samples": report.invalid_samples,
                "excluded_reasons": dict(report.excluded_reasons),
                "excluded_states": dict(sorted(report.excluded_states.items())),
            },
            warnings=report.warnings,
        )

        # Step 1: mark everything inactive; the upsert re-activates stations still in the file.
        Station.objects.filter(is_active=True).update(is_active=False)

        # Step 2: upsert stations. Geocoding fields are NOT in update_fields, so they survive.
        update_fields = [
            "opis_id", "rack_id", "name", "address", "city", "state",
            "price_min", "price_median", "selected_price", "price_policy",
            "record_count", "distinct_price_count", "is_active", "last_import",
        ]  # fmt: skip
        objs = [
            Station(
                station_key=s.station_key, opis_id=s.opis_id, rack_id=s.rack_id, name=s.name,
                address=s.address, city=s.city, state=s.state, price_min=s.price_min,
                price_median=s.price_median, selected_price=s.selected_price,
                price_policy=policy, record_count=s.record_count,
                distinct_price_count=s.distinct_price_count, is_active=True, last_import=run,
            )
            for s in stations
        ]  # fmt: skip
        for start in range(0, len(objs), CHUNK):
            Station.objects.bulk_create(
                objs[start : start + CHUNK],
                update_conflicts=True,
                unique_fields=["station_key"],
                update_fields=update_fields,
            )

        # Step 3: rebuild provenance records (derived data, always matches the latest import).
        StationRecord.objects.all().delete()
        ids = dict(Station.objects.values_list("station_key", "id"))
        records = [
            StationRecord(
                station_id=ids[s.station_key], import_run=run, source_line=r.line_number,
                name=r.name, address=r.address, city=r.city, state=r.state, price=r.price,
                raw_price=r.raw_price,
            )
            for s in stations
            for r in s.rows
        ]  # fmt: skip
        for start in range(0, len(records), CHUNK):
            StationRecord.objects.bulk_create(records[start : start + CHUNK])

    result.run = run
    return result

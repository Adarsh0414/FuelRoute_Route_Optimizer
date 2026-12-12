import hashlib
import json
from io import StringIO
from pathlib import Path

from django.core.management import CommandError, call_command
from django.test import TestCase

from fuel.constants import DATA_SOURCE_LABEL
from fuel.models import ImportRun, Station, StationRecord

from .helpers import HEADER, row, write_csv

REAL_CSV = Path(__file__).resolve().parent.parent / "data" / "fuel-prices-for-be-assessment.csv"


def run_command(path, *args):
    out = StringIO()
    call_command("import_fuel_prices", str(path), *args, stdout=out)
    return out.getvalue()


class ImportCommandTests(TestCase):
    def test_import_creates_stations_and_records(self):
        path = write_csv(
            [row(price="3.9"), row(name="B", price="3.5"), row(opis_id="2", address="Other")]
        )
        run_command(path)
        self.assertEqual(Station.objects.count(), 2)
        self.assertEqual(StationRecord.objects.count(), 3)
        station = Station.objects.get(opis_id="1")
        self.assertEqual(str(station.selected_price), "3.50000000")
        self.assertEqual(station.geocode_status, Station.GeocodeStatus.PENDING)
        self.assertIsNone(station.latitude)

    def test_import_report_is_saved(self):
        run_command(write_csv([row(), row(), row(state="ON")]))
        run = ImportRun.objects.get()
        self.assertEqual(
            (run.rows_read, run.rows_exact_duplicates, run.rows_non_us, run.rows_kept), (3, 1, 1, 1)
        )
        self.assertEqual(run.source_filename, "fuel.csv")  # file name only, not a local path

    def test_running_twice_is_idempotent(self):
        path = write_csv([row(), row(opis_id="2", address="Other", price="3.1")])
        run_command(path)
        before = list(Station.objects.values_list("station_key", "selected_price"))
        run_command(path)
        after = list(Station.objects.values_list("station_key", "selected_price"))
        self.assertEqual(before, after)
        self.assertEqual(StationRecord.objects.count(), 2)
        self.assertEqual(ImportRun.objects.count(), 2)  # each run is logged

    def test_reimport_preserves_geocoding(self):
        path = write_csv([row()])
        run_command(path)
        Station.objects.update(
            latitude=35.2, longitude=-101.8, geocode_status="manual", geocode_provider="me"
        )
        run_command(path)
        station = Station.objects.get()
        self.assertEqual(
            (station.latitude, station.longitude, station.geocode_status), (35.2, -101.8, "manual")
        )

    def test_station_missing_from_new_file_is_deactivated_not_deleted(self):
        run_command(write_csv([row(), row(opis_id="2", address="Other")]))
        run_command(write_csv([row()]))
        self.assertEqual(Station.objects.count(), 2)
        self.assertEqual(Station.objects.filter(is_active=True).count(), 1)

    def test_policy_can_be_switched_by_reimport(self):
        path = write_csv([row(price="3.0"), row(name="B", price="4.0")])
        run_command(path, "--policy", "min")
        self.assertEqual(str(Station.objects.get().selected_price), "3.00000000")
        run_command(path, "--policy", "median")
        station = Station.objects.get()
        self.assertEqual(str(station.selected_price), "3.50000000")
        self.assertEqual(station.price_policy, "median")
        self.assertEqual(str(station.price_min), "3.00000000")  # source info is never lost

    def test_dry_run_writes_nothing(self):
        out = run_command(write_csv([row()]), "--dry-run")
        self.assertIn("DRY RUN", out)
        self.assertEqual(Station.objects.count(), 0)
        self.assertEqual(ImportRun.objects.count(), 0)

    def test_bad_header_fails_cleanly_and_writes_nothing(self):
        path = write_csv([["1"]], header=HEADER[:-1])
        with self.assertRaises(CommandError):
            run_command(path)
        self.assertEqual(Station.objects.count(), 0)

    def test_missing_file_fails_cleanly(self):
        with self.assertRaises(CommandError):
            run_command("does-not-exist.csv")

    def test_source_file_is_never_modified(self):
        path = write_csv([row(), row(state="ON")])
        before = hashlib.sha256(path.read_bytes()).hexdigest()
        run_command(path)
        self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), before)

    def test_json_output(self):
        out = run_command(write_csv([row()]), "--json")
        data = json.loads(out)
        self.assertEqual(data["rows_kept"], 1)

    def test_no_false_live_price_claim(self):
        out = run_command(write_csv([row()]))
        self.assertIn("timestamp not provided", DATA_SOURCE_LABEL)
        for text in (DATA_SOURCE_LABEL, out):
            self.assertNotIn("real-time", text.lower())
            self.assertNotIn("live price", text.lower())


class RealFileTests(TestCase):
    """Runs on the supplied CSV when present. Numbers were verified against the actual file."""

    def test_supplied_csv_summary(self):
        if not REAL_CSV.exists():
            self.skipTest("supplied CSV not present")
        run_command(REAL_CSV)
        run = ImportRun.objects.get()
        self.assertEqual(run.rows_read, 8151)
        self.assertEqual(run.rows_invalid, 0)
        self.assertEqual(run.rows_exact_duplicates, 26)
        self.assertEqual(run.rows_non_us, 620)
        self.assertEqual(run.rows_kept, 7505)
        self.assertEqual(run.stations_total, 6626)
        self.assertEqual(
            Station.objects.exclude(state__in=["US"]).filter(state__in=["ON", "BC", "AB"]).count(),
            0,
        )
        self.assertEqual(StationRecord.objects.count(), 7505)

"""``python manage.py import_fuel_prices path/to/fuel-prices-for-be-assessment.csv``"""

import json

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from fuel.constants import DATA_SOURCE_LABEL, PRICE_POLICIES
from fuel.importer import CsvFormatError, run_import
from fuel.price_policy import POLICY_DESCRIPTIONS


class Command(BaseCommand):
    help = (
        "Import the supplied fuel-price CSV: validate, drop non-US rows and exact "
        "duplicates, and group rows by physical station."
    )

    def add_arguments(self, parser):
        parser.add_argument("csv_path", help="Path to fuel-prices-for-be-assessment.csv")
        parser.add_argument(
            "--policy", choices=PRICE_POLICIES, default=None,
            help="How to pick one price per station (default: FUEL_PRICE_POLICY setting, 'min').",
        )  # fmt: skip
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Analyse the file and print the summary; write nothing.",
        )
        parser.add_argument("--json", action="store_true", help="Print the summary as JSON.")

    def handle(self, *args, **options):
        policy = options["policy"] or settings.FUEL_PRICE_POLICY
        if policy not in PRICE_POLICIES:
            raise CommandError(
                f"Invalid FUEL_PRICE_POLICY {policy!r}; use one of {PRICE_POLICIES}."
            )
        try:
            result = run_import(options["csv_path"], policy, dry_run=options["dry_run"])
        except CsvFormatError as exc:
            raise CommandError(str(exc)) from exc

        r = result.report
        summary = {
            "source_file": result.source_filename,
            "source_sha256": result.source_sha256,
            "dry_run": options["dry_run"],
            "price_policy": policy,
            "rows_read": r.rows_read,
            "rows_invalid": r.rows_invalid,
            "rows_exact_duplicates": r.rows_exact_duplicates,
            "rows_non_us_excluded": r.rows_non_us,
            "rows_kept": r.rows_kept,
            "stations_total": result.stations_total,
            "stations_created": result.stations_created,
            "stations_updated": result.stations_updated,
            "stations_deactivated": result.stations_deactivated,
            "stations_with_multiple_listed_prices": result.stations_with_multiple_prices,
            "excluded_reasons": dict(r.excluded_reasons),
            "excluded_states": dict(sorted(r.excluded_states.items())),
            "invalid_reasons": dict(r.invalid_reasons),
            "warnings": r.warnings,
        }
        if options["json"]:
            self.stdout.write(json.dumps(summary, indent=2))
            return

        w = self.stdout.write
        mode = " (DRY RUN - nothing written)" if options["dry_run"] else ""
        s = summary
        w(self.style.MIGRATE_HEADING("Fuel price import" + mode))
        w(f"Source file          : {s['source_file']} (sha256 {s['source_sha256'][:12]}...)")
        w(f"Data label           : {DATA_SOURCE_LABEL}")
        w(f"Price policy         : {policy} - {POLICY_DESCRIPTIONS[policy]}")
        w(f"Rows read            : {s['rows_read']}")
        w(f"  invalid (rejected) : {s['rows_invalid']} {s['invalid_reasons'] or ''}")
        w(f"  exact duplicates   : {s['rows_exact_duplicates']}")
        w(f"  non-US excluded    : {s['rows_non_us_excluded']} {s['excluded_states'] or ''}")
        w(f"  kept               : {s['rows_kept']}")
        w(f"Physical stations    : {s['stations_total']}")
        w(f"  with >1 listed price: {s['stations_with_multiple_listed_prices']}")
        counts = (s["stations_created"], s["stations_updated"], s["stations_deactivated"])
        w("  created / updated / deactivated: " + " / ".join(str(c) for c in counts))
        for warning in r.warnings:
            w(self.style.WARNING(f"WARNING: {warning}"))
        w(self.style.SUCCESS("Done. Next: run geocode_fuel_stations after configuring GEOAPIFY_API_KEY."))

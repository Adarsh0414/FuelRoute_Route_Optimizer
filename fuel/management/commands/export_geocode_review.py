"""Export uncertain or missing geocodes for manual QA without exposing user journey data."""
import csv
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from fuel.models import Station


class Command(BaseCommand):
    help = "Export stations needing coordinate review to a CSV file."

    def add_arguments(self, parser):
        parser.add_argument("output", help="Output CSV path")

    def handle(self, *args, **options):
        output_path = Path(options["output"])
        try:
            output_path.parent.mkdir(parents=True, exist_ok=True)
            with output_path.open("w", newline="", encoding="utf-8") as handle:
                writer = csv.writer(handle)
                writer.writerow(["station_id", "name", "address", "city", "state", "latitude",
                                 "longitude", "geocode_status", "review_reason"])
                for station in Station.objects.filter(is_active=True).exclude(
                        geocode_status=Station.GeocodeStatus.MANUAL).exclude(
                        geocode_status=Station.GeocodeStatus.ACCEPTED).iterator():
                    writer.writerow([station.id, station.name, station.address, station.city,
                                     station.state,
                                     station.latitude if station.latitude is not None else "",
                                     station.longitude if station.longitude is not None else "",
                                     station.geocode_status, station.geocode_review_reason])
        except OSError as exc:
            raise CommandError("Could not write the requested review CSV.") from exc
        self.stdout.write(self.style.SUCCESS(f"Exported review rows to {options['output']}"))

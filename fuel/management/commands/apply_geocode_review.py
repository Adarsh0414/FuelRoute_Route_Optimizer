"""Apply manually checked coordinates from an export_geocode_review CSV."""
import csv

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from fuel.constants import US_STATE_CODES
from fuel.models import Station


class Command(BaseCommand):
    help = "Apply manually verified latitude/longitude values from a review CSV."

    def add_arguments(self, parser):
        parser.add_argument("csv_path")

    def handle(self, *args, **options):
        try:
            with open(options["csv_path"], newline="", encoding="utf-8-sig") as handle:
                reader = csv.DictReader(handle)
                required = {"station_id", "state", "latitude", "longitude"}
                if not required.issubset(set(reader.fieldnames or [])):
                    raise CommandError(
                        "CSV must include station_id, state, latitude and longitude columns."
                    )
                updates = []
                seen_ids = set()
                for row in reader:
                    if not row.get("latitude") or not row.get("longitude"):
                        continue
                    try:
                        station_id = int(row["station_id"])
                        lat, lon = float(row["latitude"]), float(row["longitude"])
                    except (TypeError, ValueError) as exc:
                        raise CommandError("A review row contains invalid ID or coordinates.") from exc
                    if station_id in seen_ids:
                        raise CommandError("The review CSV contains a duplicate station_id.")
                    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
                        raise CommandError("A review coordinate is outside latitude/longitude bounds.")
                    state = (row.get("state") or "").strip().upper()
                    if state not in US_STATE_CODES:
                        raise CommandError("A review row must contain a valid two-letter US state.")
                    seen_ids.add(station_id)
                    updates.append((station_id, state, lat, lon))
        except OSError as exc:
            raise CommandError("Could not read the requested review CSV.") from exc
        applied = 0
        with transaction.atomic():
            for station_id, expected_state, lat, lon in updates:
                try:
                    station = Station.objects.get(id=station_id, is_active=True)
                except Station.DoesNotExist as exc:
                    raise CommandError(
                        f"Station {station_id} does not exist or is inactive; nothing was applied."
                    ) from exc
                if station.state != expected_state:
                    raise CommandError(
                        f"Station {station_id} is in {station.state}, but the review row says "
                        f"{expected_state}; nothing was applied."
                    )
                station.latitude = lat
                station.longitude = lon
                station.geocode_status = Station.GeocodeStatus.MANUAL
                station.geocode_confidence = 1.0
                station.geocode_provider = "manual"
                station.geocode_review_reason = "Manually verified"
                station.save(update_fields=[
                    "latitude", "longitude", "geocode_status", "geocode_confidence",
                    "geocode_provider", "geocode_review_reason",
                ])
                applied += 1
        self.stdout.write(self.style.SUCCESS(f"Applied {applied} manually verified coordinates."))

"""Offline, resumable Geoapify batch geocoding for the imported station dataset."""
from __future__ import annotations

import json
import time
from collections import defaultdict
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from fuel.geocoding import address_key, batch_result_items, validate_geocode_result
from fuel.models import GeocodeBatch, Station

BASE_URL = "https://api.geoapify.com/v1/batch/geocode/search"


def _geoapify_request(url: str, method: str = "GET", payload=None, timeout: int = 30):
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    headers = {"Accept": "application/json"}
    if data is not None:
        headers["Content-Type"] = "application/json"
    request = Request(url, data=data, headers=headers, method=method)
    try:
        with urlopen(request, timeout=timeout) as response:
            return json.loads(response.read(16 * 1024 * 1024).decode("utf-8")), response.status
    except HTTPError as exc:
        raise CommandError(f"Geoapify returned HTTP {exc.code}. Check the key and account quota.") from exc
    except (OSError, TimeoutError, json.JSONDecodeError) as exc:
        raise CommandError("Could not reach Geoapify or parse its response. Try again later.") from exc


class Command(BaseCommand):
    help = "Geocode imported fuel stations offline using resumable Geoapify batch jobs."

    def add_arguments(self, parser):
        parser.add_argument("--batch-size", type=int, default=1000)
        parser.add_argument("--limit", type=int, default=0, help="Maximum unique addresses in this run")
        parser.add_argument("--poll-interval", type=int, default=60)
        parser.add_argument("--max-polls", type=int, default=1,
                            help="Poll cycles in this run; run again to resume (default 1)")
        parser.add_argument("--retry-review", action="store_true",
                            help="Include review records along with pending records")
        parser.add_argument("--review-only", action="store_true",
                            help="Geocode only records marked for manual review (not pending records)")
        parser.add_argument("--force", action="store_true",
                            help="Re-geocode accepted records too (does not change manual records)")
        parser.add_argument("--poll-only", action="store_true",
                            help="Only poll already-submitted Geoapify jobs; do not create or submit new jobs")

    def handle(self, *args, **options):
        if not settings.GEOAPIFY_API_KEY:
            raise CommandError("GEOAPIFY_API_KEY is missing. Add it to your local .env file.")
        batch_size = options["batch_size"]
        if not 1 <= batch_size <= 1000:
            raise CommandError("--batch-size must be between 1 and 1000.")

        if options["review_only"] and options["force"]:
            raise CommandError("Use --review-only or --force, not both.")

        stations = list(Station.objects.filter(is_active=True).order_by("id"))
        groups = defaultdict(list)
        query_by_key = {}
        for station in stations:
            # Include the station name in the lookup identity and query. The previous
            # address-only query often resolved highway/intersection text to a broad
            # city/street result rather than the named truck stop.
            named_address = f"{station.name} {station.address}"
            key = address_key(named_address, station.city, station.state)
            groups[key].append(station.id)
            query_by_key.setdefault(
                key,
                f"{station.name}, {station.address}, {station.city}, {station.state}, USA",
            )

        if options["review_only"]:
            statuses = [Station.GeocodeStatus.REVIEW]
        else:
            statuses = [Station.GeocodeStatus.PENDING]
            if options["retry_review"]:
                statuses.append(Station.GeocodeStatus.REVIEW)
            if options["force"]:
                statuses.append(Station.GeocodeStatus.REVIEW)
                statuses.append(Station.GeocodeStatus.ACCEPTED)
        pending_keys = [key for key, ids in groups.items()
                        if Station.objects.filter(id__in=ids, geocode_status__in=statuses).exists()]
        # Do not create duplicate jobs while a previous batch is still pending.
        queued_keys = set()
        active_batches = GeocodeBatch.objects.filter(
            status__in=[GeocodeBatch.Status.QUEUED, GeocodeBatch.Status.SUBMITTED]
        )
        for batch in active_batches:
            queued_keys.update(batch.address_keys)
        state_by_id = {station.id: station.state for station in stations}
        pending_keys = [key for key in pending_keys if key not in queued_keys]
        limit = options["limit"]
        if limit:
            pending_keys = pending_keys[:limit]

        created = 0
        if not options["poll_only"]:
            for start in range(0, len(pending_keys), batch_size):
                keys = pending_keys[start:start + batch_size]
                GeocodeBatch.objects.create(address_keys=keys,
                                            queries=[query_by_key[key] for key in keys])
                created += 1

        if options["poll_only"]:
            self.stdout.write("Poll-only mode: no new Geoapify jobs will be created or submitted.")
        self.stdout.write(f"Unique addresses needing geocoding: {len(pending_keys)}; new batches: {created}.")
        batches = list(GeocodeBatch.objects.exclude(status=GeocodeBatch.Status.COMPLETE)
                       .exclude(status=GeocodeBatch.Status.FAILED))
        for batch in batches:
            if batch.status == GeocodeBatch.Status.QUEUED:
                if options["poll_only"]:
                    self.stdout.write(f"Batch {batch.pk} is queued locally; not submitted in poll-only mode.")
                    continue
                params = urlencode({"apiKey": settings.GEOAPIFY_API_KEY, "lang": "en",
                                    "filter": "countrycode:us"})
                data, _status = _geoapify_request(f"{BASE_URL}?{params}", method="POST",
                                                  payload=batch.queries)
                job_id = str(data.get("id", "")) if isinstance(data, dict) else ""
                if _status != 202 or not job_id:
                    batch.status = GeocodeBatch.Status.FAILED
                    batch.last_error = "Geoapify did not return a job ID"
                    batch.save(update_fields=["status", "last_error"])
                    continue
                batch.provider_job_id = job_id
                batch.status = GeocodeBatch.Status.SUBMITTED
                batch.save(update_fields=["provider_job_id", "status"])
                self.stdout.write(f"Submitted batch {batch.pk} ({len(batch.queries)} addresses).")

        for poll in range(options["max_polls"]):
            unfinished = list(GeocodeBatch.objects.filter(status=GeocodeBatch.Status.SUBMITTED))
            if not unfinished:
                break
            for batch in unfinished:
                params = urlencode({"id": batch.provider_job_id, "apiKey": settings.GEOAPIFY_API_KEY,
                                    "format": "json"})
                data, status = _geoapify_request(f"{BASE_URL}?{params}")
                if status == 202 or (isinstance(data, dict) and data.get("status") in {"pending", "running"}):
                    self.stdout.write(f"Batch {batch.pk} is still processing.")
                    continue
                results = batch_result_items(data)
                if status != 200 or len(results) != len(batch.address_keys):
                    batch.status = GeocodeBatch.Status.FAILED
                    batch.last_error = "Result count did not match submitted address count"
                    batch.save(update_fields=["status", "last_error"])
                    self.stderr.write(self.style.WARNING(f"Batch {batch.pk}: incomplete result count."))
                    continue
                for key, result in zip(batch.address_keys, results):
                    station_ids = groups.get(key, [])
                    if not station_ids:
                        continue
                    # Update only records intentionally selected for this run. This
                    # avoids overwriting accepted/manual records that happen to share
                    # an address grouping with a review/pending record.
                    target_ids = Station.objects.filter(
                        id__in=station_ids, geocode_status__in=statuses
                    ).values_list("id", flat=True)
                    target_ids = list(target_ids)
                    if not target_ids:
                        continue
                    expected_state = state_by_id.get(target_ids[0], "")
                    lat, lon, state, confidence, reason = validate_geocode_result(result, expected_state)
                    Station.objects.filter(id__in=target_ids).update(
                        latitude=lat, longitude=lon, geocode_status=state,
                        geocode_confidence=confidence, geocode_provider="geoapify",
                        geocode_review_reason=reason,
                    )
                batch.status = GeocodeBatch.Status.COMPLETE
                batch.completed_at = timezone.now()
                batch.last_error = ""
                batch.save(update_fields=["status", "completed_at", "last_error"])
                self.stdout.write(self.style.SUCCESS(f"Completed batch {batch.pk}."))
            if poll + 1 < options["max_polls"] and GeocodeBatch.objects.filter(
                    status=GeocodeBatch.Status.SUBMITTED).exists():
                time.sleep(max(10, options["poll_interval"]))

        self.stdout.write(self.style.SUCCESS(
            f"Geocoding checkpoint saved. Accepted: {Station.objects.filter(geocode_status='accepted').count()}, "
            f"review: {Station.objects.filter(geocode_status='review').count()}, "
            f"pending: {Station.objects.filter(geocode_status='pending').count()}."
        ))

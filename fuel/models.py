"""Database models for imported fuel-station data.

* ``ImportRun``     - one execution of the CSV importer (a report of what happened).
* ``Station``       - one *physical* station with one selected price (after the price policy).
* ``StationRecord`` - every accepted source CSV row, kept for provenance.

Latitude/longitude and geocode metadata are populated by the offline geocoding command.
"""

from django.db import models


class ImportRun(models.Model):
    started_at = models.DateTimeField(auto_now_add=True)
    source_filename = models.CharField(max_length=255)
    source_sha256 = models.CharField(max_length=64)
    price_policy = models.CharField(max_length=16)

    rows_read = models.PositiveIntegerField()
    rows_invalid = models.PositiveIntegerField()
    rows_exact_duplicates = models.PositiveIntegerField()
    rows_non_us = models.PositiveIntegerField()
    rows_kept = models.PositiveIntegerField()

    stations_total = models.PositiveIntegerField()
    stations_created = models.PositiveIntegerField()
    stations_updated = models.PositiveIntegerField()
    stations_deactivated = models.PositiveIntegerField()
    stations_with_multiple_prices = models.PositiveIntegerField()

    report = models.JSONField(default=dict)
    warnings = models.JSONField(default=list)

    class Meta:
        ordering = ["-started_at", "-id"]

    def __str__(self) -> str:
        return f"Import {self.pk} of {self.source_filename} ({self.started_at:%Y-%m-%d %H:%M})"


class Station(models.Model):
    class GeocodeStatus(models.TextChoices):
        PENDING = "pending", "Pending"
        ACCEPTED = "accepted", "Accepted"
        REVIEW = "review", "Needs review"
        MANUAL = "manual", "Manually verified"

    station_key = models.CharField(max_length=300, unique=True)
    opis_id = models.CharField(max_length=32, db_index=True)
    rack_id = models.CharField(max_length=32)
    name = models.CharField(max_length=255)
    address = models.CharField(max_length=255)
    city = models.CharField(max_length=128)
    state = models.CharField(max_length=2, db_index=True)

    # Prices are Decimal (8 places keeps source values exactly). Never use float for money.
    price_min = models.DecimalField(max_digits=10, decimal_places=8)
    price_median = models.DecimalField(max_digits=10, decimal_places=8)
    selected_price = models.DecimalField(max_digits=10, decimal_places=8)
    price_policy = models.CharField(max_length=16)
    record_count = models.PositiveIntegerField(default=1)
    distinct_price_count = models.PositiveIntegerField(default=1)

    # Filled by the offline geocoding command. Preserved across re-imports.
    latitude = models.FloatField(null=True, blank=True)
    longitude = models.FloatField(null=True, blank=True)
    geocode_status = models.CharField(
        max_length=16, choices=GeocodeStatus.choices, default=GeocodeStatus.PENDING, db_index=True
    )
    geocode_confidence = models.FloatField(null=True, blank=True)
    geocode_provider = models.CharField(max_length=32, blank=True)
    geocode_review_reason = models.CharField(max_length=255, blank=True)

    is_active = models.BooleanField(default=True, db_index=True)
    last_import = models.ForeignKey(
        ImportRun, null=True, on_delete=models.SET_NULL, related_name="stations"
    )

    class Meta:
        ordering = ["state", "city", "name", "id"]
        indexes = [models.Index(fields=["latitude", "longitude"])]

    def __str__(self) -> str:
        return f"{self.name} ({self.city}, {self.state})"


class StationRecord(models.Model):
    """One accepted source row (after validation, US filter and exact-duplicate removal)."""

    station = models.ForeignKey(Station, on_delete=models.CASCADE, related_name="records")
    import_run = models.ForeignKey(ImportRun, on_delete=models.CASCADE, related_name="records")
    source_line = models.PositiveIntegerField(help_text="Line number in the source CSV")
    name = models.CharField(max_length=255)
    address = models.CharField(max_length=255)
    city = models.CharField(max_length=128)
    state = models.CharField(max_length=2)
    price = models.DecimalField(max_digits=10, decimal_places=8)
    raw_price = models.CharField(max_length=32)

    class Meta:
        ordering = ["source_line"]


class GeocodeBatch(models.Model):
    """Resumable Geoapify batch job checkpoint; contains address strings only locally."""

    class Status(models.TextChoices):
        QUEUED = "queued", "Queued"
        SUBMITTED = "submitted", "Submitted"
        COMPLETE = "complete", "Complete"
        FAILED = "failed", "Failed"

    provider_job_id = models.CharField(max_length=128, blank=True, db_index=True)
    address_keys = models.JSONField(default=list)
    queries = models.JSONField(default=list)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.QUEUED,
                              db_index=True)
    last_error = models.CharField(max_length=255, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["created_at", "id"]

    def __str__(self) -> str:
        return f"Geocode batch {self.pk} ({self.status})"

from django.contrib import admin

from .models import GeocodeBatch, ImportRun, Station


@admin.register(ImportRun)
class ImportRunAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "source_filename",
        "price_policy",
        "rows_read",
        "stations_total",
        "started_at",
    )
    readonly_fields = [f.name for f in ImportRun._meta.fields]


@admin.register(Station)
class StationAdmin(admin.ModelAdmin):
    list_display = ("name", "city", "state", "selected_price", "geocode_status", "is_active")
    list_filter = ("state", "geocode_status", "is_active")
    search_fields = ("name", "city", "address", "opis_id")


@admin.register(GeocodeBatch)
class GeocodeBatchAdmin(admin.ModelAdmin):
    list_display = ("id", "provider_job_id", "status", "created_at", "completed_at")
    list_filter = ("status",)
    readonly_fields = [f.name for f in GeocodeBatch._meta.fields]

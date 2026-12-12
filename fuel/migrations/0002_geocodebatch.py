from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("fuel", "0001_initial")]
    operations = [
        migrations.CreateModel(
            name="GeocodeBatch",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("provider_job_id", models.CharField(blank=True, db_index=True, max_length=128)),
                ("address_keys", models.JSONField(default=list)),
                ("queries", models.JSONField(default=list)),
                ("status", models.CharField(choices=[("queued", "Queued"), ("submitted", "Submitted"), ("complete", "Complete"), ("failed", "Failed")], db_index=True, default="queued", max_length=16)),
                ("last_error", models.CharField(blank=True, max_length=255)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("completed_at", models.DateTimeField(blank=True, null=True)),
            ],
            options={"ordering": ["created_at", "id"]},
        ),
    ]

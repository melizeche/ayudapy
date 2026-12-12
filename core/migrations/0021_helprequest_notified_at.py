from django.db import migrations, models
from django.utils import timezone


def mark_existing_as_notified(apps, schema_editor):
    # So the first Telegram digest does not announce every request ever made
    HelpRequest = apps.get_model("core", "HelpRequest")
    HelpRequest.objects.filter(notified_at__isnull=True).update(notified_at=timezone.now())


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0020_emergency_initial_data"),
    ]

    operations = [
        migrations.AddField(
            model_name="helprequest",
            name="notified_at",
            field=models.DateTimeField(blank=True, db_index=True, editable=False, null=True),
        ),
        migrations.AddField(
            model_name="historicalhelprequest",
            name="notified_at",
            field=models.DateTimeField(blank=True, db_index=True, editable=False, null=True),
        ),
        migrations.RunPython(mark_existing_as_notified, migrations.RunPython.noop),
    ]

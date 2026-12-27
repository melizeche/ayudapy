from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("core", "0021_helprequest_notified_at")]

    # Leave existing addresses alone. A migration must not send locations to Nominatim.
    operations = [
        migrations.AddField(
            model_name=model,
            name=name,
            field=field(max_length=128, blank=True, default="", editable=False),
        )
        for model in ("helprequest", "historicalhelprequest")
        for name, field in (("department", models.CharField), ("department_code", models.SlugField))
    ]

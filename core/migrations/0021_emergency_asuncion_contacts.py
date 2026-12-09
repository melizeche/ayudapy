"""Add WhatsApp-only numbers and more Asunción numbers to the Asunción storm."""
from django.db import migrations, models

ASUNCION_STORM_SLUG = "temporal-asuncion"
MUNICIPALITY = "Municipalidad de Asunción"
SERVICES = "Servicios básicos"
# (group, name, number, whatsapp only)
CONTACTS = [
    (MUNICIPALITY, "Policía Municipal de Tránsito (PMT): tránsito y grúas, gratis desde Tigo", "*916", False),
    (MUNICIPALITY, "Grúa de la PMT en caso de lluvia", "0981 274 883", True),
    (SERVICES, "ESSAP: falta de agua y caños rotos", "(021) 162", False),
]


def load(apps, schema_editor):
    Emergency = apps.get_model("core", "Emergency")
    EmergencyContact = apps.get_model("core", "EmergencyContact")
    storm = Emergency.objects.filter(slug=ASUNCION_STORM_SLUG).first()
    if storm is None:
        return
    # After the two municipality numbers loaded with the storm.
    for order, (group, name, number, whatsapp) in enumerate(CONTACTS, start=2):
        EmergencyContact.objects.get_or_create(
            emergency=storm, number=number,
            defaults={"group": group, "name": name, "whatsapp": whatsapp, "order": order},
        )


def unload(apps, schema_editor):
    EmergencyContact = apps.get_model("core", "EmergencyContact")
    EmergencyContact.objects.filter(
        emergency__slug=ASUNCION_STORM_SLUG, number__in=[number for _, _, number, _ in CONTACTS]
    ).delete()


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0020_emergency_initial_data"),
    ]

    operations = [
        migrations.AddField(
            model_name="emergencycontact",
            name="whatsapp",
            field=models.BooleanField(
                default=False,
                help_text="Marcalo si el número atiende solo por WhatsApp: el enlace abre un chat en vez de llamar",
                verbose_name="Solo WhatsApp",
            ),
        ),
        migrations.RunPython(load, unload),
    ]

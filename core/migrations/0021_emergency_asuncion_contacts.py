"""Add WhatsApp-only numbers, and complete the numbers of the Asunción storm.

The Municipalidad de Asunción published its lines for the storm (flyer
"Líneas para reportes de árboles caídos"): two WhatsApp lines and two lines
for calls. They replace the 0992 495 633 line loaded by 0020, which came from
an older press note and is not on the flyer. The PMT and ESSAP numbers come
from press notes.
"""
from django.db import migrations, models

ASUNCION_STORM_SLUG = "temporal-asuncion"
MUNICIPALITY = "Municipalidad de Asunción"
SERVICES = "Servicios básicos"
REMOVED = ("0992 495 633", "Emergencias y pedidos de asistencia")
# (group, name, number, whatsapp only), in the order they are shown
CONTACTS = [
    (MUNICIPALITY, "Exclusivo para reportar árboles caídos", "0985 853 144", True),
    (MUNICIPALITY, "Atención al Ciudadano", "021 627 3512", True),
    (MUNICIPALITY, "Llamadas", "021 627 3211", False),
    (MUNICIPALITY, "Llamadas", "021 627 3510", False),
    (MUNICIPALITY, "Policía Municipal de Tránsito (PMT): tránsito y grúas, gratis desde Tigo", "*916", False),
    (MUNICIPALITY, "Grúa de la PMT en caso de lluvia", "0981 274 883", True),
    (SERVICES, "ESSAP: falta de agua y caños rotos", "(021) 162", False),
]
# What 0020 loaded for 0985 853 144, to put it back when unapplied.
TREES_BEFORE = {"name": "Árboles caídos (Aseo Urbano)", "whatsapp": False, "order": 1}


def load(apps, schema_editor):
    Emergency = apps.get_model("core", "Emergency")
    EmergencyContact = apps.get_model("core", "EmergencyContact")
    storm = Emergency.objects.filter(slug=ASUNCION_STORM_SLUG).first()
    if storm is None:
        return

    storm.contacts.filter(number=REMOVED[0]).delete()
    for order, (group, name, number, whatsapp) in enumerate(CONTACTS):
        EmergencyContact.objects.update_or_create(
            emergency=storm, number=number,
            defaults={"group": group, "name": name, "whatsapp": whatsapp, "order": order},
        )


def unload(apps, schema_editor):
    Emergency = apps.get_model("core", "Emergency")
    EmergencyContact = apps.get_model("core", "EmergencyContact")
    storm = Emergency.objects.filter(slug=ASUNCION_STORM_SLUG).first()
    if storm is None:
        return

    storm.contacts.filter(number__in=[c[2] for c in CONTACTS if c[2] != "0985 853 144"]).delete()
    storm.contacts.filter(number="0985 853 144").update(**TREES_BEFORE)
    EmergencyContact.objects.get_or_create(
        emergency=storm, number=REMOVED[0],
        defaults={"group": MUNICIPALITY, "name": REMOVED[1], "order": 0},
    )
    # Run the foreign key checks of these rows now: PostgreSQL refuses to drop
    # the whatsapp column next, in the same transaction, while they are pending.
    if schema_editor.connection.vendor == "postgresql":
        schema_editor.execute("SET CONSTRAINTS ALL IMMEDIATE")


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

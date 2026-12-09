"""Use the numbers the Municipalidad de Asunción published for the storm.

From its flyer "Líneas para reportes de árboles caídos": two WhatsApp lines
and two lines for calls. The 0992 495 633 line, taken from an older press
note and not on the flyer, is removed.
"""
from django.db import migrations

ASUNCION_STORM_SLUG = "temporal-asuncion"
MUNICIPALITY = "Municipalidad de Asunción"
REMOVED = "0992 495 633"
# (name, number, whatsapp only), in the order they are shown
OFFICIAL = [
    ("Exclusivo para reportar árboles caídos", "0985 853 144", True),
    ("Atención al Ciudadano", "021 627 3512", True),
    ("Llamadas", "021 627 3211", False),
    ("Llamadas", "021 627 3510", False),
]
# Loaded by 0021, shown after the official numbers.
LATER = ["*916", "0981 274 883"]


def load(apps, schema_editor):
    Emergency = apps.get_model("core", "Emergency")
    EmergencyContact = apps.get_model("core", "EmergencyContact")
    storm = Emergency.objects.filter(slug=ASUNCION_STORM_SLUG).first()
    if storm is None:
        return

    storm.contacts.filter(number=REMOVED).delete()
    for order, (name, number, whatsapp) in enumerate(OFFICIAL):
        EmergencyContact.objects.update_or_create(
            emergency=storm, number=number,
            defaults={"group": MUNICIPALITY, "name": name, "whatsapp": whatsapp, "order": order},
        )
    for order, number in enumerate(LATER, start=len(OFFICIAL)):
        storm.contacts.filter(number=number).update(order=order)


def unload(apps, schema_editor):
    Emergency = apps.get_model("core", "Emergency")
    EmergencyContact = apps.get_model("core", "EmergencyContact")
    storm = Emergency.objects.filter(slug=ASUNCION_STORM_SLUG).first()
    if storm is None:
        return

    storm.contacts.filter(number__in=["021 627 3512", "021 627 3211", "021 627 3510"]).delete()
    storm.contacts.filter(number="0985 853 144").update(
        name="Árboles caídos (Aseo Urbano)", whatsapp=False, order=1
    )
    EmergencyContact.objects.get_or_create(
        emergency=storm, number=REMOVED,
        defaults={"group": MUNICIPALITY, "name": "Emergencias y pedidos de asistencia", "order": 0},
    )
    for order, number in enumerate(LATER, start=2):
        storm.contacts.filter(number=number).update(order=order)


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0021_emergency_asuncion_contacts"),
    ]

    operations = [
        migrations.RunPython(load, unload),
    ]

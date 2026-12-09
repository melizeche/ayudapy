"""Load the general emergency numbers and the Asunción storm of December 2026.

Both can be changed or removed from the admin afterwards.
"""
import datetime
from zoneinfo import ZoneInfo

from django.contrib.gis.geos import MultiPolygon, Polygon
from django.db import migrations

GENERAL_CONTACTS = [
    ("Sistema de Emergencias 911 (Policía Nacional)", "911"),
    ("Bomberos Voluntarios (CBVP)", "132"),
    ("Bomberos Amarillos", "131"),
    ("Emergencias médicas (SEME)", "141"),
    ("ANDE: cortes de luz y cables caídos", "160"),
]

ASUNCION_STORM_SLUG = "temporal-asuncion"
ASUNCION_STORM_CONTACTS = [
    ("Municipalidad de Asunción", "Emergencias y pedidos de asistencia", "0992 495 633"),
    ("Municipalidad de Asunción", "Árboles caídos (Aseo Urbano)", "0985 853 144"),
]
# (min longitude, min latitude, max longitude, max latitude) around Asunción
ASUNCION_BBOX = (-57.68, -25.36, -57.52, -25.21)


def load(apps, schema_editor):
    Emergency = apps.get_model("core", "Emergency")
    EmergencyContact = apps.get_model("core", "EmergencyContact")

    for order, (name, number) in enumerate(GENERAL_CONTACTS):
        EmergencyContact.objects.create(emergency=None, name=name, number=number, order=order)

    storm = Emergency.objects.create(
        name="Temporal en Asunción",
        slug=ASUNCION_STORM_SLUG,
        button_text="Temporal en Asunción",
        button_subtitle="Pedidos de ayuda de las personas afectadas y números de emergencia",
        start=datetime.datetime(2026, 12, 8, 18, 0, tzinfo=ZoneInfo("America/Asuncion")),
        area=MultiPolygon(Polygon.from_bbox(ASUNCION_BBOX), srid=4326),
        cities="Asunción",
        active=True,
    )
    for order, (group, name, number) in enumerate(ASUNCION_STORM_CONTACTS):
        EmergencyContact.objects.create(emergency=storm, group=group, name=name, number=number, order=order)


def unload(apps, schema_editor):
    Emergency = apps.get_model("core", "Emergency")
    EmergencyContact = apps.get_model("core", "EmergencyContact")
    Emergency.objects.filter(slug=ASUNCION_STORM_SLUG).delete()
    EmergencyContact.objects.filter(
        emergency=None, number__in=[number for _, number in GENERAL_CONTACTS]
    ).delete()


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0019_emergency"),
    ]

    operations = [
        migrations.RunPython(load, unload),
    ]

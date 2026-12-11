"""Load the general emergency numbers and the Asunción storm of December 2026.

Everything here can be changed or removed from the admin afterwards.

The Municipalidad de Asunción numbers are the ones it published for the
storm (flyer "Líneas para reportes de árboles caídos"); the PMT and ESSAP
numbers come from press notes.
"""
import datetime
from zoneinfo import ZoneInfo

from django.contrib.gis.geos import MultiPolygon, Polygon
from django.db import migrations

# (name, number)
GENERAL_CONTACTS = [
    ("Sistema de Emergencias 911 (Policía Nacional)", "911"),
    ("Bomberos Voluntarios (CBVP)", "132"),
    ("Bomberos Amarillos", "131"),
    ("Emergencias médicas (SEME)", "141"),
    ("ANDE: cortes de luz y cables caídos", "160"),
]

ASUNCION_STORM_SLUG = "temporal-asuncion"
MUNICIPALITY = "Municipalidad de Asunción"
SERVICES = "Servicios básicos"
# (group, name, number, whatsapp only), in the order they are shown
ASUNCION_STORM_CONTACTS = [
    (MUNICIPALITY, "Exclusivo para reportar árboles caídos", "0985 853 144", True),
    (MUNICIPALITY, "Atención al Ciudadano", "021 627 3512", True),
    (MUNICIPALITY, "Llamadas", "021 627 3211", False),
    (MUNICIPALITY, "Llamadas", "021 627 3510", False),
    (MUNICIPALITY, "Policía Municipal de Tránsito (PMT): tránsito y grúas, gratis desde Tigo", "*916", False),
    (MUNICIPALITY, "Grúa de la PMT en caso de lluvia", "0981 274 883", True),
    (SERVICES, "ESSAP: falta de agua y caños rotos", "(021) 162", False),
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
    for order, (group, name, number, whatsapp) in enumerate(ASUNCION_STORM_CONTACTS):
        EmergencyContact.objects.create(
            emergency=storm, group=group, name=name, number=number, whatsapp=whatsapp, order=order
        )


def unload(apps, schema_editor):
    Emergency = apps.get_model("core", "Emergency")
    EmergencyContact = apps.get_model("core", "EmergencyContact")
    # Its own numbers go with it.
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

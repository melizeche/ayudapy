from django.contrib.auth.models import Group, User
from django.contrib.gis.geos import Point
from django.test import TestCase, override_settings

from incidents.models import Incident, MunicipalityConfig, OperatorProfile
from org.models import Organization

ASUNCION = Point(-57.5759, -25.2637, srid=4326)


def offset(point, metres_north):
    """A point ``metres_north`` metres north of ``point`` (about 111 km per degree)."""
    return Point(point.x, point.y + metres_north / 111_000, srid=4326)


def make_organization(name="Municipalidad de Asunción", city="Asunción", center=ASUNCION):
    organization = Organization.objects.create(name=name)
    MunicipalityConfig.objects.create(organization=organization, city=city, map_center=center)
    return organization


def make_operator(organization, username="operador", group="Operadores de denuncias"):
    user = User.objects.create_user(username, password="secret")
    user.groups.add(Group.objects.get(name=group))
    OperatorProfile.objects.create(user=user, organization=organization)
    return user


def make_incident(organization, **kwargs):
    kwargs.setdefault("kinds", ["tree"])
    kwargs.setdefault("location", ASUNCION)
    kwargs.setdefault("address", "Palma y Chile")
    return Incident.objects.create(organization=organization, **kwargs)


@override_settings(TELEGRAM_BOT_TOKEN="", TELEGRAM_CHAT_ID="")
class OperatorTestCase(TestCase):
    """Two municipalities, each with an operator, so tests can check isolation."""

    @classmethod
    def setUpTestData(cls):
        cls.org = make_organization()
        cls.other_org = make_organization("Municipalidad de Lambaré", "Lambaré")
        cls.operator = make_operator(cls.org)
        cls.other_operator = make_operator(cls.other_org, "otro")

    def login(self, user=None):
        self.client.force_login(user or self.operator)

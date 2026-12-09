"""Tests for emergency pages: set up from the admin, one page per disaster."""
import datetime
from zoneinfo import ZoneInfo

from django.contrib.auth.models import User as AuthUser
from django.contrib.gis.geos import MultiPolygon, Polygon
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse

from core.models import Emergency, EmergencyContact, HelpRequest
from core.tests.helpers import ASUNCION, ENCARNACION, GeocodedTestCase, make_help_request

TZ = ZoneInfo("America/Asuncion")
START = datetime.datetime(2026, 12, 8, 18, 0, tzinfo=TZ)
ASUNCION_AREA = MultiPolygon(Polygon.from_bbox((-57.68, -25.36, -57.52, -25.21)), srid=4326)


def make_emergency(**kwargs):
    kwargs.setdefault("name", "Temporal en Asunción")
    kwargs.setdefault("slug", "temporal")
    kwargs.setdefault("button_text", "Temporal en Asunción")
    kwargs.setdefault("start", START)
    kwargs.setdefault("cities", "Asunción")
    kwargs.setdefault("active", True)
    return Emergency.objects.create(**kwargs)


class InitialDataTests(TestCase):
    """What the data migration loads, so the first emergency works on deploy."""

    def test_loads_the_general_numbers(self):
        numbers = set(EmergencyContact.objects.filter(emergency=None).values_list("number", flat=True))
        self.assertEqual({"911", "132", "131", "141", "160"}, numbers)

    def test_loads_the_asuncion_storm_with_its_municipality_numbers(self):
        storm = Emergency.objects.get(slug="temporal-asuncion")
        self.assertTrue(storm.active)
        self.assertEqual(START, storm.start)
        self.assertIsNotNone(storm.area)
        municipality = storm.contacts.filter(group="Municipalidad de Asunción").order_by("order")
        self.assertEqual(
            [
                ("0985 853 144", True),  # official: fallen trees, WhatsApp
                ("021 627 3512", True),  # official: Atención al Ciudadano, WhatsApp
                ("021 627 3211", False),  # official: calls
                ("021 627 3510", False),  # official: calls
                ("*916", False),
                ("0981 274 883", True),
            ],
            [(c.number, c.whatsapp) for c in municipality],
        )
        self.assertEqual(["(021) 162"], [c.number for c in storm.contacts.exclude(group="Municipalidad de Asunción")])
        self.assertFalse(storm.contacts.filter(number="0992 495 633").exists())


class CleanSlateMixin:
    """Start without the emergency and numbers the data migration loads."""

    def setUp(self):
        super().setUp()
        Emergency.objects.all().delete()
        EmergencyContact.objects.all().delete()


class EmergencyModelTests(CleanSlateMixin, GeocodedTestCase):
    def added_at(self, added, **kwargs):
        help_request = make_help_request(**kwargs)
        HelpRequest.objects.filter(pk=help_request.pk).update(added=added)
        return help_request

    def test_only_requests_made_since_the_start_are_included(self):
        after = self.added_at(START + datetime.timedelta(hours=1))
        self.added_at(START - datetime.timedelta(minutes=1))

        self.assertEqual([after], list(make_emergency().help_requests()))

    def test_requests_made_after_the_end_are_left_out(self):
        during = self.added_at(START + datetime.timedelta(hours=1))
        self.added_at(START + datetime.timedelta(days=3))

        emergency = make_emergency(end=START + datetime.timedelta(days=2))

        self.assertEqual([during], list(emergency.help_requests()))

    def test_cities_match_whatever_the_accents_case_and_spaces(self):
        self.use_geocoder({"city": "San Lorenzo"})
        san_lorenzo = make_help_request(location=ENCARNACION)
        self.use_geocoder({"city": "Asunción"})
        asuncion = make_help_request()
        self.use_geocoder({"city": "Luque"})
        make_help_request(location=ENCARNACION)

        emergency = make_emergency(cities=" asuncion , San Lorenzo,", start=START.replace(year=2000))

        self.assertEqual({asuncion, san_lorenzo}, set(emergency.help_requests()))

    def test_the_area_catches_requests_the_geocoder_could_not_name(self):
        self.use_geocoder(reverse_side_effect=RuntimeError("Nominatim caído"))
        inside = make_help_request(location=ASUNCION)
        make_help_request(location=ENCARNACION)

        emergency = make_emergency(cities="", area=ASUNCION_AREA, start=START.replace(year=2000))

        self.assertEqual([inside], list(emergency.help_requests()))

    def test_area_and_cities_add_up(self):
        in_area = make_help_request(location=ASUNCION)
        self.use_geocoder({"city": "Encarnación"})
        in_city = make_help_request(location=ENCARNACION)

        emergency = make_emergency(cities="Encarnación", area=ASUNCION_AREA, start=START.replace(year=2000))

        self.assertEqual({in_area, in_city}, set(emergency.help_requests()))

    def test_resolved_and_inactive_requests_are_left_out(self):
        resolved = make_help_request()
        inactive = make_help_request()
        HelpRequest.objects.filter(pk=resolved.pk).update(resolved=True)
        HelpRequest.objects.filter(pk=inactive.pk).update(active=False)

        self.assertEqual([], list(make_emergency(start=START.replace(year=2000)).help_requests()))

    def test_needs_an_area_or_a_city(self):
        emergency = Emergency(name="x", slug="x", button_text="x", start=START, cities=" , ")
        with self.assertRaises(ValidationError) as raised:
            emergency.full_clean()
        self.assertIn("cities", raised.exception.message_dict)

    def test_the_end_must_come_after_the_start(self):
        emergency = Emergency(name="x", slug="x", button_text="x", start=START, cities="Asunción", end=START)
        with self.assertRaises(ValidationError) as raised:
            emergency.full_clean()
        self.assertIn("end", raised.exception.message_dict)


class EmergencyContactTests(TestCase):
    def tel(self, number):
        return EmergencyContact(name="x", number=number).tel

    def test_short_numbers_are_dialled_as_they_are(self):
        self.assertEqual("911", self.tel("911"))

    def test_local_numbers_get_the_country_code(self):
        self.assertEqual("+595992495633", self.tel("0992 495 633"))
        self.assertEqual("+59521627000", self.tel("(021) 627-000"))

    def test_numbers_with_a_country_code_are_kept(self):
        self.assertEqual("+595992495633", self.tel("+595 992 495 633"))

    def test_star_numbers_keep_the_star(self):
        self.assertEqual("*916", self.tel("*916"))

    def test_a_phone_number_is_called(self):
        self.assertEqual("tel:+595992495633", EmergencyContact(number="0992 495 633").link)

    def test_a_whatsapp_number_opens_a_chat(self):
        self.assertEqual(
            "https://wa.me/595981274883", EmergencyContact(number="(0981) 274-883", whatsapp=True).link
        )


class EmergencyPageTests(CleanSlateMixin, GeocodedTestCase):
    def get(self, emergency, **kwargs):
        return self.client.get(emergency.get_absolute_url(), **kwargs)

    def test_shows_the_requests_of_the_emergency_newest_first(self):
        older = make_help_request()
        newer = make_help_request()
        emergency = make_emergency(start=START.replace(year=2000))

        response = self.get(emergency)

        self.assertEqual(200, response.status_code)
        self.assertTemplateUsed(response, "help_request/emergency.html")
        self.assertEqual([newer.pk, older.pk], [r.pk for r in response.context["list_paginated"]])
        self.assertEqual(2, response.context["total"])
        self.assertContains(response, "Temporal en Asunción")

    def test_the_map_gets_the_same_requests_and_the_area(self):
        help_request = make_help_request()
        emergency = make_emergency(area=ASUNCION_AREA, start=START.replace(year=2000))

        response = self.get(emergency)

        features = response.context["geojson"]["features"]
        self.assertEqual([help_request.pk], [f["properties"]["pk"] for f in features])
        self.assertEqual("MultiPolygon", response.context["area"]["type"])

    def test_without_requests_says_so(self):
        self.assertContains(self.get(make_emergency()), "Todavía no hay pedidos")

    def test_shows_general_numbers_and_its_own_numbers_but_not_others(self):
        EmergencyContact.objects.create(name="Bomberos", number="132")
        emergency = make_emergency()
        EmergencyContact.objects.create(emergency=emergency, group="Municipalidad", name="Árboles", number="0985 853 144")
        other = make_emergency(slug="otra")
        EmergencyContact.objects.create(emergency=other, group="Otra ciudad", name="Otra", number="0981 000 000")

        response = self.get(emergency)

        self.assertContains(response, 'href="tel:132"')
        self.assertContains(response, 'href="tel:+595985853144"')
        self.assertContains(response, "Municipalidad")
        self.assertNotContains(response, "Otra ciudad")

    def test_a_whatsapp_number_links_to_a_chat(self):
        emergency = make_emergency()
        EmergencyContact.objects.create(emergency=emergency, name="Grúa", number="0981 274 883", whatsapp=True)

        response = self.get(emergency)

        self.assertContains(response, 'href="https://wa.me/595981274883"')
        self.assertContains(response, "solo WhatsApp")

    def test_an_inactive_emergency_is_not_found(self):
        self.assertEqual(404, self.get(make_emergency(active=False)).status_code)

    def test_staff_can_preview_an_inactive_emergency(self):
        self.client.force_login(AuthUser.objects.create_user("equipo", password="x", is_staff=True))

        response = self.get(make_emergency(active=False))

        self.assertEqual(200, response.status_code)
        self.assertContains(response, "Vista previa")

    def test_an_unknown_emergency_is_not_found(self):
        self.assertEqual(404, self.client.get("/emergencia/no-existe").status_code)

    def test_names_typed_by_people_are_escaped_in_the_map_data(self):
        make_help_request(name="</script><script>alert(1)</script>")

        response = self.get(make_emergency(start=START.replace(year=2000)))

        self.assertNotContains(response, "</script><script>alert(1)")


class HomeButtonTests(CleanSlateMixin, TestCase):
    def test_shows_a_button_for_each_active_emergency(self):
        make_emergency(button_text="Temporal en Asunción", button_subtitle="Números y pedidos")
        make_emergency(slug="crecida", button_text="Crecida del río")
        make_emergency(slug="vieja", button_text="Emergencia pasada", active=False)

        response = self.client.get(reverse("home"))

        self.assertContains(response, 'href="/emergencia/temporal"')
        self.assertContains(response, "Números y pedidos")
        self.assertContains(response, "Crecida del río")
        self.assertNotContains(response, "Emergencia pasada")

    def test_no_button_without_an_active_emergency(self):
        self.assertNotContains(self.client.get(reverse("home")), "/emergencia/")


class EmergencyAdminTests(CleanSlateMixin, TestCase):
    def setUp(self):
        super().setUp()
        self.client.force_login(AuthUser.objects.create_superuser("admin", password="x"))

    def test_the_admin_pages_render(self):
        emergency = make_emergency()
        EmergencyContact.objects.create(emergency=emergency, name="Árboles", number="0985 853 144")

        for url in [
            reverse("admin:core_emergency_changelist"),
            reverse("admin:core_emergency_add"),
            reverse("admin:core_emergency_change", args=[emergency.pk]),
            reverse("admin:core_emergencycontact_changelist"),
        ]:
            with self.subTest(url=url):
                self.assertEqual(200, self.client.get(url).status_code)

    def test_an_emergency_with_its_numbers_can_be_created_from_the_admin(self):
        response = self.client.post(reverse("admin:core_emergency_add"), {
            "name": "Crecida del río",
            "slug": "crecida",
            "button_text": "Crecida del río",
            "start_0": "2027-01-10",
            "start_1": "08:00:00",
            "cities": "Pilar",
            "active": "on",
            "contacts-TOTAL_FORMS": "1",
            "contacts-INITIAL_FORMS": "0",
            "contacts-0-group": "Municipalidad de Pilar",
            "contacts-0-name": "Emergencias",
            "contacts-0-number": "0786 230 000",
            "contacts-0-order": "0",
        })

        self.assertEqual(302, response.status_code, getattr(response, "context", None) and response.context.get("errors"))
        emergency = Emergency.objects.get(slug="crecida")
        self.assertEqual(["Pilar"], emergency.city_codes())
        self.assertEqual(["0786 230 000"], [c.number for c in emergency.contacts.all()])


class RequestBreadcrumbTests(CleanSlateMixin, GeocodedTestCase):
    """A request opened from an emergency page leads back to it."""

    def setUp(self):
        super().setUp()
        self.emergency = make_emergency(start=START.replace(year=2000))
        self.help_request = make_help_request()

    def get_request_page(self, query=""):
        return self.client.get(f"/pedidos/{self.help_request.pk}{query}")

    def test_the_emergency_page_links_requests_with_the_emergency(self):
        response = self.client.get(self.emergency.get_absolute_url())

        self.assertContains(response, f'href="/pedidos/{self.help_request.pk}?emergencia=temporal"')
        self.assertContains(response, "var fromEmergency = '?emergencia=temporal';")

    def test_coming_from_an_emergency_the_breadcrumb_leads_back_to_it(self):
        response = self.get_request_page("?emergencia=temporal")

        self.assertEqual(200, response.status_code)
        self.assertContains(response, '<li><a href="/emergencia/temporal">Temporal en Asunción</a></li>')
        self.assertNotContains(response, '<li><a href="/pedidos">')

    def test_otherwise_the_breadcrumb_is_the_usual_one(self):
        response = self.get_request_page()

        self.assertNotContains(response, 'href="/emergencia/temporal"')
        self.assertContains(response, '<li><a href="/pedidos">')

    def test_an_unknown_emergency_is_ignored(self):
        response = self.get_request_page("?emergencia=no-existe")

        self.assertEqual(200, response.status_code)
        self.assertIsNone(response.context["emergency"])

    def test_an_inactive_emergency_is_ignored(self):
        Emergency.objects.filter(pk=self.emergency.pk).update(active=False)

        self.assertIsNone(self.get_request_page("?emergencia=temporal").context["emergency"])

    def test_shared_links_leave_the_emergency_out(self):
        response = self.get_request_page("?emergencia=temporal")

        self.assertContains(response, f'content="http://testserver/pedidos/{self.help_request.pk}"')
        self.assertContains(response, f"sharer.php?u=http://testserver/pedidos/{self.help_request.pk}\"")
        self.assertNotContains(response, "?emergencia")

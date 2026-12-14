"""Tests for the ``org`` views.

Donation centers are curated: only users holding ``org.add_donationcenter`` may
publish one, while the listings themselves are public.
"""
import base64
import datetime

from django.contrib.auth.models import Permission, User
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from geopy.exc import GeocoderUnavailable

from core.tests.helpers import ASUNCION, mock_geocoder
from core.utils import city_to_code
from org.models import DonationCenter

WKT_ASUNCION = "SRID=4326;POINT (-57.5759 -25.2637)"


def make_donation_center(city="Asunción", **kwargs):
    kwargs.setdefault("name", "Centro de acopio")
    kwargs.setdefault("phone", "0981123456")
    kwargs.setdefault("address", "Calle Palma 123")
    kwargs.setdefault("location", ASUNCION)
    with mock_geocoder({"city": city}):
        return DonationCenter.objects.create(**kwargs)


def make_donation_centers(count, city="Asunción", **kwargs):
    """Bulk-insert ``count`` :class:`~org.models.DonationCenter` rows for pagination tests."""
    defaults = {
        "name": "Centro de acopio",
        "phone": "0981123456",
        "address": "Calle Palma 123",
        "location": ASUNCION,
        "city": city,
        "city_code": city_to_code(city),
        **kwargs,
    }
    return DonationCenter.objects.bulk_create([DonationCenter(**defaults) for _ in range(count)])


class DonationPermissionTestCase(TestCase):
    def login_with_permission(self):
        user = User.objects.create_user("encargado", password="secret")
        user.user_permissions.add(Permission.objects.get(codename="add_donationcenter"))
        self.client.login(username="encargado", password="secret")
        return user

    def login_without_permission(self):
        User.objects.create_user("visitante", password="secret")
        self.client.login(username="visitante", password="secret")


class DonationFormViewTests(DonationPermissionTestCase):
    url = reverse("donation-form")

    def test_anonymous_visitors_are_sent_to_the_login_page(self):
        response = self.client.get(self.url)
        self.assertEqual(302, response.status_code)
        self.assertIn("/accounts/login/", response["Location"])

    def test_a_user_without_the_permission_is_refused(self):
        self.login_without_permission()
        response = self.client.get(self.url)
        self.assertEqual(302, response.status_code)

    def test_an_authorised_user_gets_the_form(self):
        self.login_with_permission()
        response = self.client.get(self.url)

        self.assertEqual(200, response.status_code)
        self.assertTemplateUsed(response, "donation_center/create.html")
        self.assertEqual(
            ["name", "description", "contact_name", "phone", "schedule", "location", "address", "source_url", "end_date"],
            list(response.context["form"].fields),
        )

    def test_a_valid_post_creates_the_center_and_redirects_to_it(self):
        self.login_with_permission()
        data = {
            "name": "Centro de acopio",
            "phone": "0981 123 456",
            "address": "Calle Palma 123",
            "location": WKT_ASUNCION,
        }

        with mock_geocoder({"city": "Asunción"}):
            response = self.client.post(self.url, data)

        center = DonationCenter.objects.get()
        self.assertRedirects(
            response,
            reverse("donaciones-detail", args=[center.pk]),
            fetch_redirect_response=False,
        )
        self.assertEqual("Asunción", center.city)
        self.assertEqual("0981123456", center.phone)

    def test_a_post_saves_the_optional_details(self):
        self.login_with_permission()
        data = {
            "name": "Centro de acopio",
            "description": "Ropa y alimentos no perecederos",
            "contact_name": "Ana Giménez",
            "schedule": "Lunes a viernes de 8 a 17",
            "source_url": "https://example.com/campania",
            "end_date": "2026-12-31",
            "address": "Calle Palma 123",
            "location": WKT_ASUNCION,
        }

        with mock_geocoder({"city": "Asunción"}):
            self.client.post(self.url, data)

        center = DonationCenter.objects.get()
        self.assertEqual("Ropa y alimentos no perecederos", center.description)
        self.assertEqual("Ana Giménez", center.contact_name)
        self.assertEqual("Lunes a viernes de 8 a 17", center.schedule)
        self.assertEqual("https://example.com/campania", center.source_url)
        self.assertEqual(datetime.date(2026, 12, 31), center.end_date)

    def test_the_description_keeps_its_textarea_after_a_validation_error(self):
        self.login_with_permission()
        with mock_geocoder({"city": "Asunción"}):
            response = self.client.post(self.url, {"name": "", "location": WKT_ASUNCION})
        self.assertContains(response, 'class="textarea is-success"')

    def test_a_post_without_a_phone_number_is_accepted(self):
        """``phone`` is optional on the form, so it must be optional on save."""
        self.login_with_permission()
        data = {"name": "Centro de acopio", "address": "Calle Palma 123", "location": WKT_ASUNCION}

        with mock_geocoder({"city": "Asunción"}):
            response = self.client.post(self.url, data)

        center = DonationCenter.objects.get()
        self.assertEqual(302, response.status_code)
        # The model field is null=True, so Django maps the empty input to None.
        self.assertIsNone(center.phone)
        self.assertEqual("Asunción", center.city)

    def test_a_post_is_saved_even_if_the_geocoder_times_out(self):
        self.login_with_permission()
        data = {"name": "Centro de acopio", "address": "Calle Palma 123", "location": WKT_ASUNCION}

        timeout = GeocoderUnavailable("ReadTimeoutError: read timeout=1")
        with mock_geocoder(reverse_side_effect=timeout):
            with self.assertLogs("core.geocoding", level="ERROR"):
                response = self.client.post(self.url, data)

        center = DonationCenter.objects.get()
        self.assertEqual(302, response.status_code)
        self.assertEqual("", center.city)

    def test_an_invalid_post_redisplays_the_form(self):
        self.login_with_permission()
        with mock_geocoder({"city": "Asunción"}):
            response = self.client.post(self.url, {"name": "", "location": WKT_ASUNCION})

        self.assertEqual(200, response.status_code)
        self.assertIn("name", response.context["form"].errors)
        self.assertEqual(0, DonationCenter.objects.count())


@override_settings(DONATION_CENTER_FORM_URL="https://forms.gle/ejemplo")
class DonarInfoTests(DonationPermissionTestCase):
    def test_anonymous_visitors_see_the_page_with_the_form_link(self):
        response = self.client.get("/donar")
        self.assertEqual(200, response.status_code)
        self.assertTemplateUsed(response, "donation_center/info.html")
        self.assertContains(response, "https://forms.gle/ejemplo")
        self.assertNotContains(response, 'href="/ceder"')

    def test_users_with_permission_get_the_registration_button(self):
        self.login_with_permission()
        response = self.client.get("/donar")
        self.assertContains(response, 'href="/ceder"')
        self.assertNotContains(response, "https://forms.gle/ejemplo")

    def test_links_to_the_map_only_when_there_are_visible_centers(self):
        self.assertNotContains(self.client.get("/donar"), 'href="/donaciones"')
        make_donation_center()
        self.assertContains(self.client.get("/donar"), 'href="/donaciones"')

    @override_settings(DONATION_CENTER_FORM_URL="")
    def test_without_a_form_url_it_points_to_contact(self):
        self.assertContains(self.client.get("/donar"), 'href="/contacto"')


class ViewDonationCenterTests(TestCase):
    def test_renders_an_existing_center(self):
        center = make_donation_center(name="Centro de acopio")

        response = self.client.get(reverse("donaciones-detail", args=[center.pk]))

        self.assertEqual(200, response.status_code)
        self.assertTemplateUsed(response, "donation_center/details.html")
        self.assertEqual(center.pk, response.context["donation_center"].pk)
        self.assertEqual("Centro de acopio", response.context["name"])

    def test_shows_the_details(self):
        center = make_donation_center(
            description="Ropa y frazadas",
            contact_name="Ana Giménez",
            schedule="Mañana y tarde",
            source_url="https://example.com/campania",
        )

        response = self.client.get(reverse("donaciones-detail", args=[center.pk]))

        for text in ["Ropa y frazadas", "Ana Giménez", "Mañana y tarde", "https://example.com/campania"]:
            self.assertContains(response, text)

    def test_warns_when_the_campaign_has_ended(self):
        center = make_donation_center(end_date=timezone.localdate() - datetime.timedelta(days=1))
        response = self.client.get(reverse("donaciones-detail", args=[center.pk]))
        self.assertContains(response, "dejó de recibir donaciones")

    def test_unknown_center_returns_404(self):
        self.assertEqual(404, self.client.get(reverse("donaciones-detail", args=[99999])).status_code)

    def test_the_phone_number_is_rendered_as_an_image(self):
        center = make_donation_center()
        response = self.client.get(reverse("donaciones-detail", args=[center.pk]))
        self.assertTrue(base64.b64decode(response.context["phone_number_img"]).startswith(b"\x89PNG"))

    def test_the_whatsapp_link_uses_the_paraguayan_country_code(self):
        center = make_donation_center(phone="0981123456")
        response = self.client.get(reverse("donaciones-detail", args=[center.pk]))
        self.assertTrue(response.context["whatsapp"].startswith("595981123456?text="))

    def test_a_center_without_a_phone_number_hides_the_contact_details(self):
        center = make_donation_center(phone=None)

        response = self.client.get(reverse("donaciones-detail", args=[center.pk]))

        self.assertEqual(200, response.status_code)
        self.assertIsNone(response.context["phone_number_img"])
        self.assertIsNone(response.context["whatsapp"])


class ListDonationViewTests(TestCase):
    def test_lists_the_cities_that_have_centers(self):
        make_donation_center(city="Asunción")
        make_donation_center(city="Luque")

        response = self.client.get("/donaciones")

        self.assertEqual(200, response.status_code)
        self.assertTemplateUsed(response, "donation_center/list.html")
        self.assertEqual(
            [("Asunción", "Asuncion"), ("Luque", "Luque")],
            sorted(response.context["list_donation_cities"]),
        )

    def test_each_city_is_listed_once(self):
        make_donation_center()
        make_donation_center()
        response = self.client.get("/donaciones")
        self.assertEqual(1, len(response.context["list_donation_cities"]))

    def test_renders_with_no_centers_at_all(self):
        response = self.client.get("/donaciones")
        self.assertEqual([], response.context["list_donation_cities"])


class ListDonationByCityViewTests(TestCase):
    url = reverse("donation-by-city", args=["Asuncion"])

    def test_a_city_whose_last_center_expired_shows_an_empty_list(self):
        make_donation_center(end_date=timezone.localdate() - datetime.timedelta(days=1))

        response = self.client.get(self.url)

        self.assertEqual(200, response.status_code)
        self.assertEqual([], list(response.context["list_donations"]))
        self.assertEqual("Asunción", response.context["city"])
        self.assertEqual([], self.client.get("/donaciones").context["list_donation_cities"])

    def test_unknown_city_returns_404(self):
        self.assertEqual(404, self.client.get(reverse("donation-by-city", args=["Nada"])).status_code)

    def test_lists_the_centers_of_one_city_only(self):
        wanted = make_donation_center(city="Asunción")
        make_donation_center(city="Luque")

        response = self.client.get(self.url)

        self.assertEqual(200, response.status_code)
        self.assertTemplateUsed(response, "donation_center/list_by_city.html")
        self.assertEqual([wanted.pk], [c.pk for c in response.context["list_donations"]])
        self.assertEqual("Asunción", response.context["city"])

    def test_newest_centers_come_first(self):
        older = make_donation_center()
        newer = make_donation_center()
        response = self.client.get(self.url)
        self.assertEqual([newer.pk, older.pk], [c.pk for c in response.context["list_donations"]])

    def test_exposes_the_centers_as_geojson_for_the_map(self):
        import json

        center = make_donation_center(name="Centro de acopio")

        response = self.client.get(self.url)

        geo = json.loads(response.context["geo"])
        self.assertEqual("FeatureCollection", geo["type"])
        self.assertEqual(1, len(geo["features"]))
        self.assertEqual("Centro de acopio", geo["features"][0]["properties"]["name"])
        self.assertEqual(center.location.x, geo["features"][0]["geometry"]["coordinates"][0])

    def test_paginates_at_twenty_five_per_page(self):
        make_donation_centers(26)

        first_page = self.client.get(self.url)
        second_page = self.client.get(self.url, {"page": 2})

        self.assertEqual(25, len(first_page.context["list_paginated"]))
        self.assertEqual(1, len(second_page.context["list_paginated"]))

    def test_invalid_page_numbers_fall_back_to_a_valid_page(self):
        make_donation_centers(26)
        for page, expected in (("abc", 1), (99, 2)):
            with self.subTest(page=page):
                response = self.client.get(self.url, {"page": page})
                self.assertEqual(expected, response.context["list_paginated"].number)

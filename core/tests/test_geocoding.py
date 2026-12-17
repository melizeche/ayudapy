"""Tests for ``core.geocoding``: reverse geocoding a point into a city name."""
from unittest import mock

from django.test import SimpleTestCase, override_settings
from geopy.exc import GeocoderUnavailable

from core.geocoding import get_city
from core.tests.helpers import ASUNCION, mock_geocoder


class GetCityTests(SimpleTestCase):
    def test_asks_nominatim_in_spanish_latitude_first_with_a_3_second_timeout(self):
        with mock_geocoder({"city": "Asunción"}) as geolocator:
            get_city(ASUNCION)
        self.assertEqual(3, geolocator.call_args.kwargs["timeout"])
        geolocator.return_value.reverse.assert_called_once_with("-25.2637, -57.5759", language="es")

    @override_settings(NOMINATIM_USER_AGENT="ayudapy.org (https://ayudapy.org)")
    def test_identifies_the_site_with_the_configured_user_agent(self):
        with mock_geocoder({"city": "Asunción"}) as geolocator:
            get_city(ASUNCION)
        self.assertEqual("ayudapy.org (https://ayudapy.org)", geolocator.call_args.kwargs["user_agent"])

    def test_prefers_city_then_town_then_locality(self):
        cases = [
            ({"city": "Asunción", "town": "Luque", "locality": "Areguá"}, "Asunción"),
            ({"town": "Luque", "locality": "Areguá"}, "Luque"),
            ({"locality": "Areguá"}, "Areguá"),
            ({"country": "Paraguay"}, ""),
        ]
        for address, expected in cases:
            with self.subTest(address=address), mock_geocoder(address):
                self.assertEqual(expected, get_city(ASUNCION))

    def test_no_result_at_all_is_an_empty_string(self):
        """``reverse()`` returns ``None`` when Nominatim finds nothing there."""
        with mock_geocoder() as geolocator:
            geolocator.return_value.reverse.return_value = None
            self.assertEqual("", get_city(ASUNCION))

    def test_a_failure_is_logged_and_returns_none(self):
        with mock_geocoder(reverse_side_effect=GeocoderUnavailable("read timeout=1")):
            with self.assertLogs("core.geocoding", level="ERROR") as logs:
                self.assertIsNone(get_city(ASUNCION))
        self.assertIn("Geolocator unavailable", logs.output[0])

    def test_a_malformed_answer_counts_as_a_failure(self):
        for raw in (None, {"address": "Asunción, Paraguay"}, {"address": {"city": 123}}):
            with self.subTest(raw=raw):
                with mock_geocoder() as geolocator:
                    geolocator.return_value.reverse.return_value = mock.Mock(raw=raw)
                    with self.assertLogs("core.geocoding", level="ERROR"):
                        self.assertIsNone(get_city(ASUNCION))

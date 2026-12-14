"""Tests for ``core.geocoding``: reverse geocoding a point into a city name."""
from unittest import mock

from django.test import SimpleTestCase
from geopy.exc import GeocoderTimedOut, GeocoderUnavailable

from core.geocoding import GEOCODER_TIMEOUT, get_city
from core.tests.helpers import ASUNCION, mock_geocoder


class GetCityTests(SimpleTestCase):
    def test_asks_nominatim_in_spanish_with_latitude_first(self):
        with mock_geocoder({"city": "Asunción"}) as geolocator:
            get_city(ASUNCION)
        geolocator.return_value.reverse.assert_called_once_with("-25.2637, -57.5759", language="es")

    def test_waits_longer_than_geopys_one_second_default(self):
        with mock_geocoder({"city": "Asunción"}) as geolocator:
            get_city(ASUNCION)
        self.assertEqual(3, GEOCODER_TIMEOUT)
        self.assertEqual(GEOCODER_TIMEOUT, geolocator.call_args.kwargs["timeout"])

    def test_prefers_city_then_town_then_locality(self):
        address = {"city": "Asunción", "town": "Luque", "locality": "Areguá"}
        with mock_geocoder(address):
            self.assertEqual("Asunción", get_city(ASUNCION))
        with mock_geocoder({"town": "Luque", "locality": "Areguá"}):
            self.assertEqual("Luque", get_city(ASUNCION))
        with mock_geocoder({"locality": "Areguá"}):
            self.assertEqual("Areguá", get_city(ASUNCION))

    def test_no_city_in_the_address_is_an_empty_string(self):
        with mock_geocoder({"country": "Paraguay"}):
            self.assertEqual("", get_city(ASUNCION))

    def test_a_response_without_address_is_an_empty_string(self):
        with mock_geocoder(None):
            self.assertEqual("", get_city(ASUNCION))

    def test_no_result_at_all_is_an_empty_string(self):
        """``reverse()`` returns ``None`` when Nominatim finds nothing there."""
        with mock_geocoder() as geolocator:
            geolocator.return_value.reverse.return_value = None
            self.assertEqual("", get_city(ASUNCION))

    def test_a_failure_is_logged_and_returns_none(self):
        for error in (
            GeocoderUnavailable("read timeout=1"),
            GeocoderTimedOut("Service timed out"),
            OSError("Nominatim is down"),
        ):
            with self.subTest(error=error):
                with mock_geocoder(reverse_side_effect=error):
                    with self.assertLogs("core.geocoding", level="ERROR") as logs:
                        self.assertIsNone(get_city(ASUNCION))
                self.assertIn("Geolocator unavailable", logs.output[0])

    def test_an_unexpected_answer_counts_as_a_failure(self):
        with mock_geocoder() as geolocator:
            geolocator.return_value.reverse.return_value = mock.Mock(raw=None)
            with self.assertLogs("core.geocoding", level="ERROR"):
                self.assertIsNone(get_city(ASUNCION))

    def test_a_malformed_address_counts_as_a_failure(self):
        for address in ("Asunción, Paraguay", ["Asunción"]):
            with self.subTest(address=address):
                with mock_geocoder(address):
                    with self.assertLogs("core.geocoding", level="ERROR"):
                        self.assertIsNone(get_city(ASUNCION))

    def test_a_city_that_is_not_text_counts_as_a_failure(self):
        with mock_geocoder({"city": 123}):
            with self.assertLogs("core.geocoding", level="ERROR"):
                self.assertIsNone(get_city(ASUNCION))

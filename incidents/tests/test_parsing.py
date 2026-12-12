from unittest import mock

import requests
from django.test import SimpleTestCase
from django.utils import timezone

from incidents import parsing
from incidents.parsing import ShortLinkError, coordinates_in, parse_message, resolve_short_link


class CoordinatesTests(SimpleTestCase):
    def test_google_maps_formats(self):
        cases = {
            "https://maps.google.com/?q=-25.2867,-57.6470": (-25.2867, -57.647),
            "https://www.google.com/maps?q=-25.2867%2C-57.6470&z=17": (-25.2867, -57.647),
            "https://www.google.com/maps/@-25.2867,-57.6470,17z": (-25.2867, -57.647),
            "https://www.google.com/maps/place/Palma/@-25.28,-57.64,17z/data=!3d-25.2867!4d-57.6470": (-25.2867, -57.647),
            "https://www.google.com/maps/search/-25.2867,+-57.6470": (-25.2867, -57.647),
            "Está en -25.2867, -57.6470 frente al colegio": (-25.2867, -57.647),
        }
        for text, expected in cases.items():
            with self.subTest(text=text):
                self.assertEqual(expected, coordinates_in(text))

    def test_coordinates_outside_paraguay_are_ignored(self):
        self.assertIsNone(coordinates_in("https://maps.google.com/?q=-34.6037,-58.3816"))  # Buenos Aires
        self.assertIsNone(coordinates_in("40.4168, -3.7038"))

    def test_plain_numbers_are_not_coordinates(self):
        self.assertIsNone(coordinates_in("Casa 25, calle 57, a 2 cuadras"))


class ParseMessageTests(SimpleTestCase):
    def test_whatsapp_web_header_with_a_phone(self):
        text = "[18:42, 11/12/2026] +595 981 123456: Cayó un árbol sobre los cables https://maps.google.com/?q=-25.2867,-57.6470"
        result = parse_message(text, resolve_links=False)
        self.assertEqual("0981123456", result["reporter_phone"])
        self.assertEqual("", result["reporter_name"])
        local = timezone.localtime(result["reported_at"])
        self.assertEqual((2026, 12, 11, 18, 42), (local.year, local.month, local.day, local.hour, local.minute))
        self.assertEqual((-25.2867, -57.647), (result["lat"], result["lng"]))
        self.assertEqual(["tree", "wires"], result["kinds"])
        self.assertEqual("Cayó un árbol sobre los cables", result["description"])
        self.assertEqual([], result["warnings"])

    def test_header_with_a_name_and_twelve_hour_clock(self):
        result = parse_message("[6:05 p. m., 3/1/27] Ana Gómez: Se cayó una columna en la calle", resolve_links=False)
        self.assertEqual("Ana Gómez", result["reporter_name"])
        local = timezone.localtime(result["reported_at"])
        self.assertEqual((2027, 1, 3, 18, 5), (local.year, local.month, local.day, local.hour, local.minute))
        self.assertEqual(["pole"], result["kinds"])
        self.assertEqual("blocks_street", result["priority"])

    def test_phone_in_the_body(self):
        result = parse_message("Árbol caído en la vereda, llamar al 0971 555 444", resolve_links=False)
        self.assertEqual("0971555444", result["reporter_phone"])
        self.assertEqual("sidewalk", result["priority"])

    def test_missing_location_is_a_warning(self):
        result = parse_message("Cayó un árbol frente a la despensa San Juan", resolve_links=False)
        self.assertIsNone(result["lat"])
        self.assertIn("No encontré la ubicación", result["warnings"][0])

    def test_empty_text(self):
        self.assertEqual([], parse_message("")["kinds"])

    def test_short_links_are_resolved(self):
        with mock.patch.object(parsing, "resolve_short_link", return_value=(-25.3, -57.6)) as resolve:
            result = parse_message("Acá: https://maps.app.goo.gl/AbC123")
        resolve.assert_called_once_with("https://maps.app.goo.gl/AbC123")
        self.assertEqual((-25.3, -57.6), (result["lat"], result["lng"]))

    def test_unresolvable_short_link_is_a_warning(self):
        with mock.patch.object(parsing, "resolve_short_link", side_effect=ShortLinkError()):
            result = parse_message("https://maps.app.goo.gl/AbC123")
        self.assertEqual([ShortLinkError.message], result["warnings"])


def response(status=302, location=None, text=""):
    r = mock.Mock(status_code=status, text=text)
    r.headers = {"Location": location} if location else {}
    return r


@mock.patch.object(parsing, "_is_public_host", return_value=True)
class ResolveShortLinkTests(SimpleTestCase):
    def test_follows_redirects_to_the_coordinates(self, _):
        session = mock.Mock()
        session.get.side_effect = [
            response(location="https://www.google.com/maps/place/x/@-25.28,-57.64,17z/data=!3d-25.2867!4d-57.647"),
        ]
        self.assertEqual((-25.2867, -57.647), resolve_short_link("https://maps.app.goo.gl/AbC", session))
        self.assertEqual(1, session.get.call_count)
        self.assertFalse(session.get.call_args.kwargs["allow_redirects"])

    def test_refuses_a_hop_away_from_google(self, _):
        session = mock.Mock()
        session.get.side_effect = [response(location="https://evil.example.com/?q=-25.2,-57.6")]
        with self.assertRaises(parsing.NotGoogleError):
            resolve_short_link("https://maps.app.goo.gl/AbC", session)

    def test_refuses_lookalike_hosts(self, _):
        with self.assertRaises(ShortLinkError):
            resolve_short_link("https://maps.app.goo.gl.evil.com/AbC", mock.Mock())
        with self.assertRaises(ShortLinkError):
            resolve_short_link("http://maps.app.goo.gl/AbC", mock.Mock())
        with self.assertRaises(ShortLinkError):
            resolve_short_link("https://maps.app.goo.gl:8080/AbC", mock.Mock())
        with self.assertRaises(ShortLinkError):
            resolve_short_link("https://evil.google.com/AbC", mock.Mock())

    def test_consent_page_means_no_coordinates(self, _):
        session = mock.Mock()
        session.get.side_effect = [response(location="https://consent.google.com/m?continue=https://www.google.com/maps/place/x")]
        with self.assertRaises(parsing.ConsentPageError):
            resolve_short_link("https://maps.app.goo.gl/AbC", session)

    def test_destination_without_coordinates(self, _):
        session = mock.Mock()
        session.get.side_effect = [response(location="https://www.google.com/maps/place/Palma"), response(200, text="<html></html>")]
        with self.assertRaises(ShortLinkError) as raised:
            resolve_short_link("https://maps.app.goo.gl/AbC", session)
        self.assertIs(ShortLinkError, type(raised.exception))

    def test_too_many_redirects(self, _):
        session = mock.Mock()
        session.get.return_value = response(location="https://maps.app.goo.gl/Again")
        with self.assertRaises(parsing.TooManyRedirectsError):
            resolve_short_link("https://maps.app.goo.gl/AbC", session)

    def test_network_errors(self, _):
        session = mock.Mock()
        session.get.side_effect = requests.Timeout()
        with self.assertRaises(parsing.UnreachableError):
            resolve_short_link("https://maps.app.goo.gl/AbC", session)


class PrivateHostTests(SimpleTestCase):
    def test_private_addresses_are_refused(self):
        with mock.patch("socket.getaddrinfo", return_value=[(2, 1, 6, "", ("10.0.0.5", 443))]):
            with self.assertRaises(parsing.UnreachableError):
                resolve_short_link("https://maps.app.goo.gl/AbC", mock.Mock())

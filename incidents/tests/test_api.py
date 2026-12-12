from django.contrib.auth.models import Permission, User
from django.urls import reverse

from core.tests.helpers import make_help_request, mock_geocoder
from incidents.tests.helpers import ASUNCION, OperatorTestCase, make_incident, offset


class GeoAPITests(OperatorTestCase):
    url = reverse("incident-geo")

    def test_lists_the_open_reports_of_the_operators_organization(self):
        mine = make_incident(self.org, kinds=["tree", "wires"], reporter_phone="0981000111", raw_text="secreto")
        make_incident(self.org, status="resolved")
        make_incident(self.other_org)
        self.login()
        data = self.client.get(self.url).json()

        self.assertEqual([mine.pk], [f["properties"]["pk"] for f in data["features"]])
        properties = data["features"][0]["properties"]
        self.assertEqual(1.0, properties["weight"])
        self.assertNotIn("reporter_phone", properties)
        self.assertNotIn("0981000111", str(data))
        self.assertNotIn("secreto", str(data))
        self.assertEqual({"tree": 1, "wires": 1, "pole": 0}, data["summary"]["open_by_kind"])
        self.assertEqual(1, data["summary"]["resolved_today"])

    def test_filters(self):
        tree = make_incident(self.org, kinds=["tree"], priority="sidewalk")
        pole = make_incident(self.org, kinds=["pole"], priority="blocks_street", location=offset(ASUNCION, 5000))
        resolved = make_incident(self.org, kinds=["tree"], status="resolved")
        self.login()

        def ids(**params):
            return sorted(f["properties"]["pk"] for f in self.client.get(self.url, params).json()["features"])

        self.assertEqual([pole.pk], ids(kinds="pole,wires"))
        self.assertEqual([tree.pk], ids(priority="sidewalk"))
        self.assertEqual(sorted([tree.pk, pole.pk, resolved.pk]), ids(status="all"))
        self.assertEqual([resolved.pk], ids(status="resolved"))
        bbox = f"{ASUNCION.x - 0.01},{ASUNCION.y - 0.01},{ASUNCION.x + 0.01},{ASUNCION.y + 0.01}"
        self.assertEqual([tree.pk], ids(in_bbox=bbox))

    def test_anonymous_users_get_403(self):
        self.assertEqual(403, self.client.get(self.url).status_code)

    def test_logged_in_users_without_view_permission_get_403(self):
        """DRF's DjangoModelPermissions alone would let any logged-in user read."""
        self.client.force_login(User.objects.create_user("voluntario"))
        self.assertEqual(403, self.client.get(self.url).status_code)

    def test_view_permission_without_an_operator_profile_gets_403(self):
        user = User.objects.create_user("suelto")
        user.user_permissions.add(Permission.objects.get(codename="view_incident"))
        self.client.force_login(user)
        self.assertEqual(403, self.client.get(self.url).status_code)

    def test_writes_are_not_allowed(self):
        self.login()
        self.assertEqual(405, self.client.post(self.url, {}).status_code)


class DetailAPITests(OperatorTestCase):
    def test_includes_the_reporter_for_the_organization(self):
        incident = make_incident(self.org, reporter_phone="0981000111")
        self.login()
        data = self.client.get(reverse("incident-detail", args=[incident.pk])).json()
        self.assertEqual("0981000111", data["reporter_phone"])
        self.assertEqual("Árbol", data["kinds_display"])

    def test_other_organizations_reports_are_not_found(self):
        incident = make_incident(self.other_org)
        self.login()
        self.assertEqual(404, self.client.get(reverse("incident-detail", args=[incident.pk])).status_code)


class PublicAPITests(OperatorTestCase):
    def test_reports_do_not_show_up_in_the_public_api(self):
        with mock_geocoder({"city": "Asunción"}):
            help_request = make_help_request()
        make_incident(self.org)
        geo = self.client.get("/api/v1/helprequestsgeo/").json()
        self.assertEqual([help_request.pk], [f["properties"]["pk"] for f in geo["features"]])
        self.assertNotIn("incidents", self.client.get("/api/v1/").json())

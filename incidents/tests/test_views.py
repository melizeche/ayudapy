import csv
import io
import shutil
import tempfile
from datetime import timedelta
from unittest import mock

from django.contrib.auth.models import User
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone

from core.models import HelpRequest
from core.tests.helpers import make_image
from incidents.models import Incident
from incidents.tests.helpers import ASUNCION, OperatorTestCase, make_incident, make_operator, offset

MEDIA = tempfile.mkdtemp()


def form_data(**overrides):
    data = {
        "raw_text": "Cayó un árbol",
        "kinds": ["tree", "wires"],
        "priority": "blocks_street",
        "address": "Palma y Chile",
        "description": "Sobre los cables",
        "reporter_name": "Ana",
        "reporter_phone": "0981 111 222",
        "reported_at": "2026-12-11T18:42",
        "source": "whatsapp",
        "latitude": "-25.2637",
        "longitude": "-57.5759",
    }
    data.update(overrides)
    return data


@override_settings(MEDIA_ROOT=MEDIA)
class CreateViewTests(OperatorTestCase):
    url = reverse("incident-create")

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA, ignore_errors=True)

    def test_anonymous_visitors_go_to_the_login_page(self):
        response = self.client.get(self.url)
        self.assertEqual(302, response.status_code)
        self.assertIn("/accounts/login/", response["Location"])

    def test_users_without_the_permission_are_refused(self):
        self.client.force_login(User.objects.create_user("vecino"))
        self.assertEqual(302, self.client.get(self.url).status_code)

    def test_a_user_with_the_permission_but_no_organization_gets_403(self):
        user = User.objects.create_user("suelto")
        user.groups.add(self.operator.groups.first())
        self.client.force_login(user)
        self.assertEqual(403, self.client.get(self.url).status_code)

    def test_the_form_opens_centred_on_the_municipality(self):
        self.login()
        response = self.client.get(self.url)
        self.assertEqual(200, response.status_code)
        self.assertEqual({"center": [ASUNCION.y, ASUNCION.x], "zoom": 13}, response.context["map_settings"])

    def test_saving_a_report_with_photos(self):
        self.login()
        data = form_data(photos=[make_image("a.jpg"), make_image("b.png", fmt="PNG")])
        response = self.client.post(self.url, data)

        incident = Incident.objects.get()
        self.assertRedirects(response, reverse("incident-map") + f"#denuncia-{incident.pk}", fetch_redirect_response=False)
        self.assertEqual(self.org, incident.organization)
        self.assertEqual(self.operator, incident.created_by)
        self.assertEqual(["tree", "wires"], incident.kinds)
        self.assertEqual("0981111222", incident.reporter_phone)
        self.assertAlmostEqual(-25.2637, incident.location.y)
        self.assertEqual(18, timezone.localtime(incident.reported_at).hour)
        self.assertEqual(2, incident.photos.count())

    def test_save_and_load_another(self):
        self.login()
        response = self.client.post(self.url, form_data(another="1"))
        self.assertRedirects(response, self.url, fetch_redirect_response=False)

    def test_without_a_message_time_it_uses_now(self):
        self.login()
        self.client.post(self.url, form_data(reported_at=""))
        self.assertLess(timezone.now() - Incident.objects.get().reported_at, timedelta(minutes=1))

    def test_location_and_kinds_are_required(self):
        self.login()
        response = self.client.post(self.url, form_data(latitude="", kinds=[]))
        self.assertEqual(200, response.status_code)
        self.assertIn("latitude", response.context["form"].errors)
        self.assertIn("kinds", response.context["form"].errors)
        self.assertFalse(Incident.objects.exists())

    def test_location_outside_paraguay_is_refused(self):
        self.login()
        response = self.client.post(self.url, form_data(latitude="-34.6", longitude="-58.38"))
        self.assertIn("latitude", response.context["form"].errors)

    def test_operators_cannot_reach_help_requests_or_donation_centers(self):
        self.login()
        self.assertEqual(302, self.client.get(reverse("donation-form")).status_code)
        self.assertFalse(self.operator.has_perm("core.view_helprequest"))
        self.assertFalse(self.operator.has_perm("core.change_helprequest"))
        self.assertFalse(self.operator.has_perm("org.add_donationcenter"))


class ParseViewTests(OperatorTestCase):
    url = reverse("incident-parse")

    def test_returns_what_it_found(self):
        self.login()
        text = "[18:42, 11/12/2026] Ana: Cayó un árbol https://maps.google.com/?q=-25.2867,-57.6470"
        data = self.client.post(self.url, {"text": text}).json()
        self.assertEqual(-25.2867, data["lat"])
        self.assertEqual("Ana", data["reporter_name"])
        self.assertEqual("2026-12-11T18:42", data["reported_at"])

    def test_needs_the_permission_and_post(self):
        self.assertEqual(403, self.client.post(self.url, {"text": "x"}).status_code)
        self.login()
        self.assertEqual(405, self.client.get(self.url).status_code)


class DuplicateViewTests(OperatorTestCase):
    url = reverse("incident-duplicates")

    def ids(self, point=ASUNCION):
        self.login()
        response = self.client.get(self.url, {"lat": point.y, "lng": point.x})
        return [d["id"] for d in response.json()["duplicates"]]

    def test_finds_open_reports_nearby(self):
        near = make_incident(self.org, location=offset(ASUNCION, 30))
        make_incident(self.org, location=offset(ASUNCION, 80))
        make_incident(self.org, location=offset(ASUNCION, 10), status="resolved")
        make_incident(self.org, location=offset(ASUNCION, 10), reported_at=timezone.now() - timedelta(days=4))
        make_incident(self.other_org, location=ASUNCION)
        self.assertEqual([near.pk], self.ids())

    def test_needs_coordinates(self):
        self.login()
        self.assertEqual(400, self.client.get(self.url).status_code)


@override_settings(MEDIA_ROOT=MEDIA)
class MergeViewTests(OperatorTestCase):
    def test_adds_text_kinds_photos_and_raises_priority(self):
        incident = make_incident(self.org, kinds=["tree"], priority="sidewalk", raw_text="Primero")
        self.login()
        response = self.client.post(
            reverse("incident-merge", args=[incident.pk]),
            form_data(raw_text="Segundo", kinds=["wires"], priority="blocks_street", photos=[make_image()]),
        )
        self.assertRedirects(response, reverse("incident-create"), fetch_redirect_response=False)
        incident.refresh_from_db()
        self.assertEqual("Primero\n\nSegundo", incident.raw_text)
        self.assertEqual(["tree", "wires"], incident.kinds)
        self.assertEqual("blocks_street", incident.priority)
        self.assertEqual(1, incident.photos.count())
        self.assertEqual(1, Incident.objects.count())

    def test_a_lower_priority_does_not_lower_it(self):
        incident = make_incident(self.org, priority="blocks_street")
        self.login()
        self.client.post(reverse("incident-merge", args=[incident.pk]), {"priority": "sidewalk"})
        incident.refresh_from_db()
        self.assertEqual("blocks_street", incident.priority)

    def test_cannot_merge_into_another_organization(self):
        incident = make_incident(self.other_org)
        self.login()
        self.assertEqual(404, self.client.post(reverse("incident-merge", args=[incident.pk]), {}).status_code)


class StatusViewTests(OperatorTestCase):
    def test_changes_the_status(self):
        incident = make_incident(self.org)
        self.login()
        response = self.client.post(reverse("incident-status", args=[incident.pk]), {"status": "resolved"})
        self.assertEqual("Resuelta", response.json()["status_display"])
        incident.refresh_from_db()
        self.assertEqual("resolved", incident.status)
        self.assertIsNotNone(incident.resolved_at)

    def test_rejects_unknown_statuses(self):
        incident = make_incident(self.org)
        self.login()
        self.assertEqual(400, self.client.post(reverse("incident-status", args=[incident.pk]), {"status": "x"}).status_code)

    def test_other_organizations_reports_are_not_found(self):
        incident = make_incident(self.other_org)
        self.login()
        self.assertEqual(404, self.client.post(reverse("incident-status", args=[incident.pk]), {"status": "resolved"}).status_code)


class MapViewTests(OperatorTestCase):
    url = reverse("incident-map")

    def test_operators_see_the_map(self):
        self.login()
        response = self.client.get(self.url)
        self.assertEqual(200, response.status_code)
        self.assertContains(response, "leaflet-heat.js")

    def test_superusers_without_an_organization_see_it_too(self):
        self.client.force_login(User.objects.create_superuser("admin", password="x"))
        self.assertEqual(200, self.client.get(self.url).status_code)

    def test_anonymous_visitors_go_to_the_login_page(self):
        self.assertEqual(302, self.client.get(self.url).status_code)


class ExportViewTests(OperatorTestCase):
    def test_exports_the_filtered_reports_without_personal_data(self):
        resolved = make_incident(self.org, kinds=["tree", "pole"], reporter_phone="0981999888", status="resolved")
        make_incident(self.org, kinds=["tree"])
        make_incident(self.other_org)
        self.login()
        response = self.client.get(reverse("incident-export"), {"status": "all", "kinds": "pole"})
        content = response.content.decode("utf-8-sig")
        rows = list(csv.reader(io.StringIO(content)))
        self.assertEqual("Número", rows[0][0])
        self.assertEqual([str(resolved.pk)], [row[0] for row in rows[1:]])
        self.assertEqual("Árbol, Columna", rows[1][4])
        self.assertNotIn("0981999888", content)

    def test_accepts_the_filter_form_as_submitted(self):
        """The export button submits the filters form: kinds come repeated."""
        wires = make_incident(self.org, kinds=["wires"])
        pole = make_incident(self.org, kinds=["pole"])
        make_incident(self.org, kinds=["tree"])
        self.login()
        response = self.client.get(reverse("incident-export") + "?kinds=wires&kinds=pole&status=open&since=48h&priority=")
        rows = list(csv.reader(io.StringIO(response.content.decode("utf-8-sig"))))
        self.assertEqual(sorted([str(wires.pk), str(pole.pk)]), sorted(row[0] for row in rows[1:]))

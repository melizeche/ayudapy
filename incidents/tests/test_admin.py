from django.contrib.auth.models import User
from django.urls import reverse

from incidents.models import Incident
from incidents.tests.helpers import OperatorTestCase, make_incident


class IncidentAdminTests(OperatorTestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.operator.is_staff = True
        cls.operator.save()

    def test_operators_only_see_their_organizations_reports(self):
        mine = make_incident(self.org)
        theirs = make_incident(self.other_org)
        self.login()
        response = self.client.get(reverse("admin:incidents_incident_changelist"))
        self.assertEqual(200, response.status_code)
        ids = [incident.pk for incident in response.context["cl"].result_list]
        self.assertEqual([mine.pk], ids)
        self.assertEqual(302, self.client.get(reverse("admin:incidents_incident_change", args=[theirs.pk])).status_code)

    def test_the_admin_index_shows_only_reports(self):
        self.login()
        response = self.client.get(reverse("admin:index"))
        app_labels = [app["app_label"] for app in response.context["app_list"]]
        self.assertEqual(["incidents"], app_labels)

    def test_bulk_resolve_sets_resolved_at(self):
        incident = make_incident(self.org)
        self.login()
        self.client.post(reverse("admin:incidents_incident_changelist"), {
            "action": "mark_resolved", "_selected_action": [incident.pk],
        })
        incident.refresh_from_db()
        self.assertEqual("resolved", incident.status)
        self.assertIsNotNone(incident.resolved_at)

    def test_csv_export_action(self):
        incident = make_incident(self.org)
        self.login()
        response = self.client.post(reverse("admin:incidents_incident_changelist"), {
            "action": "export_csv", "_selected_action": [incident.pk],
        })
        self.assertEqual("text/csv; charset=utf-8", response["Content-Type"])
        self.assertIn(str(incident.pk), response.content.decode("utf-8-sig"))

    def test_operator_profile_inline_on_users(self):
        self.client.force_login(User.objects.create_superuser("admin", password="x"))
        response = self.client.get(reverse("admin:auth_user_change", args=[self.operator.pk]))
        self.assertContains(response, "operator_profile")


class GroupTests(OperatorTestCase):
    def test_groups_only_grant_report_permissions(self):
        from django.contrib.auth.models import Group

        for name in ("Operadores de denuncias", "Coordinadores de denuncias"):
            labels = set(Group.objects.get(name=name).permissions.values_list("content_type__app_label", flat=True))
            self.assertEqual({"incidents"}, labels)
        coordinators = Group.objects.get(name="Coordinadores de denuncias")
        self.assertTrue(coordinators.permissions.filter(codename="assign_incident").exists())

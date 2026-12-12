from datetime import timedelta
from unittest import mock

from django.core.exceptions import ValidationError
from django.utils import timezone

from incidents.models import Incident
from incidents.tests.helpers import OperatorTestCase, make_incident


class IncidentModelTests(OperatorTestCase):
    def test_city_comes_from_the_organization_without_geocoding(self):
        with mock.patch("geopy.geocoders.Nominatim") as nominatim:
            incident = make_incident(self.org)
        nominatim.assert_not_called()
        self.assertEqual("Asunción", incident.city)
        self.assertEqual("Asuncion", incident.city_code)

    def test_resolved_at_follows_the_status(self):
        incident = make_incident(self.org)
        self.assertIsNone(incident.resolved_at)
        incident.status = "resolved"
        incident.save()
        self.assertIsNotNone(incident.resolved_at)
        incident.status = "in_progress"
        incident.save()
        self.assertIsNone(incident.resolved_at)

    def test_resolved_at_is_saved_with_update_fields(self):
        incident = make_incident(self.org)
        incident.status = "resolved"
        incident.save(update_fields=["status"])
        incident.refresh_from_db()
        self.assertIsNotNone(incident.resolved_at)

    def test_one_phone_can_have_several_open_reports(self):
        first = make_incident(self.org, reporter_phone="0981 123 456")
        second = make_incident(self.org, reporter_phone="0981123456")
        self.assertEqual("0981123456", first.reporter_phone)
        self.assertEqual(2, Incident.objects.filter(reporter_phone="0981123456", status="new").count())
        self.assertTrue(second.is_open)

    def test_kinds_are_required(self):
        incident = Incident(organization=self.org, kinds=[], location=make_incident(self.org).location)
        with self.assertRaises(ValidationError):
            incident.full_clean()

    def test_wires_or_poles_weigh_the_most(self):
        self.assertEqual(0.4, Incident(kinds=["tree"], priority="sidewalk").weight)
        self.assertEqual(1.0, Incident(kinds=["tree", "wires"], priority="sidewalk").weight)
        self.assertEqual(1.0, Incident(kinds=["pole"], priority="other").weight)
        self.assertEqual(0.8, Incident(kinds=["tree"], priority="blocks_street").weight)

    def test_raise_priority_only_goes_up(self):
        incident = Incident(priority="sidewalk")
        self.assertTrue(incident.raise_priority("blocks_street"))
        self.assertFalse(incident.raise_priority("other"))
        self.assertEqual("blocks_street", incident.priority)

    def test_kinds_display(self):
        self.assertEqual("Árbol, Cables", Incident(kinds=["tree", "wires"]).kinds_display)

    def test_reporter_details_stay_out_of_the_history(self):
        incident = make_incident(self.org, reporter_name="Ana", reporter_phone="0981000111", raw_text="hola")
        incident.status = "verified"
        incident.save()
        history_fields = {f.name for f in incident.history.model._meta.get_fields()}
        self.assertNotIn("reporter_phone", history_fields)
        self.assertNotIn("reporter_name", history_fields)
        self.assertNotIn("raw_text", history_fields)
        self.assertEqual(2, incident.history.count())

    def test_kinds_filter_by_overlap(self):
        make_incident(self.org, kinds=["tree"])
        both = make_incident(self.org, kinds=["tree", "wires"])
        self.assertEqual([both], list(Incident.objects.filter(kinds__overlap=["wires", "pole"])))

    def test_default_reported_at_is_now(self):
        incident = make_incident(self.org)
        self.assertLess(timezone.now() - incident.reported_at, timedelta(minutes=1))

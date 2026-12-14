"""Tests for the ``org`` models (donation centers, volunteers, pools)."""
from django.contrib.auth.models import User
from django.test import TestCase

from core.tests.helpers import ASUNCION, mock_geocoder
from org.models import DonationCenter, Organization, Pool, Profile


class OrganizationTests(TestCase):
    def test_str_is_the_name(self):
        self.assertEqual("Cruz Roja", str(Organization.objects.create(name="Cruz Roja")))


class DonationCenterTests(TestCase):
    def make(self, **kwargs):
        kwargs.setdefault("name", "Centro de acopio")
        kwargs.setdefault("phone", "0981 123 456")
        kwargs.setdefault("address", "Calle Palma 123")
        kwargs.setdefault("location", ASUNCION)
        return DonationCenter.objects.create(**kwargs)

    def test_city_is_resolved_on_save(self):
        with mock_geocoder({"city": "Asunción"}):
            center = self.make()
        self.assertEqual("Asunción", center.city)
        self.assertEqual("Asuncion", center.city_code)

    def test_spaces_are_stripped_from_the_phone_number(self):
        with mock_geocoder({"city": "Asunción"}):
            center = self.make(phone="0981 123 456")
        self.assertEqual("0981123456", center.phone)

    def test_str_includes_the_id_name_and_city(self):
        with mock_geocoder({"city": "Asunción"}):
            center = self.make(name="Centro de acopio")
        self.assertEqual(f"<Centro #{center.id} - Centro de acopio> - Asunción", str(center))

    def test_history_is_recorded(self):
        with mock_geocoder({"city": "Asunción"}):
            center = self.make(name="Original")
            center.name = "Editado"
            center.save()
        self.assertEqual(2, center.history.count())

    def test_can_be_created_through_the_default_manager(self):
        """``objects.create()`` passes ``force_insert``; ``save()`` must accept it."""
        with mock_geocoder({"city": "Asunción"}):
            center = DonationCenter.objects.create(
                name="Centro de acopio",
                phone="0981123456",
                address="Calle Palma 123",
                location=ASUNCION,
            )
        self.assertIsNotNone(center.pk)

    def test_save_forwards_its_arguments_to_django(self):
        with mock_geocoder({"city": "Asunción"}):
            center = self.make(name="Original")
            center.name = "Editado"
            center.save(update_fields=["name", "city", "city_code"])

        center.refresh_from_db()
        self.assertEqual("Editado", center.name)

    def test_can_be_saved_without_a_phone_number(self):
        """``phone`` is optional on the model and on the form."""
        with mock_geocoder({"city": "Asunción"}):
            center = self.make(phone=None)

        self.assertIsNone(center.phone)
        self.assertEqual("Asunción", center.city)

    def test_an_empty_phone_number_is_left_alone(self):
        with mock_geocoder({"city": "Asunción"}):
            center = self.make(phone="")
        self.assertEqual("", center.phone)


class ProfileTests(TestCase):
    def make(self, **kwargs):
        kwargs.setdefault("user", User.objects.create_user("voluntario", password="secret"))
        kwargs.setdefault("name", "Ana Giménez")
        kwargs.setdefault("phone", "0981123456")
        kwargs.setdefault("location", ASUNCION)
        kwargs.setdefault("department", 0)
        kwargs.setdefault("address", "Calle Palma 123")
        return Profile.objects.create(**kwargs)

    def test_city_is_resolved_on_save(self):
        with mock_geocoder({"city": "Asunción"}):
            profile = self.make()
        self.assertEqual("Asunción", profile.city)
        self.assertEqual("Asuncion", profile.city_code)

    def test_str_is_the_volunteer_name(self):
        with mock_geocoder({"city": "Asunción"}):
            self.assertEqual("Ana Giménez", str(self.make()))


class PoolTests(TestCase):
    def make(self, **kwargs):
        kwargs.setdefault("name", "Carlos Benítez")
        kwargs.setdefault("phone", "0981 123 456")
        kwargs.setdefault("location", ASUNCION)
        kwargs.setdefault("address", "Calle Palma 123")
        return Pool.objects.create(**kwargs)

    def test_inherits_the_geocoding_behaviour_of_base_resource(self):
        with mock_geocoder({"city": "Asunción"}):
            pool = self.make()
        self.assertEqual("Asunción", pool.city)
        self.assertEqual("Asuncion", pool.city_code)
        self.assertEqual("0981123456", pool.phone)

    def test_str_includes_the_id_name_and_city(self):
        with mock_geocoder({"city": "Asunción"}):
            pool = self.make(name="Carlos Benítez")
        self.assertEqual(f"<Piscina #{pool.id} - Carlos Benítez> - Asunción", str(pool))

    def test_can_be_created_through_the_default_manager(self):
        with mock_geocoder({"city": "Asunción"}):
            pool = Pool.objects.create(
                name="Carlos Benítez",
                phone="0981123456",
                address="Calle Palma 123",
                location=ASUNCION,
            )
        self.assertIsNotNone(pool.pk)

    def test_save_forwards_its_arguments_to_django(self):
        with mock_geocoder({"city": "Asunción"}):
            pool = self.make(name="Original")
            pool.name = "Editado"
            pool.save(update_fields=["name", "city", "city_code"])

        pool.refresh_from_db()
        self.assertEqual("Editado", pool.name)

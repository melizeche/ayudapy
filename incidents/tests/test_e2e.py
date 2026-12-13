"""A real browser loads a report the way an operator does, then sees it on the map.

Needs Playwright and Chromium, like core/tests/test_e2e.py. Run only these with::

    python manage.py test --tag=e2e
"""
import os
import re
import shutil
import tempfile
from datetime import timedelta
from unittest import skipUnless

from django.conf import settings
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.db import connections
from django.test import override_settings, tag
from django.utils import timezone

from core.tests.helpers import make_image
from core.tests.test_e2e import BLANK_TILE, sync_playwright
from incidents.models import Incident
from incidents.tests.helpers import make_incident, make_operator, make_organization

if sync_playwright:
    from playwright.sync_api import expect

MEDIA = tempfile.mkdtemp()
# Sent an hour ago, so it stays inside the map's default "last 48 hours" filter.
SENT = timezone.localtime() - timedelta(hours=1)
MESSAGE = (
    f"[{SENT:%H:%M}, {SENT.day}/{SENT.month}/{SENT.year}] +595 981 123456: "
    "Cayó un árbol sobre los cables, corta la calle "
    "https://maps.google.com/?q=-25.2637,-57.5759"
)


@tag("e2e")
@skipUnless(sync_playwright, "Playwright is not installed (see requirements-dev.txt)")
@override_settings(PIPELINE={**settings.PIPELINE, "PIPELINE_ENABLED": False}, MEDIA_ROOT=MEDIA)
class OperatorJourneyTests(StaticLiveServerTestCase):
    serialized_rollback = True

    @classmethod
    def setUpClass(cls):
        os.environ["DJANGO_ALLOW_ASYNC_UNSAFE"] = "true"
        super().setUpClass()
        serialized = {
            alias: connections[alias]._test_serialized_contents
            for alias in connections
            if hasattr(connections[alias], "_test_serialized_contents")
        }
        cls.playwright = sync_playwright().start()
        for alias, contents in serialized.items():
            connections[alias]._test_serialized_contents = contents
        cls.browser = cls.playwright.chromium.launch()

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.playwright.stop()
        super().tearDownClass()
        os.environ.pop("DJANGO_ALLOW_ASYNC_UNSAFE", None)
        shutil.rmtree(MEDIA, ignore_errors=True)

    def setUp(self):
        super().setUp()
        self.org = make_organization()
        self.operator = make_operator(self.org)
        self.client.force_login(self.operator)

        self.context = self.browser.new_context(locale="es-PY", viewport={"width": 1280, "height": 900})
        self.addCleanup(self.context.close)
        self.context.add_cookies([{
            "name": settings.SESSION_COOKIE_NAME,
            "value": self.client.cookies[settings.SESSION_COOKIE_NAME].value,
            "url": self.live_server_url,
        }])
        self.context.route(
            re.compile(r"https://([a-z]\.)?tile\.openstreetmap\.org/.*"),
            lambda route: route.fulfill(body=BLANK_TILE, content_type="image/png"),
        )
        self.context.route(re.compile(r"https://www\.(googletagmanager|google-analytics)\.com/.*"), lambda r: r.abort())
        self.context.route(re.compile(r"https://geo\.cabu\.dev/.*"), lambda r: r.abort())
        self.page = self.context.new_page()
        self.page.set_default_timeout(15_000)
        self.js_errors = []
        self.page.on("pageerror", lambda error: self.js_errors.append(str(error)))

    def url(self, path):
        return f"{self.live_server_url}{path}"

    def test_paste_a_message_save_it_and_resolve_it_on_the_map(self):
        page = self.page
        page.goto(self.url("/denuncias/nueva"))
        page.fill("#id_raw_text", MESSAGE)

        # The pasted message fills the form and drops the pin.
        expect(page.locator("#id_reporter_phone")).to_have_value("0981123456")
        expect(page.locator("#id_latitude")).to_have_value("-25.263700")
        expect(page.locator("input[name=kinds][value=tree]")).to_be_checked()
        expect(page.locator("input[name=kinds][value=wires]")).to_be_checked()
        expect(page.locator("#id_priority")).to_have_value("blocks_street")
        expect(page.locator("#incident-map .leaflet-marker-icon")).to_have_count(1)

        photo = make_image()
        page.set_input_files("#id_photos", files=[{"name": "foto.jpg", "mimeType": "image/jpeg", "buffer": photo.read()}])
        expect(page.locator("#photo-list img")).to_have_count(1)

        page.get_by_role("button", name="Guardar", exact=True).click()
        page.wait_for_url(re.compile(r"/denuncias/\?.*#denuncia-\d+$|/denuncias/#denuncia-\d+$"))
        incident = Incident.objects.get()
        self.assertEqual(["tree", "wires"], incident.kinds)
        self.assertEqual(1, incident.photos.count())

        # The map opens the new report's popup.
        popup = page.locator(".leaflet-popup-content")
        expect(popup).to_contain_text(f"#{incident.pk}")
        expect(popup).to_contain_text("0981123456")
        expect(page.locator("[data-count=wires]")).to_have_text("1")
        expect(page.locator("#incident-list")).to_contain_text(f"#{incident.pk}")

        with page.expect_response(lambda r: "/api/v1/incidents/geo" in r.url) as reload:
            popup.get_by_label("Cambiar estado").select_option("resolved")
        self.assertEqual([], reload.value.json()["features"])
        incident.refresh_from_db()
        self.assertEqual("resolved", incident.status)
        self.assertEqual([], self.js_errors)

    def test_a_second_report_of_the_same_tree_is_merged(self):
        first = make_incident(self.org, kinds=["tree"], priority="sidewalk")
        page = self.page
        page.goto(self.url("/denuncias/nueva"))
        page.fill("#id_raw_text", MESSAGE)

        duplicates = page.locator("#duplicates")
        expect(duplicates).to_be_visible()
        expect(duplicates).to_contain_text(f"#{first.pk}")
        duplicates.get_by_role("button", name="Es la misma").click()

        expect(page.get_by_text(f"Se sumó a la denuncia #{first.pk}")).to_be_visible()
        first.refresh_from_db()
        self.assertEqual(1, Incident.objects.count())
        self.assertEqual(["tree", "wires"], first.kinds)
        self.assertEqual("blocks_street", first.priority)
        self.assertEqual([], self.js_errors)

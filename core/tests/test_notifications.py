"""Tests for the Telegram notification sent when a help request is created."""
import threading
from unittest import mock

import requests
from django.test import SimpleTestCase, override_settings
from django.urls import reverse

from core.models import HelpRequest
from core.notifications import notify_new_help_request, send_message
from core.tests.helpers import GeocodedTestCase
from core.tests.test_forms import form_data

TOKEN = "123:secreto"
telegram_configured = override_settings(TELEGRAM_BOT_TOKEN=TOKEN, TELEGRAM_CHAT_ID="-10042")


class InlineThread(threading.Thread):
    """Runs its target on ``start()``, so tests can check the result right away."""

    def start(self):
        self.run()


def mock_post(**kwargs):
    return mock.patch("core.notifications.requests.post", **kwargs)


def unsaved_request(**kwargs):
    defaults = dict(pk=7, title="Necesito agua", city="Luque", name="Juan Pérez", phone="0981123456")
    return HelpRequest(**{**defaults, **kwargs})


class SendMessageTests(SimpleTestCase):
    def test_posts_the_text_to_the_chat(self):
        with mock_post() as post:
            send_message(TOKEN, "-10042", "Hola", 7)

        post.assert_called_once()
        self.assertEqual(f"https://api.telegram.org/bot{TOKEN}/sendMessage", post.call_args.args[0])
        self.assertEqual("-10042", post.call_args.kwargs["json"]["chat_id"])
        self.assertEqual("Hola", post.call_args.kwargs["json"]["text"])
        self.assertIsNotNone(post.call_args.kwargs["timeout"])

    def test_a_network_error_is_logged_without_the_token(self):
        error = requests.ConnectionError(f"Max retries exceeded with url: /bot{TOKEN}/sendMessage")
        with mock_post(side_effect=error), self.assertLogs("core.notifications", "ERROR") as logs:
            send_message(TOKEN, "-10042", "Hola", 7)
        self.assertNotIn(TOKEN, "".join(logs.output))
        self.assertIn("request 7", logs.output[0])

    def test_a_rejected_message_is_logged_with_the_reason(self):
        body = '{"ok":false,"error_code":400,"description":"Bad Request: chat not found"}'
        rejected = mock.Mock(ok=False, status_code=400, text=body)
        with mock_post(return_value=rejected), self.assertLogs("core.notifications", "ERROR") as logs:
            send_message(TOKEN, "-10042", "Hola", 7)
        for expected in ("request 7", "HTTP 400", "chat not found"):
            self.assertIn(expected, logs.output[0])


@telegram_configured
@mock.patch("core.notifications.Thread", InlineThread)
class NotifyNewHelpRequestTests(SimpleTestCase):
    def test_sends_title_city_and_link(self):
        with mock_post() as post:
            notify_new_help_request(unsaved_request())
        self.assertEqual(
            "🆘 Nuevo pedido: Necesito agua\n📍 Luque\nhttps://ayudapy.org/pedidos/7",
            post.call_args.kwargs["json"]["text"],
        )

    def test_omits_the_city_when_it_is_unknown(self):
        with mock_post() as post:
            notify_new_help_request(unsaved_request(city=""))
        self.assertNotIn("📍", post.call_args.kwargs["json"]["text"])

    def test_does_nothing_unless_fully_configured(self):
        for missing in ("TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID"):
            with self.subTest(missing=missing), override_settings(**{missing: ""}), mock_post() as post:
                notify_new_help_request(unsaved_request())
                post.assert_not_called()


@telegram_configured
class RequestFormNotificationTests(GeocodedTestCase):
    @mock.patch("core.notifications.Thread", InlineThread)
    def test_creating_a_request_sends_one_notification(self):
        with mock_post() as post:
            self.client.post(reverse("request-form"), form_data())

        post.assert_called_once()
        self.assertIn(f"/pedidos/{HelpRequest.objects.get().pk}", post.call_args.kwargs["json"]["text"])

    @mock.patch("core.notifications.Thread", InlineThread)
    def test_an_invalid_form_sends_nothing(self):
        with mock_post() as post:
            self.client.post(reverse("request-form"), form_data(title=""))
        post.assert_not_called()

    def test_the_response_does_not_wait_for_telegram(self):
        release, finished = threading.Event(), threading.Event()

        def slow_post(*args, **kwargs):
            release.wait(5)
            finished.set()
            return mock.Mock(ok=True)

        with mock_post(side_effect=slow_post):
            response = self.client.post(reverse("request-form"), form_data())
            answered_first = not finished.is_set()
            release.set()
            self.assertTrue(finished.wait(5), "the notification was never sent")

        self.assertEqual(302, response.status_code)
        self.assertTrue(answered_first, "the response waited for Telegram")

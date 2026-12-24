"""Tests for the Telegram digest of new help requests."""
from io import StringIO
from unittest import mock

import requests
from django.core.management import CommandError, call_command
from django.db import connection
from django.test import SimpleTestCase, TransactionTestCase, override_settings
from django.urls import reverse

from core.models import HelpRequest
from core.notifications import (
    DIGEST_LOCK_ID,
    MAX_LENGTH,
    DigestAlreadyRunning,
    TelegramError,
    digest_text,
    send_digest,
    send_message,
)
from core.tests.helpers import GeocodedTestCase, make_help_request, mock_geocoder
from core.tests.test_forms import form_data

TOKEN = "123:secreto"
telegram_configured = override_settings(TELEGRAM_BOT_TOKEN=TOKEN, TELEGRAM_CHAT_ID="-10042")


def mock_post(**kwargs):
    kwargs.setdefault("return_value", mock.Mock(ok=True))
    return mock.patch("core.notifications.requests.post", **kwargs)


def unsaved_request(**kwargs):
    defaults = dict(pk=7, title="Necesito agua", city="Luque", name="Juan Pérez", phone="0981123456")
    return HelpRequest(**{**defaults, **kwargs})


def sent_text(post):
    return post.call_args.kwargs["json"]["text"]


def other_connection():
    """A second database session, like another process would have."""
    other = connection.copy()
    other.ensure_connection()
    return other


class SendMessageTests(SimpleTestCase):
    def test_posts_the_text_to_the_chat(self):
        with mock_post() as post:
            send_message(TOKEN, "-10042", "Hola")

        post.assert_called_once()
        self.assertEqual(f"https://api.telegram.org/bot{TOKEN}/sendMessage", post.call_args.args[0])
        self.assertEqual("-10042", post.call_args.kwargs["json"]["chat_id"])
        self.assertEqual("Hola", sent_text(post))
        self.assertIsNotNone(post.call_args.kwargs["timeout"])

    def test_a_network_error_is_raised_without_the_token(self):
        error = requests.ConnectionError(f"Max retries exceeded with url: /bot{TOKEN}/sendMessage")
        with mock_post(side_effect=error), self.assertRaises(TelegramError) as raised:
            send_message(TOKEN, "-10042", "Hola")
        self.assertNotIn(TOKEN, str(raised.exception))
        self.assertIsNone(raised.exception.__cause__)

    def test_a_rejected_message_is_raised_with_the_reason(self):
        body = '{"ok":false,"error_code":400,"description":"Bad Request: chat not found"}'
        rejected = mock.Mock(ok=False, status_code=400, text=body)
        with mock_post(return_value=rejected), self.assertRaises(TelegramError) as raised:
            send_message(TOKEN, "-10042", "Hola")
        for expected in ("HTTP 400", "chat not found"):
            self.assertIn(expected, str(raised.exception))


class DigestTextTests(SimpleTestCase):
    def test_one_request(self):
        self.assertEqual(
            "🆘 1 pedido nuevo\n\n• Necesito agua (📍 Luque)\nhttps://ayudapy.org/pedidos/7",
            digest_text([unsaved_request()]),
        )

    def test_several_requests_in_order(self):
        text = digest_text([unsaved_request(pk=7), unsaved_request(pk=9, title="Necesito víveres", city="")])
        self.assertTrue(text.startswith("🆘 2 pedidos nuevos\n\n"))
        self.assertLess(text.index("/pedidos/7"), text.index("/pedidos/9"))
        self.assertIn("• Necesito víveres\nhttps://ayudapy.org/pedidos/9", text)

    def test_lists_at_most_twenty(self):
        text = digest_text([unsaved_request(pk=pk) for pk in range(1, 26)])
        self.assertEqual(20, text.count("• "))
        self.assertIn("/pedidos/20\n", text)
        self.assertNotIn("/pedidos/21", text)
        self.assertTrue(text.endswith("…y 5 más en https://ayudapy.org/pedidos"))

    def test_no_room_is_kept_for_a_footer_it_will_not_need(self):
        requests_ = [unsaved_request(pk=pk, title="x" * 158) for pk in range(1, 21)]
        text = digest_text(requests_)
        self.assertEqual(20, text.count("• "))
        self.assertNotIn("más en", text)
        self.assertLessEqual(len(text), MAX_LENGTH)

    def test_stays_within_the_telegram_limit(self):
        text = digest_text([unsaved_request(pk=pk, title="x" * 200, city="y" * 50) for pk in range(1, 21)])
        self.assertLessEqual(len(text), MAX_LENGTH)
        self.assertRegex(text, r"…y \d+ más en https://ayudapy.org/pedidos$")


@telegram_configured
class SendDigestTests(GeocodedTestCase):
    def test_sends_one_message_with_the_pending_requests(self):
        first, second = make_help_request(title="Agua"), make_help_request(title="Víveres")
        with mock_post() as post:
            self.assertEqual(2, send_digest())

        post.assert_called_once()
        self.assertIn("🆘 2 pedidos nuevos", sent_text(post))
        for help_request in (first, second):
            self.assertIn(f"/pedidos/{help_request.pk}", sent_text(post))

    def test_marks_them_so_the_next_run_sends_nothing(self):
        make_help_request()
        with mock_post():
            send_digest()
        self.assertFalse(HelpRequest.objects.filter(notified_at__isnull=True).exists())

        with mock_post() as post:
            self.assertEqual(0, send_digest())
        post.assert_not_called()

    def test_only_announces_active_requests(self):
        inactive = make_help_request(title="Inactivo")
        resolved = make_help_request(title="Resuelto")
        HelpRequest.objects.filter(pk=inactive.pk).update(active=False)
        HelpRequest.objects.filter(pk=resolved.pk).update(resolved=True)
        active = make_help_request(title="Activo")

        with mock_post() as post:
            self.assertEqual(1, send_digest())

        self.assertIn(f"/pedidos/{active.pk}", sent_text(post))
        self.assertNotIn("Inactivo", sent_text(post))
        self.assertNotIn("Resuelto", sent_text(post))
        # Left out for good, even if they become active again later
        self.assertFalse(HelpRequest.objects.filter(notified_at__isnull=True).exists())

    def test_a_repeated_phone_only_announces_the_latest_request(self):
        make_help_request(phone="0981000001", title="Primero")
        make_help_request(phone="0981000001", title="Segundo")
        with mock_post() as post:
            self.assertEqual(1, send_digest())
        self.assertIn("Segundo", sent_text(post))
        self.assertNotIn("Primero", sent_text(post))

    def test_sends_nothing_when_no_pending_request_is_active(self):
        inactive = make_help_request()
        HelpRequest.objects.filter(pk=inactive.pk).update(active=False)
        with mock_post() as post:
            self.assertEqual(0, send_digest())
        post.assert_not_called()

    def test_a_failure_keeps_the_requests_pending(self):
        make_help_request()
        with mock_post(side_effect=requests.ConnectionError()), self.assertRaises(TelegramError):
            send_digest()
        self.assertTrue(HelpRequest.objects.filter(notified_at__isnull=True).exists())

        with mock_post() as post:
            self.assertEqual(1, send_digest())

    def test_a_save_from_an_instance_loaded_before_the_digest_keeps_it_announced(self):
        help_request = make_help_request()
        stale = HelpRequest.objects.get(pk=help_request.pk)  # as when someone votes
        with mock_post():
            send_digest()

        stale.upvotes += 1
        stale.save()

        help_request.refresh_from_db()
        self.assertEqual(1, help_request.upvotes)
        self.assertIsNotNone(help_request.notified_at)
        with mock_post() as post:
            self.assertEqual(0, send_digest())
        post.assert_not_called()

    def test_a_run_already_in_progress_is_not_repeated(self):
        make_help_request()
        other = other_connection()
        try:
            with other.cursor() as cursor:
                cursor.execute("SELECT pg_advisory_lock(%s)", [DIGEST_LOCK_ID])
            with mock_post() as post, self.assertRaises(DigestAlreadyRunning):
                send_digest()
            post.assert_not_called()
        finally:
            other.close()  # which releases its lock

        with mock_post():
            self.assertEqual(1, send_digest())

    def test_does_nothing_unless_fully_configured(self):
        make_help_request()
        for missing in ("TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID"):
            with self.subTest(missing=missing), override_settings(**{missing: ""}), mock_post() as post:
                self.assertEqual(0, send_digest())
                post.assert_not_called()
        self.assertTrue(HelpRequest.objects.filter(notified_at__isnull=True).exists())


@telegram_configured
class RequestFormTests(GeocodedTestCase):
    def test_creating_a_request_sends_nothing_right_away(self):
        with mock_post() as post:
            self.client.post(reverse("request-form"), form_data())
        post.assert_not_called()

        help_request = HelpRequest.objects.get()
        self.assertIsNone(help_request.notified_at)
        with mock_post() as post:
            send_digest()
        self.assertIn(f"/pedidos/{help_request.pk}", sent_text(post))


@telegram_configured
class SendTelegramDigestCommandTests(GeocodedTestCase):
    def test_reports_how_many_requests_it_announced(self):
        make_help_request()
        out = StringIO()
        with mock_post():
            call_command("send_telegram_digest", stdout=out)
        self.assertIn("Requests announced: 1", out.getvalue())

    def test_fails_when_telegram_does_not_take_the_message(self):
        make_help_request()
        with mock_post(return_value=mock.Mock(ok=False, status_code=502, text="Bad Gateway")):
            with self.assertRaisesMessage(CommandError, "HTTP 502"):
                call_command("send_telegram_digest", stdout=StringIO())

    @override_settings(TELEGRAM_CHAT_ID="")
    def test_says_so_when_telegram_is_not_configured(self):
        out = StringIO()
        with mock_post() as post:
            call_command("send_telegram_digest", stdout=out)
        post.assert_not_called()
        self.assertIn("nothing sent", out.getvalue())


@telegram_configured
class DigestLockingTests(TransactionTestCase):
    # Restore the data from migrations, such as the categories, for the tests that run next
    serialized_rollback = True

    def test_requests_can_be_updated_while_waiting_for_telegram(self):
        with mock_geocoder({"city": "Asunción"}):
            help_request = make_help_request()
        other = other_connection()

        def post_while_another_session_votes(*args, **kwargs):
            with other.cursor() as cursor:
                cursor.execute("SET lock_timeout = '1s'")
                cursor.execute("UPDATE core_helprequest SET upvotes = upvotes + 1 WHERE id = %s", [help_request.pk])
            return mock.Mock(ok=True)

        try:
            with mock_post(side_effect=post_while_another_session_votes):
                self.assertEqual(1, send_digest())
        finally:
            other.close()

        help_request.refresh_from_db()
        self.assertEqual(1, help_request.upvotes)
        self.assertIsNotNone(help_request.notified_at)

"""Telegram digest of new help requests.

Instead of one message per request, ``send_digest()`` sends a single message
with every request not announced yet. Cron runs it every half hour through
``./manage.py send_telegram_digest``.
"""
import logging

import requests
from django.conf import settings
from django.db import connection
from django.urls import reverse
from django.utils import timezone

from core.models import HelpRequest

logger = logging.getLogger(__name__)

SITE_URL = "https://ayudapy.org"
TIMEOUT = 10
# Telegram refuses messages over 4096 characters
MAX_LENGTH = 4096
MAX_LISTED = 20


# Any constant: it only has to differ from other advisory locks on the database
DIGEST_LOCK_ID = 0x41594450


class TelegramError(Exception):
    pass


class DigestAlreadyRunning(Exception):
    pass


def telegram_configured():
    return bool(settings.TELEGRAM_BOT_TOKEN and settings.TELEGRAM_CHAT_ID)


def send_digest():
    """Announce the active requests not announced yet, in one message.

    Every pending request is marked as handled once the message is sent,
    including those no longer active or already resolved, which are left out
    of the message. If Telegram fails, nothing is marked and the next run tries
    again. Returns how many requests the message announced.

    No row is locked while waiting for Telegram, so votes, edits and new
    requests go on as usual. An advisory lock keeps two runs from sending the
    same requests; a run that finds it taken raises ``DigestAlreadyRunning``.
    """
    if not telegram_configured():
        return 0

    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_try_advisory_lock(%s)", [DIGEST_LOCK_ID])
        if not cursor.fetchone()[0]:
            raise DigestAlreadyRunning("Another Telegram digest is being sent")
        try:
            return _send_pending()
        finally:
            cursor.execute("SELECT pg_advisory_unlock(%s)", [DIGEST_LOCK_ID])


def _send_pending():
    pending = list(
        HelpRequest.objects.filter(notified_at__isnull=True)
        .order_by("pk")
        .only("pk", "title", "city", "active", "resolved")
    )
    to_announce = [r for r in pending if r.active and not r.resolved]
    if to_announce:
        send_message(settings.TELEGRAM_BOT_TOKEN, settings.TELEGRAM_CHAT_ID, digest_text(to_announce))
    if pending:
        HelpRequest.objects.filter(pk__in=[r.pk for r in pending]).update(notified_at=timezone.now())
    return len(to_announce)


def digest_text(help_requests):
    total = len(help_requests)
    header = f"🆘 {total} pedido nuevo" if total == 1 else f"🆘 {total} pedidos nuevos"
    text = header
    listed = 0
    for help_request in help_requests[:MAX_LISTED]:
        entry = "\n\n• " + help_request.title
        if help_request.city:
            entry += f" (📍 {help_request.city})"
        entry += "\n" + SITE_URL + reverse("pedidos-detail", args=[help_request.pk])
        remaining = total - listed - 1
        footer = more_text(remaining) if remaining else ""
        if len(text) + len(entry) + len(footer) > MAX_LENGTH:
            break
        text += entry
        listed += 1
    if listed < total:
        text += more_text(total - listed)
    return text


def more_text(count):
    return f"\n\n…y {count} más en {SITE_URL}/pedidos"


def send_message(token, chat_id, text):
    """Send ``text`` to the chat. Raises ``TelegramError`` if it is not delivered."""
    try:
        response = requests.post(
            f"https://api.telegram.org/bot{token}/sendMessage",
            json={"chat_id": chat_id, "text": text, "disable_web_page_preview": True},
            timeout=TIMEOUT,
        )
    except requests.RequestException as e:
        # The full error includes the URL, and with it the bot token
        raise TelegramError(f"Telegram unavailable: {type(e).__name__}") from None
    if not response.ok:
        raise TelegramError(f"Telegram rejected the message: HTTP {response.status_code} {response.text[:300]}")

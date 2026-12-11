import logging
from threading import Thread

import requests
from django.conf import settings
from django.urls import reverse

logger = logging.getLogger(__name__)

SITE_URL = "https://ayudapy.org"
TIMEOUT = 3


def notify_new_help_request(help_request):
    """Announce a new request in the Telegram chat, if one is configured.

    The message is sent from a thread, so the caller does not wait for Telegram.
    """
    if not settings.TELEGRAM_BOT_TOKEN or not settings.TELEGRAM_CHAT_ID:
        return

    lines = [f"🆘 Nuevo pedido: {help_request.title}"]
    if help_request.city:
        lines.append(f"📍 {help_request.city}")
    lines.append(SITE_URL + reverse("pedidos-detail", args=[help_request.pk]))

    Thread(
        target=send_message,
        args=(settings.TELEGRAM_BOT_TOKEN, settings.TELEGRAM_CHAT_ID, "\n".join(lines), help_request.pk),
    ).start()


def send_message(token, chat_id, text, request_id):
    try:
        response = requests.post(
            f"https://api.telegram.org/bot{token}/sendMessage",
            json={"chat_id": chat_id, "text": text, "disable_web_page_preview": True},
            timeout=TIMEOUT,
        )
    except requests.RequestException as e:
        # The full error includes the URL, and with it the bot token
        logger.error(f"Telegram unavailable for request {request_id}: {type(e).__name__}")
        return
    if not response.ok:
        logger.error(
            f"Telegram rejected the notification of request {request_id}: "
            f"HTTP {response.status_code} {response.text[:300]}"
        )

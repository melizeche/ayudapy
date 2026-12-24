from django.core.management.base import BaseCommand, CommandError

from core.notifications import DigestAlreadyRunning, TelegramError, send_digest, telegram_configured


class Command(BaseCommand):
    help = "Send the Telegram chat one message with the active help requests not announced yet."

    def handle(self, *args, **options):
        if not telegram_configured():
            self.stdout.write("TELEGRAM_BOT_TOKEN or TELEGRAM_CHAT_ID is missing: nothing sent.")
            return
        try:
            sent = send_digest()
        except DigestAlreadyRunning as e:
            self.stdout.write(f"{e}: nothing sent.")
            return
        except TelegramError as e:
            # The requests stay pending, so the next run sends them
            raise CommandError(str(e))
        self.stdout.write(f"Requests announced: {sent}")

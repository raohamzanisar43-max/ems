from django.core.management.base import BaseCommand, CommandError

from apps.attendance import alerts
from apps.notifications import whatsapp


class Command(BaseCommand):
    help = "Alert HR, managers and employees about missing check-ins and check-outs. Run every minute."

    def add_arguments(self, parser):
        parser.add_argument("--test-whatsapp", action="store_true",
                            help="Only send a test message to the HR WhatsApp numbers.")

    def handle(self, *args, **options):
        if not options["test_whatsapp"]:
            alerts.run()
            return
        numbers = whatsapp.hr_numbers()
        if not whatsapp.is_configured() or not numbers:
            raise CommandError(
                "Fill in the WhatsApp card on the Settings page first (or the WHATSAPP_* variables).")
        for number in numbers:
            if not whatsapp.send_template(number, ["Test message", 0, "none"]):
                raise CommandError(f"Sending to ...{number[-4:]} failed; see the log above.")
            self.stdout.write(f"Meta accepted the message to ...{number[-4:]}.")

"""WhatsApp messages through Meta's WhatsApp Business Cloud API.

Messages the business starts must use a template approved by Meta, with exactly
the body variables shown here. For HR (template_name):

    EMS attendance alert: {{1}}. Total employees: {{2}}. Names: {{3}}. Please check EMS for details.

For an employee who has not checked out (employee_template_name):

    Hi {{1}}, you checked in at {{2}} today but have not checked out in EMS yet. Please check out before you leave.

Nothing is sent until HR/Admin fill in the WhatsApp card on the Settings page
(WhatsAppSettings) or the variables in ENV_NAMES are set on the server.
"""
import json
import logging
import os
import re
import urllib.error
import urllib.request

from .models import WhatsAppSettings

logger = logging.getLogger(__name__)

# Settings field -> environment variable used while that field is blank.
ENV_NAMES = {
    "phone_number_id": "WHATSAPP_PHONE_NUMBER_ID",
    "access_token": "WHATSAPP_ACCESS_TOKEN",
    "template_name": "WHATSAPP_TEMPLATE_NAME",
    "employee_template_name": "WHATSAPP_EMPLOYEE_TEMPLATE_NAME",
    "template_language": "WHATSAPP_TEMPLATE_LANGUAGE",
    "hr_numbers": "HR_WHATSAPP_NUMBERS",
}
DEFAULTS = {
    "template_name": "ems_attendance_alert",
    "employee_template_name": "ems_checkout_reminder",
    "template_language": "en",
}


class WhatsAppError(Exception):
    """The message was not accepted; the text says why, without the token."""


def config():
    saved = WhatsAppSettings.objects.filter(pk=1).first()
    return {
        field: getattr(saved, field, "") or os.getenv(env, "") or DEFAULTS.get(field, "")
        for field, env in ENV_NAMES.items()
    }


def normalize_number(raw):
    """International digits only; local Pakistani numbers get the 92 prefix."""
    digits = re.sub(r"\D", "", raw)
    if digits.startswith("00"):
        return digits[2:]
    if digits.startswith("0"):
        return "92" + digits[1:]
    if digits.startswith("920"):  # the employee form adds +92 even to 0300...
        return "92" + digits[3:]
    if len(digits) == 10 and digits.startswith("3"):
        return "92" + digits
    return digits


def split_numbers(text):
    numbers = (normalize_number(n) for n in text.split(","))
    return list(dict.fromkeys(n for n in numbers if n))


def hr_numbers():
    return split_numbers(config()["hr_numbers"])


def is_configured():
    values = config()
    return bool(values["phone_number_id"] and values["access_token"])


def is_complete(number):
    return 10 <= len(number) <= 15


def send_template(to, params, template="template_name"):
    """Send a template, given by its settings field. True once Meta has
    accepted the message."""
    try:
        send_or_raise(to, params, template)
    except WhatsAppError as error:
        logger.error("WhatsApp message not sent: %s", error)
        return False
    return True


def explain(body, token):
    """Meta's own reason from its error response."""
    try:
        error = json.loads(body)["error"]
        details = (error.get("error_data") or {}).get("details")
        reason = f"{error['message']} {details or ''}".strip()
    except (ValueError, KeyError, TypeError, AttributeError):
        reason = body
    # Meta repeats a malformed token in its message.
    return reason.replace(token, "[token]")[:500]


def send_or_raise(to, params, template="template_name"):
    values = config()
    version = os.getenv("WHATSAPP_API_VERSION", "v27.0")
    payload = {
        "messaging_product": "whatsapp",
        "recipient_type": "individual",
        "to": to,
        "type": "template",
        "template": {
            "name": values[template],
            "language": {"code": values["template_language"]},
            "components": [{
                "type": "body",
                # Keep every value on a single line.
                "parameters": [{"type": "text", "text": " ".join(str(p).split())} for p in params],
            }],
        },
    }
    request = urllib.request.Request(
        f"https://graph.facebook.com/{version}/{values['phone_number_id']}/messages",
        data=json.dumps(payload).encode(),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {values['access_token']}",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=15):
            pass  # any status outside 2xx raises
    except urllib.error.HTTPError as error:
        body = error.read().decode(errors="replace")
        raise WhatsAppError(f"{explain(body, values['access_token'])} (error {error.code})")
    except OSError as error:
        raise WhatsAppError(f"WhatsApp could not be reached: {error}")

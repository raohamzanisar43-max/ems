"""Check-in and check-out only from the office network.

HR/Admin set the office's public IPs and turn the rule on under Settings
(CompanyProfile). Nothing else in EMS depends on the network.
"""
import ipaddress
import re

from rest_framework.exceptions import PermissionDenied

from apps.users.models import CompanyProfile


def client_ip(request):
    # nginx appends the address it really saw as the last entry; anything before
    # that comes from the client and can be faked.
    forwarded = request.META.get("HTTP_X_FORWARDED_FOR", "")
    return forwarded.split(",")[-1].strip() or request.META.get("REMOTE_ADDR", "")


def parse_network(entry):
    """An IP, a range like 203.0.113.0/24, or a prefix like "203.0.113."."""
    if re.fullmatch(r"(\d{1,3}\.){1,3}", entry):
        octets = entry.count(".")
        entry = f"{entry}{'.'.join(['0'] * (4 - octets))}/{octets * 8}"
    return ipaddress.ip_network(entry, strict=False)


def split_entries(text):
    return [entry for entry in re.split(r"[,\s]+", text or "") if entry]


def is_allowed(ip, allowed):
    try:
        address = ipaddress.ip_address(ip)
    except ValueError:
        return False
    for entry in split_entries(allowed):
        try:
            if address in parse_network(entry):
                return True
        except ValueError:
            continue
    return False


def require_office_network(request):
    profile = CompanyProfile.objects.filter(pk=1).first()
    if not profile or not profile.wifi_restriction_enabled:
        return
    ip = client_ip(request)
    if not is_allowed(ip, profile.allowed_wifi_ips):
        raise PermissionDenied(
            f"Check in and check out only work on the office internet. (Your IP: {ip})")

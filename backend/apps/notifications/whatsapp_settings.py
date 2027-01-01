"""The WhatsApp card on the Settings page: HR/Admin only."""
import re

from rest_framework import generics, serializers
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.users.views import IsHRorAdmin

from . import whatsapp
from .models import WhatsAppSettings


class WhatsAppSettingsSerializer(serializers.ModelSerializer):
    class Meta:
        model = WhatsAppSettings
        fields = ["phone_number_id", "access_token", "template_name",
                  "employee_template_name", "template_language", "hr_numbers"]
        extra_kwargs = {"access_token": {"write_only": True}}

    def to_representation(self, instance):
        """What is actually used, including values set on the server."""
        values = whatsapp.config()
        has_token = bool(values.pop("access_token"))
        return {
            **values,
            "has_token": has_token,
            "ready": has_token and bool(values["phone_number_id"] and values["hr_numbers"]),
        }

    def validate_phone_number_id(self, value):
        if value and not re.fullmatch(r"[0-9]+", value):
            raise serializers.ValidationError("The phone number ID is digits only. It is not the phone number itself.")
        return value

    def validate_access_token(self, value):
        if re.search(r"\s", value) or not value.isascii():
            raise serializers.ValidationError("The access token can't contain spaces. Copy it again.")
        return value

    def validate_hr_numbers(self, value):
        numbers = whatsapp.split_numbers(value)
        for number in numbers:
            if not whatsapp.is_complete(number):
                raise serializers.ValidationError(f"{number} is not a complete phone number.")
        return ", ".join(f"+{number}" for number in numbers)

    def update(self, instance, validated_data):
        # The form never shows the saved token, so blank means "keep it".
        if not validated_data.get("access_token"):
            validated_data.pop("access_token", None)
        return super().update(instance, validated_data)


class WhatsAppSettingsView(generics.RetrieveUpdateAPIView):
    serializer_class = WhatsAppSettingsSerializer
    permission_classes = [IsHRorAdmin]

    def get_object(self):
        return WhatsAppSettings.objects.get_or_create(pk=1)[0]


class WhatsAppTestView(APIView):
    """Send both templates to every HR number and report what Meta answered."""
    permission_classes = [IsHRorAdmin]

    def post(self, request):
        numbers = whatsapp.hr_numbers()
        if not whatsapp.is_configured() or not numbers:
            raise ValidationError({"detail": "Fill in and save the WhatsApp details first."})
        tests = (
            ("HR alert", "template_name", ["Test message", 0, "none"]),
            ("Employee reminder", "employee_template_name", ["Test", "09:30 AM"]),
        )
        results = []
        for number in numbers:
            for label, template, params in tests:
                error = None
                try:
                    whatsapp.send_or_raise(number, params, template)
                except whatsapp.WhatsAppError as exc:
                    error = str(exc)
                results.append({"number": f"+{number}", "message": label, "error": error})
        return Response({"results": results})

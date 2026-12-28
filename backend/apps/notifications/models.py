from django.db import models


class WhatsAppSettings(models.Model):
    """Single row, edited by HR/Admin on the Settings page. A blank field falls
    back to its environment variable, see whatsapp.py."""
    phone_number_id = models.CharField(max_length=30, blank=True)
    # Never returned by the API, and not registered in the Django admin.
    access_token = models.TextField(blank=True)
    template_name = models.CharField(max_length=512, blank=True)
    employee_template_name = models.CharField(max_length=512, blank=True)
    template_language = models.CharField(max_length=15, blank=True)
    hr_numbers = models.CharField(max_length=500, blank=True)
    updated_at = models.DateTimeField(auto_now=True)


class Notification(models.Model):
    recipient_id = models.IntegerField()
    message = models.TextField()
    is_read = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"-> user {self.recipient_id}: {self.message[:40]}"
